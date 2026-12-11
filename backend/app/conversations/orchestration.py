"""Customer message orchestration (Task 9.02).

    persist customer message (locked, idempotent)
      -> hard handover gate (Task 9.04)
      -> Django-authorised context
      -> Platform Planner (hop 1) -> Customer Support Agent -> guards
      -> gate again -> persist the agent reply with lineage
      -> escalate when asked, or when the call fails

Handover is decided here, in Django, from the database row, never by a prompt. A reply
that arrives after a handover is discarded. Handover messages are fixed text: they never
claim a human has acted and never carry exception text.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction

from conversations import services
from conversations.models import MESSAGE_MAX_LENGTH, Message
from conversations.planner_client import PlannerUnavailable, get_planner_client
from core.exceptions import DomainValidationError
from knowledge.services import active_knowledge_base_refs
from support import services as support_services

CONTRACT_VERSION = "1.0"
SUPPORT_AGENT_ID = "customer-support-agent"
TICKET_CAPABILITY = "tools.create_support_ticket"
# 120 so the derived reply keys ("r:" and "h:" prefixes) still fit the 128-character column.
IDEMPOTENCY_KEY = re.compile(r"[\x21-\x7E]{1,120}")
_AGENT_ANSWER_MAX = MESSAGE_MAX_LENGTH
_RESPONSE_STATUSES = frozenset(
    {"completed", "needs_clarification", "escalated", "refused", "failed", "partial"}
)
_ANSWER_STATUSES = frozenset({"cited", "partial", "no_source"})

# Fixed customer-facing handover text (PRD 10): says the request was passed on and has
# not been reviewed yet. It never claims a person has acted.
HANDOVER_MESSAGE = (
    "I've passed your conversation to our support team. Nobody has reviewed it yet, "
    "but a team member will reply here as soon as they can."
)

# Agent escalation reasons that already are escalation triggers (support.workflows).
_KNOWN_TRIGGERS = frozenset(support_services.TRIGGER_RULES)


@dataclass
class MessageResult:
    """What the caller shows the customer.

    status: answered | handed_over | with_staff | processing
    """

    status: str
    customer_message: Message
    replies: list[Message] = field(default_factory=list)
    created: bool = True


class AgentUnavailable(Exception):
    """The conversation's agent cannot answer (not published)."""


def validate_inputs(content, idempotency_key):
    if not isinstance(idempotency_key, str) or not IDEMPOTENCY_KEY.fullmatch(idempotency_key):
        raise DomainValidationError("Idempotency-Key must be 1 to 120 printable ASCII characters.")
    limit = min(settings.WIDGET_MAX_MESSAGE_CHARACTERS, MESSAGE_MAX_LENGTH)
    if not isinstance(content, str) or not content.strip() or len(content) > limit:
        raise DomainValidationError(f"A message is 1 to {limit} characters.")


def append_customer_message(conversation, content, idempotency_key):
    return services.append_message(
        conversation, sender_type="customer", content=content, idempotency_key=idempotency_key
    )


# --- context ----------------------------------------------------------------


def build_payload(conversation, content, correlation_id):
    """The OrchestrateRequest body. Identity and permissions come only from Django."""
    agent = conversation.agent
    version = agent.active_version
    if agent.status != "published" or version is None or version.publication_status != "published":
        raise AgentUnavailable("The agent is not published.")
    configuration = version.configuration or {}
    capabilities = {*configuration.get("capabilities", []), TICKET_CAPABILITY}
    knowledge_base_ids, embedding_model_key = active_knowledge_base_refs(conversation.organisation)
    response = configuration.get("response") or {}
    escalation = configuration.get("escalation") or {}
    return {
        "contract_version": CONTRACT_VERSION,
        "correlation_id": correlation_id,
        "context": {
            "organisation_id": str(conversation.organisation.public_id),
            "user_id": None,
            "agent_version": version.version_number,
            "conversation_id": str(conversation.public_id),
            "allowed_capabilities": sorted(capabilities),
            "knowledge_base_ids": knowledge_base_ids,
            "embedding_model_key": embedding_model_key,
            "agent_config": {
                "instructions": configuration["instructions"],
                "escalation_enabled": bool(escalation.get("enabled", True)),
                "max_response_characters": min(int(response.get("max_characters", 2000)), 20000),
            },
        },
        "message": content,
        "enabled_agent_ids": [SUPPORT_AGENT_ID],
        "target_agent_id": None,
        "task_payload": None,
    }


# --- planner answer ---------------------------------------------------------------


@dataclass
class _Answer:
    status: str
    text: str | None
    answer_status: str | None
    citations: list
    escalation_required: bool
    escalation_reason: str | None
    error_code: str | None
    root_execution_id: str
    latency_ms: int | None


def _citations(raw):
    safe = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and item.get("display_title"):
            entry = {"label": str(item.get("label", "")), "display_title": item["display_title"]}
            if item.get("fetched_at"):
                entry["fetched_at"] = item["fetched_at"]
            safe.append(entry)
    return safe


def parse_answer(data):
    """Validate the planner answer; anything unexpected is a failed call (None)."""
    response = data.get("agent_response") if isinstance(data, dict) else None
    if not isinstance(response, dict) or response.get("status") not in _RESPONSE_STATUSES:
        return None
    text = response.get("answer")
    if text is not None and (not isinstance(text, str) or not text.strip()):
        text = None
    answer_status = response.get("answer_status")
    telemetry = response.get("telemetry")
    latency = telemetry.get("latency_ms") if isinstance(telemetry, dict) else None
    root = data.get("root_execution_id")
    return _Answer(
        status=response["status"],
        text=text[:_AGENT_ANSWER_MAX] if text else None,
        answer_status=answer_status if answer_status in _ANSWER_STATUSES else None,
        citations=_citations(response.get("citations")),
        escalation_required=response.get("escalation_required") is True,
        escalation_reason=response.get("escalation_reason"),
        error_code=response.get("error_code"),
        root_execution_id=str(root) if isinstance(root, str) else "",
        latency_ms=latency if isinstance(latency, int) and latency >= 0 else None,
    )


def _trigger(answer):
    if answer is None or answer.status == "failed":
        code = answer.error_code if answer else None
        return "budget_exhausted" if code == "budget_exhausted" else "tool_failure"
    reason = answer.escalation_reason
    return reason if reason in _KNOWN_TRIGGERS else "uncertain"


# --- the flow --------------------------------------------------------------------


def _reply_keys(idempotency_key):
    return f"r:{idempotency_key}", f"h:{idempotency_key}"


def _stored_result(customer_message, conversation, created):
    keys = _reply_keys(customer_message.idempotency_key)
    replies = list(
        Message.objects.filter(conversation=conversation, idempotency_key__in=keys).order_by(
            "sequence_number"
        )
    )
    if any(m.sender_type == "system" for m in replies):
        status = "handed_over"
    elif replies:
        status = "answered"
    else:
        status = "processing"
    return MessageResult(status, customer_message, replies, created=created)


def _reopen_if_finished(conversation):
    conversation.refresh_from_db()
    if conversation.status in ("resolved", "closed"):
        services.reopen_conversation(conversation, to_status="open_ai")


def _hand_over(conversation, customer_message, key, trigger, root_execution_id, reply=None):
    """Persist the (optional) answer, escalate and add the fixed handover message."""
    reply_key, handover_key = _reply_keys(key)
    with transaction.atomic():
        replies = []
        if reply is not None:
            replies.append(reply(reply_key))
        support_services.open_escalation(
            conversation, trigger=trigger, root_execution_id=root_execution_id
        )
        handover, _ = services.append_message(
            conversation,
            sender_type="system",
            content=HANDOVER_MESSAGE,
            idempotency_key=handover_key,
        )
        replies.append(handover)
    return MessageResult("handed_over", customer_message, replies)


def _agent_message(conversation, answer, correlation_id, started, execution_status):
    def persist(key):
        message, _ = services.append_message(
            conversation,
            sender_type="agent",
            content=answer.text,
            idempotency_key=key,
            correlation_id=correlation_id,
            root_execution_id=answer.root_execution_id[:64],
            agent_id=SUPPORT_AGENT_ID,
            agent_version=str(conversation.agent.active_version.version_number),
            answer_status=answer.answer_status,
            citations=answer.citations,
            response_latency_ms=(
                answer.latency_ms
                if answer.latency_ms is not None
                else int((time.monotonic() - started) * 1000)
            ),
            ai_execution_status=execution_status,
        )
        return message

    return persist


def process_customer_message(conversation, *, content, idempotency_key, planner=None):
    """Handle one customer message end to end and return a MessageResult."""
    validate_inputs(content, idempotency_key)
    customer_message, created = append_customer_message(conversation, content, idempotency_key)
    if not created:
        return _stored_result(customer_message, conversation, created=False)

    _reopen_if_finished(conversation)
    if not services.ai_gate(conversation).ai_allowed:
        return MessageResult("with_staff", customer_message)

    correlation_id = uuid.uuid4().hex
    started = time.monotonic()
    answer = None
    try:
        payload = build_payload(conversation, content, correlation_id)
        answer = parse_answer((planner or get_planner_client()).orchestrate(payload))
    except (AgentUnavailable, PlannerUnavailable):
        answer = None
    except Exception:  # noqa: BLE001 - any runtime failure must hand over, never crash the chat
        answer = None

    # A handover during the AI call wins: the late reply is discarded.
    if not services.ai_gate(conversation).ai_allowed:
        return MessageResult("with_staff", customer_message)

    if answer is None or answer.status == "failed":
        return _hand_over(
            conversation, customer_message, idempotency_key, _trigger(answer), "", reply=None
        )

    escalate = answer.escalation_required or answer.status == "escalated"
    status = "escalated" if escalate else "succeeded"
    persist = _agent_message(conversation, answer, correlation_id, started, status)
    root = (
        answer.root_execution_id[:64]
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", answer.root_execution_id)
        else ""
    )
    if escalate:
        return _hand_over(
            conversation,
            customer_message,
            idempotency_key,
            _trigger(answer),
            root,
            reply=persist if answer.text else None,
        )
    if not answer.text:
        return _hand_over(conversation, customer_message, idempotency_key, "uncertain", root)
    reply_key, _ = _reply_keys(idempotency_key)
    with transaction.atomic():
        if not services.ai_gate(conversation, lock=True).ai_allowed:
            return MessageResult("with_staff", customer_message)
        reply = persist(reply_key)
    return MessageResult("answered", customer_message, [reply])
