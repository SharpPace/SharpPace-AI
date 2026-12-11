"""A fake Platform Planner for orchestration tests (Phase 9).

It records every call and returns a canned `OrchestrateResponse`-shaped dict, or raises.
"""

import uuid


def agent_reply(
    answer="Your order shipped yesterday.",
    *,
    status="completed",
    answer_status="cited",
    escalation_required=False,
    escalation_reason=None,
    error_code=None,
    citations=None,
    latency_ms=420,
):
    agent_response = {
        "contract_version": "1.0",
        "execution_id": str(uuid.uuid4()),
        "agent_id": "customer-support-agent",
        "status": status,
        "answer": answer,
        "answer_status": answer_status,
        "citations": citations
        if citations is not None
        else [{"label": "S1", "display_title": "Shipping policy", "fetched_at": None}],
        "escalation_required": escalation_required,
        "escalation_reason": escalation_reason,
        "error_code": error_code,
        "telemetry": {
            "input_tokens": 10,
            "output_tokens": 20,
            "latency_ms": latency_ms,
            "llm_calls": 1,
            "tool_calls": 0,
        },
    }
    return {
        "contract_version": "1.0",
        "root_execution_id": str(uuid.uuid4()),
        "plan_action": "delegate",
        "reason_code": "support_default",
        "delegated_agent_id": "customer-support-agent",
        "planner_llm_calls": 0,
        "agent_response": agent_response,
    }


class FakePlanner:
    def __init__(self, response=None, error=None, during_call=None):
        self.response = response if response is not None else agent_reply()
        self.error = error
        self.during_call = during_call
        self.calls = []

    def orchestrate(self, payload):
        self.calls.append(payload)
        if self.during_call is not None:
            self.during_call()
        if self.error is not None:
            raise self.error
        return self.response
