# PHASE 9 — CONVERSATION AND HUMAN SUPPORT (REVISED)

**Status:** Final revised phase plan — awaiting project-owner approval

**Branch:** Cut a clean `phase-09` branch from `main` after Phases 6, 7, and 8 are merged and green.

**Phase objective:** Connect the customer-facing chat experience (embeddable website widget) with the multi-agent Platform Planner runtime and the authenticated human staff support workflow, and replace all remaining Phase 8 fake sinks with real Django persistence.

## 1. Cross-Phase Alignment & Architectural Boundaries

### 1.1 Alignment with Phase 8 Multi-Agent Architecture

* **Mandatory request path (`PRD.md` §13.4):** `Widget / Client -> Django / DRF -> Platform Planner API -> Customer Support Agent API -> Guards -> Django / DRF`.

* Django **never** calls `customer-support-agent` directly, and the public widget **never** calls `platform-planner` or any specialist agent directly.

* Every AI-generated `Message` records multi-agent execution lineage (`correlation_id`, `root_execution_id`, `agent_id`, `agent_version`, `answer_status`, and customer-safe citations) so future multi-agent handoffs inside one conversation work without schema changes.

### 1.2 Closing All Phase 8 Fake Sinks

Phase 8 verified the Support Agent against fake ticket, approval, and integration-lookup sinks. Phase 9 replaces all of them with real Django models and HMAC-signed internal endpoints:

* **Support Tickets:** Backed by `SupportTicket` (`4.11` / `5.08`).

* **Escalations:** Backed by `HumanEscalation` (`4.12` / `5.09`).

* **Approvals (Option B — Lightweight MVP Sink):** Backed by `ApprovalRequest` (`4.12` / `5.09`) so `write` / `approval_required` tool proposals persist cleanly and can be inspected and approved/rejected by staff. *(MVP remains read-only + bounded `create_support_ticket`; approving an `ApprovalRequest` records the decision and audit trail without autonomously executing external financial mutations.)*

* **Integration Lookup:** Backed by Django's `IntegrationConnection` (`4.13` / `5.10`) over a signed internal endpoint.

* **Pilot E-Commerce Source (`PRD.md` §17):** Remains behind the `tools/composition.py` adapter seam until the first pilot retailer's platform is chosen.

### 1.3 Strict Separation of Public Widget vs. Staff APIs

* **Public Widget Surface (`/api/v1/widget/...`):** Unauthenticated shopper endpoints protected by a rotatable `widget_key`, server-side `Origin` allowlist validation, ephemeral signed conversation session tokens, and multi-tier Redis rate limits. Returns strictly minimized customer-safe payloads (never internal staff notes, escalation reasons, raw execution IDs, or internal filenames).

* **Authenticated Staff Surface (`/api/v1/conversations/...`, `/api/v1/support/...`, `/api/v1/escalations/...`, `/api/v1/approvals/...`):** Protected by Django session/JWT auth and RBAC (`conversations.*`, `support.*`, `escalations.*`).

* **Internal Agent Sink Surface (`/api/v1/internal/agent/...`):** HMAC-signed (`AGENT_TO_DJANGO_KEYS` + Redis nonce replay), callable only by `customer-support-agent`.

### 1.4 Delivery Transport & Dual Response Guards (`PRD.md` §13.6)

* Customer-visible AI answer text is emitted **only after** both the Agent Response Guard and Platform Response Guard pass.

* MVP supports **buffered JSON** by default, with optional **SSE status events** (`processing` -> `final_message`) where the final answer payload is streamed only after guard validation completes.

## 2. Recommended Build & Sequencing Order

| Order | Task(s) | Deliverable |
| --- | --- | --- |
| **1** | **4.08–4.12** | Django data models (`CustomerRecord`, `Conversation`, `Message`, `SupportTicket`, `HumanEscalation`, `ApprovalRequest`) with OB-2 composite tenant FKs, monotonic `sequence_number`, resolution signals, and retention fields |
| **2** | **9.01 + 9.03 + 9.04** | Conversation lifecycle state machine, escalation & approval workflows, and hard server-side agent handover gate |
| **3** | **5.07 + 5.08 + 5.09** | Authenticated Staff APIs (conversations, tickets, escalations, approvals) + HMAC-signed internal Django sink endpoints for `customer-support-agent` |
| **4** | **9.02** | Customer message orchestration (`Widget/API -> Django -> Platform Planner -> Customer Support Agent -> Guards -> Persist & Respond`) with idempotency, handover short-circuiting, and real `tools/composition.py` HTTP sink wiring |
| **5** | **9.05** | Secure Public Widget API (`widget_key`, `Origin` allowlist, signed conversation session tokens, rate limits, customer-safe serializers) |
| **6** | **9.06** | Conversation security, tenant isolation, visitor IDOR, origin spoofing, handover lock, and abuse test gate |

## 3. Data Layer (Moved from Phase 4 — OB-1)

All models inherit from `TenantOwnedModel` and enforce **OB-2 PostgreSQL composite `(organisation_id, id)` foreign keys** plus `_validate_tenant_consistency()` so cross-tenant references are impossible at both app and database layers.

### Task 4.10 — Customer records

Define `CustomerRecord` with minimum support identity (avoid collecting unnecessary PII per `PRD.md` §11.4):

* `public_id` (UUID), `organisation`, `visitor_token_hash` (for anonymous widget sessions), optional `display_name`, optional `email` (collected only when needed for order verification or ticket follow-up), `external_customer_ref` (nullable).

* Privacy & retention: `retention_until` (DateTime, nullable), `anonymised_at` (DateTime, nullable), and an erasure/anonymisation service method tied to organisation offboarding.

### Task 4.08 — Conversations

Define `Conversation`:

* `public_id` (UUID), `organisation`, `agent` (published agent reference), `customer` (`CustomerRecord`, composite FK), `channel` (`widget`, future channels).

* State & handover: `status` (`open_ai`, `escalated`, `human_active`, `resolved`, `closed`), `ai_paused` (Boolean, default `False`), `handling_mode` (`ai_only`, `human_assisted`, `human_only`), `assigned_to` (nullable `Membership`, composite FK).

* Resolution tracking (`PRD.md` §8.3, §12.1): `resolution_signal` (`none`, `customer_confirmed`, `staff_resolved`, `verified_completion`, `inactive_closed`), `resolved_at` (nullable). **An AI reply alone must never set `resolved_at` or count as resolved; `inactive_closed` is excluded from the resolution rate metric.**

* Timestamps & retention: `created_at`, `updated_at`, `last_message_at`, `retention_until`.

### Task 4.09 — Messages

Define `Message`:

* `public_id` (UUID), `organisation`, `conversation` (composite FK), `sequence_number` (PositiveInteger, unique per `(conversation, sequence_number)`, allocated under `select_for_update()` on `Conversation`).

* `sender_type` (`customer`, `agent`, `staff`, `system`), `sender_membership` (nullable composite FK for `staff` messages).

* `content` (plain text, max length enforced, treated as untrusted input), `delivery_status` (`pending`, `sent`, `failed`).

* Execution & analytics metadata (`PRD.md` §12.1, §14): `correlation_id`, `root_execution_id`, `agent_id`, `agent_version`, `answer_status` (`cited`, `partial`, `no_source`, nullable), `citations` (JSONB, customer-safe `display_title` + `fetched_at` only), `response_latency_ms` (nullable int), `ai_execution_status` (`succeeded`, `escalated`, `failed`, nullable), `idempotency_key` (unique per `(conversation, idempotency_key)` where non-empty).

* Timestamps: `created_at`.

### Task 4.11 — Support tickets

Define `SupportTicket`:

* `public_id` (UUID), `ticket_number` (human-readable per-org sequential reference), `organisation`, `conversation` (nullable composite FK), `customer` (composite FK).

* `status` (`open`, `in_progress`, `waiting_customer`, `resolved`, `closed`), `priority` (`low`, `normal`, `high`, `urgent`), `category` (nullable string), `assigned_to` (nullable `Membership`, composite FK).

* `summary`, `resolution_notes`, `resolved_at`, `created_at`, `updated_at`.

* Partial unique constraint supporting Phase 8 Task `8.08`: at most 1 open AI-created ticket per `(organisation, conversation)` where `status IN ('open', 'in_progress')`.

### Task 4.12 — Escalations & Approval Requests

Define `HumanEscalation`:

* `public_id` (UUID), `organisation`, `conversation` (composite FK), `ticket` (nullable composite FK).

* `reason` (`uncertain`, `sensitive`, `unauthorised`, `failed`, `customer_request`, `approval_required`), `priority` (`low`, `normal`, `high`, `urgent`), `status` (`open`, `assigned`, `in_progress`, `resolved`, `reopened`).

* `assigned_to` (nullable `Membership`, composite FK), `context_summary` (safe operational context + `root_execution_id`, no secrets), `history` (append-only state transition audit log).

* Timestamps: `created_at`, `updated_at`, `resolved_at`.

Define `ApprovalRequest` (lightweight MVP sink for Phase 8 Task `8.10`):

* `public_id` (UUID), `organisation`, `conversation` (composite FK), `escalation` (nullable composite FK).

* `tool_name`, `operation_summary`, `args_sha256` (no raw sensitive args/secrets), `root_execution_id`.

* `status` (`pending`, `approved`, `rejected`, `expired`), `decided_by` (nullable `Membership`, composite FK), `decision_notes`, `expires_at`, `decided_at`, `created_at`.

## 4. Core Domain Workflows & Runtime Tasks

### Task 9.01 — Conversation lifecycle

Define and enforce the explicit state machine in Django services:

* Legal transitions: `open_ai -> escalated -> human_active -> resolved -> closed` (plus `open_ai -> resolved -> closed` only on valid `resolution_signal`).

* Reopening rules: reopening a `resolved`/`closed` conversation explicitly sets whether it resumes `open_ai` or routes directly to `human_active` (if previously escalated/disputed).

* Synchronise `Conversation`, `HumanEscalation`, `ApprovalRequest`, and `SupportTicket` states so resolving an escalation cleanly updates conversation status without leaving conversations permanently stuck.

* Allocate `Message.sequence_number` atomically inside `transaction.atomic()` with `Conversation.objects.select_for_update()`.

### Task 9.02 — Customer message processing

Implement the end-to-end message sequence in Django:

1. Receive customer message via `/api/v1/widget/conversations/{public_id}/messages/` (with `Idempotency-Key` header).
2. Validate widget auth (`widget_key`, `Origin`, signed conversation session token), payload size (`<= 4,000` chars), and Redis rate limits.
3. Acquire per-conversation lock (`select_for_update()`), check idempotency key (returning cached response on retry), and persist the customer `Message` with the next `sequence_number`.
4. **Hard Server-Side Handover Gate (Task 9.04):** If `conversation.status in ('escalated', 'human_active')` or `conversation.ai_paused is True`, **stop here**—route the message straight to the staff inbox and do **not** call the Platform Planner.
5. Resolve organisation, published agent, active integrations, and compute Django-authorised `ExecutionContext`.
6. Invoke the internal **Platform Planner API** (`agents/platform-planner/`) via HMAC Hop 1 + Redis nonce.
7. Platform Planner routes (deterministically in MVP) to `customer-support-agent` over the versioned Agent Runtime Contract (`v1`), which runs RAG retrieval, bounded ReAct tool calls through `ToolGateway` (backed by real internal Django sink endpoints), and its Agent Response Guard.
8. Platform Planner runs its Platform Response Guard and returns the validated `AgentResponse` envelope.
9. Persist the agent `Message` (with `sequence_number`, `correlation_id`, `root_execution_id`, `answer_status`, customer-safe `citations`, and `response_latency_ms`).
10. If `escalation_required` is `True` (or the call failed / `budget_exhausted`), atomically transition `Conversation` to `escalated` (`ai_paused=True`), create `HumanEscalation` (and `SupportTicket` / `ApprovalRequest` if triggered), and emit a safe handover message that **never** claims a human has already acted (`PRD.md` §10).
11. Return the customer-safe response envelope (buffered JSON or post-guard SSE).

### Task 9.03 — Human escalation & approval workflow

Implement:

* Escalation triggers (uncertain, `no_source`, customer request, policy dispute, unauthorised/approval-required action, tool/integration failure, budget exhaustion, safety guard rejection).

* Priority rules, staff assignment, and inbox visibility (staff see full conversation history, escalation reason, `root_execution_id`, citations, and any pending `ApprovalRequest`).

* Resolution, approval/rejection, and reopening workflows with `DomainAuditEvent` logging.

### Task 9.04 — Agent handover

* Enforce handover **deterministically in Django** (Task 9.02 Step 4), never relying on LLM prompts.

* Once escalated or claimed by staff (`human_active`), autonomous AI execution is locked out until a staff member explicitly invokes `return_to_ai` (which resets `ai_paused=False` and logs an audit event).

* Staff replies clearly carry `sender_type="staff"` so customers can distinguish human responses from AI responses.

### Task 9.05 — Widget API

Define and implement the secure public widget contract under `/api/v1/widget/`:

* `POST /api/v1/widget/conversations/` — validates `widget_key` + `Origin` against the organisation's authorised storefront domains; creates `CustomerRecord` + `Conversation`; returns `conversation_public_id` + **ephemeral HMAC/JWT conversation session token** bound to `(organisation_id, conversation_public_id, visitor_token_hash)`.

* `GET /api/v1/widget/conversations/{public_id}/messages/` — requires valid conversation session token; returns paginated customer-safe messages only.

* `POST /api/v1/widget/conversations/{public_id}/messages/` — requires valid conversation session token + `Idempotency-Key`; enforces multi-tier Redis rate limits (per-IP, per-session, per-org), max message length, and max turns per conversation.

* `POST /api/v1/widget/conversations/{public_id}/confirm-resolution/` — allows customer to explicitly confirm resolution (`resolution_signal="customer_confirmed"`).

* `POST /api/v1/widget/conversations/{public_id}/request-human/` — deterministic customer-initiated escalation (`reason="customer_request"`).

### Task 9.06 — Conversation security (Release Gate)

Write and pass automated security tests covering:

* **Tenant isolation:** Cross-tenant access to conversations, messages, tickets, escalations, or approvals returns `404`; OB-2 composite FKs reject raw cross-tenant DB inserts.

* **Visitor IDOR protection:** A valid session token for Conversation A cannot read or post to Conversation B, even within the same organisation.

* **Origin & widget key enforcement:** Invalid `widget_key` or disallowed `Origin` header is rejected (`403`).

* **Handover lock:** Sending a customer message to an `escalated` or `human_active` conversation **never** invokes the Platform Planner.

* **Message integrity & idempotency:** Duplicate `Idempotency-Key` returns the original result without double-calling Bedrock; concurrent sends preserve monotonic `sequence_number`.

* **Rate limits & payload caps:** Exceeding per-IP, per-session, or per-org rate limits returns `429`; oversized messages return `400`.

* **Data minimisation:** Widget responses never leak staff notes, escalation internals, raw execution IDs, or internal document filenames.

## 5. Staff & Internal APIs (Moved from Phase 5 — P5-S1)

All staff endpoints require authenticated Django users, tenant scoping (`get_tenant_object_or_404`), and explicit RBAC permissions.

### Task 5.07 — Conversation APIs (Staff)

* `GET /api/v1/conversations/` (`conversations.view`) — list/filter by status, escalation, assignment, handling mode.

* `GET /api/v1/conversations/{public_id}/` (`conversations.view`) — retrieve conversation + operational metadata.

* `GET /api/v1/conversations/{public_id}/messages/` (`conversations.view`) — retrieve ordered message history with execution lineage.

* `POST /api/v1/conversations/{public_id}/messages/` (`conversations.reply`) — send a `staff` reply (auto-transitions `escalated -> human_active` and locks `ai_paused=True`).

* `PATCH /api/v1/conversations/{public_id}/` (`conversations.update`) — update status, record `staff_resolved` resolution signal, assign staff, or explicitly `return_to_ai`.

### Task 5.08 — Support APIs (Staff)

* `POST /api/v1/support/tickets/` (`support.create`)

* `GET /api/v1/support/tickets/` & `GET /api/v1/support/tickets/{public_id}/` (`support.view`)

* `PATCH /api/v1/support/tickets/{public_id}/` (`support.update` — assign, priority, status, resolution notes)

### Task 5.09 — Escalation & Approval APIs (Staff)

* `POST /api/v1/escalations/` (`escalations.create`)

* `GET /api/v1/escalations/` & `GET /api/v1/escalations/{public_id}/` (`escalations.view`)

* `PATCH /api/v1/escalations/{public_id}/` (`escalations.update` — assign, status, resolve, reopen)

* `GET /api/v1/approvals/` & `GET /api/v1/approvals/{public_id}/` (`escalations.view`)

* `POST /api/v1/approvals/{public_id}/decide/` (`escalations.update` — approve or reject with `decision_notes` and audit event)

### Internal Agent Sink APIs (HMAC-Signed, `AGENT_TO_DJANGO_KEYS`)

* `POST /api/v1/internal/agent/tickets/` — idempotent bounded ticket creation for `create_support_ticket` (enforces 1 open AI ticket per conversation).

* `POST /api/v1/internal/agent/approvals/` — records a pending `ApprovalRequest` when a `write` tool is blocked by `ToolGateway`.

* `GET /api/v1/internal/agent/integrations/{provider}/status/` — real tenant integration health/enablement lookup for `tools/composition.py`.

## 6. Phase 9 Acceptance Criteria

* [ ] `CustomerRecord`, `Conversation`, `Message`, `SupportTicket`, `HumanEscalation`, and `ApprovalRequest` enforce OB-2 composite tenant FKs and atomic `sequence_number` ordering.

* [ ] Customer chat flows end-to-end over real HTTP through `Widget -> Django -> Platform Planner -> Customer Support Agent -> Guards -> Django`.

* [ ] All Phase 8 fake sinks (tickets, escalations, approvals, integration lookups) are replaced by real Django models and HMAC-signed internal endpoints.

* [ ] Public widget API enforces `widget_key`, `Origin` allowlist, ephemeral signed session tokens, idempotency, and multi-tier Redis rate limits.

* [ ] Escalated and `human_active` conversations deterministically block autonomous AI execution in Django until explicitly returned to AI by staff.

* [ ] AI replies never auto-mark conversations as resolved; `resolution_signal` and `response_latency_ms` are accurately recorded for Phase 10 analytics.

* [ ] Automated handover messages never claim a human has already acted.

* [ ] All Task 9.06 security, isolation, IDOR, handover, and rate-limit tests pass in CI; coverage >= 80%.

**AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.**