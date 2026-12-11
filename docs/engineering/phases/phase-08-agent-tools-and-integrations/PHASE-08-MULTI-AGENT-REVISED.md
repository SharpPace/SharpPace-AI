# PHASE 8 — MULTI-AGENT PLATFORM, PLANNING AND INTEGRATIONS (FINAL)

**Status:** Final revised phase plan — project-owner approved  
**Branch:** Cut a clean `phase-08` branch from `main` before incorporating (do **not** incorporate onto `phase-07`).  
**Phase objective:** Establish SharpPace's multi-agent architecture from the beginning. Every application-originated AI request enters through Django/DRF and is routed to one internal central **Platform Planner**. The Platform Planner coordinates independently deployable specialist agents over a versioned runtime contract. Each specialist agent owns its own FastAPI application, internal planner, LangGraph workflow, tools, validators, and response guard.

> **MVP principle:** Customer support is the first specialist agent, not the whole AI platform. The architecture locks in the multi-agent seam and independent deployment boundaries now, while keeping MVP execution **fast, deterministic, and single-agent** (compliant with `PRD.md` §4.2) so we do not add unnecessary LLM latency or cost before Agent #2 exists.

---

## 1. Target Architecture

### 1.1 Request Flow (`PRD.md` §13.4 Aligned)

1. A user or customer sends a message through the React/MUI frontend or website chat widget.
2. The frontend calls **Django / DRF** (never the Platform Planner or any specialist agent directly).
3. Django authenticates the actor, resolves the tenant (`organisation_id`), checks RBAC permissions, verifies which agents and integrations the organisation has enabled, and sends an HMAC-signed request to the internal **Platform Planner API**.
4. The Platform Planner verifies the HMAC signature + Redis nonce, validates the trusted `ExecutionContext`, and loads the static/deployment agent catalogue from its **Agent Registry**.
5. The **Central Platform Planner** produces a structured `OrchestrationPlan`:
   - **MVP (Deterministic Mode):** When the tenant only has `customer-support-agent` enabled (or the request targets a bound support widget), routing runs in `<1 ms` with **0 LLM calls**.
   - **Post-MVP (LLM Planner Mode):** When 2+ specialist agents are enabled on a shared channel, an LLM-backed planner strategy selects one or more agents without changing Django or any specialist agent.
6. The Platform Planner applies **capability attenuation** (stripping any capability not belonging to the target agent) and invokes the specialist agent over the versioned **Agent Runtime Contract** using a separate per-hop HMAC key.
7. The specialist agent (`customer-support-agent`) verifies the signature, runs its own **Agent Planner / Bounded ReAct LangGraph workflow** (RAG retrieval -> bounded tool loop -> end guard), and executes tools strictly through its own **Tool Gateway**.
8. Each tool handler independently verifies tenant ownership, integration availability, and operation permissions against Django / approved integrations.
9. The specialist agent runs its **Agent Response Guard** and returns a structured `AgentResponse` to the Platform Planner.
10. The Platform Planner runs its **Platform Response Guard** (deterministic in MVP) and returns a stable buffered JSON response envelope to Django, which persists conversation/audit records and responds to the frontend. *(Note: `PRD.md` §13.6 SSE streaming is deferred to Phase 9 so both response guards can deterministically validate full replies in MVP.)*

### 1.2 Architecture Diagram

```mermaid
flowchart TD
    UI["Frontend (React/MUI + Chat Widget)"] -->|Session / Widget Auth| DJ["Django / DRF<br/>(Auth, RBAC, Tenant Entitlements, Integrations)"]
    DJ -->|HMAC Hop 1 + Signed ExecutionContext| PP["Platform Planner API (Internal, Stateless)"]
    PP --> REG["Agent Registry (Deployment Catalogue)"]
    PP --> CP["Central Platform Planner<br/>(MVP: Deterministic | Future: LLM)"]
    CP -->|HMAC Hop 2 + Attenuated Context<br/>Versioned Runtime Contract| SA["Customer Support Agent API<br/>(FastAPI + LangGraph + RAG)"]
    CP -.->|Future: HMAC Hop 2| FA["Future Specialist Agent API<br/>(Sales / Finance / Ops)"]

    SA --> SP["Support Agent Internal Planner<br/>(Bounded ReAct: Retrieve -> Plan/Generate)"]
    SP --> STG["Support Tool Gateway (8.05)"]
    STG --> ST["Registered Tool Handlers (8.06–8.09)"]
    ST --> DJ
    SA --> SR["Agent Response Guard (7.08 + 8.13)"]
    SR --> CP

    FA -.-> FR["Future Agent Guard"] -.-> CP
    CP --> PG["Platform Response Guard (Deterministic)"]
    PG -->|Buffered Validated Response + Trace| DJ
    DJ --> UI
```

### 1.3 Target Repository Structure (Aligned with Phases 6 & 7)

The existing `ai/` project migrates to `agents/customer-support-agent/`. **Phase 7 Knowledge/RAG (`knowledge/`, `pgvector`, Alembic `migrations/`, Celery `ai-worker` / `ai-beat`)** moves with `customer-support-agent` for MVP behind a clean `KnowledgeRetriever` protocol, with a documented extraction seam to promote it to a shared `services/knowledge-service/` once Agent #2 needs company-wide knowledge.

```text
SharpPace/
├── backend/                              # Django / DRF platform & business authority
├── frontend/                             # React + JS/JSX + MUI
├── agents/
│   ├── platform-planner/                 # Central orchestration FastAPI project (stateless, no DB)
│   │   ├── src/
│   │   │   ├── infrastructure/           # config, logging, HMAC/Redis nonce verifier
│   │   │   ├── modules/
│   │   │   │   ├── health/
│   │   │   │   ├── execution_context/
│   │   │   │   ├── agent_registry/       # Static/deployment catalogue + health
│   │   │   │   ├── planner/              # DeterministicPlanner (MVP) + LLMPlanner port
│   │   │   │   ├── orchestration/        # Invoker, budgets, attenuation, aggregation
│   │   │   │   ├── response_guard/       # Platform-level deterministic guard
│   │   │   │   └── observability/
│   │   │   └── main.py
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   ├── pyproject.toml
│   │   └── README.md
│   ├── customer-support-agent/           # Migrated from existing ai/ FastAPI project
│   │   ├── migrations/                   # Phase 7 Alembic (pgvector knowledge store)
│   │   ├── src/
│   │   │   ├── infrastructure/           # config, logging, HMAC/Redis nonce verifier
│   │   │   ├── modules/
│   │   │   │   ├── health/
│   │   │   │   ├── execution_context/
│   │   │   │   ├── llm/                  # Phase 6 LLMProvider (Bedrock / future Azure/GCP)
│   │   │   │   ├── knowledge/            # Phase 7 RAG, pgvector store, Celery ingestion
│   │   │   │   ├── agent/                # Support LangGraph workflow, internal planner, response guard
│   │   │   │   └── tools/                # Task 8.05 ToolRegistry, ToolGateway, tool handlers
│   │   │   └── main.py
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   ├── alembic.ini
│   │   ├── pyproject.toml
│   │   └── README.md
│   └── <future-agent-name>/              # Future independent FastAPI agents
├── packages/
│   └── agent-contracts/                  # Versioned Pydantic schemas & HMAC signing helpers ONLY
├── docs/
└── infrastructure/
```

### 1.4 Shared Contracts, Not Shared Internals

`packages/agent-contracts/` contains **only** versioned Pydantic request/response schemas (`extra="forbid"`), `ExecutionBudget`, error envelopes, and the shared HMAC signing/verification helper (with shared test vectors). It must **never** contain planners, graphs, tool handlers, ORM models, or business logic.

---

## 2. Architectural Ownership & Non-Negotiable Rules

| Component | Responsibility | Authority |
|---|---|---|
| **Django / DRF** | Auth, organisations, memberships, RBAC, tenant agent entitlements, integrations, secrets refs, business records | Sole source of truth for identity, tenancy, permissions, and business data |
| **Platform Planner** | Internal AI entry point; routing, capability attenuation, global budgets, platform response guard (stateless, no DB) | Coordinates agents; **cannot** grant or widen permissions |
| **Agent Registry** | Deployment catalogue (agent ID, endpoint, contract version, health, declared capabilities) | Trusted service catalogue; **not** an authorisation substitute |
| **Specialist Agent** | Independent FastAPI app with its own internal planner, LangGraph workflow, RAG/tools, and agent guard | Executes only its registered scope and attenuated permissions |
| **Tool Gateway** | Pre/post tool enforcement outside the LLM inside each agent | Enforces schemas, risk tiers, timeouts, retries, and auditing |
| **Tool Handler** | Executes one concrete business operation | Independently verifies integration health, permissions, and tenant/resource ownership |

### Non-Negotiable Rules
- Frontend calls Django/DRF only; Django calls Platform Planner only; Platform Planner calls Specialist Agents only.
- No direct agent-to-agent networking; no cross-agent Python imports.
- Neither planner is a security authority; every LLM output is an untrusted proposal.
- Service-to-service auth reuses the approved **Phase 7 HMAC-SHA256 + `X-Key-Id` (2 active keys) + timestamp + Redis nonce replay** scheme, with **separate per-hop secrets** (`django_to_planner`, `planner_to_agent`, `agent_to_django`).
- Secrets and raw credentials never appear in prompts, agent cards, tool schemas, logs, or model-facing errors.

---

## 3. Core Policy Decisions

### 3.1 Four Risk Tiers (Resolving `create_support_ticket` vs. Approval)
- **`read`**: Autonomous when granted (e.g., `get_product_information`, `get_order_status`). Bounded retries allowed on retryable provider errors.
- **`internal_write`**: Bounded autonomous internal operational actions only (used for `create_support_ticket` in Task 8.08 — strictly scoped to active `organisation_id` + `conversation_id`, idempotently capped at **1 open ticket per conversation**, audited in `DomainAuditEvent`, `max_attempts = 1`).
- **`write`**: External or unapproved state-changing actions — withheld from the model until Task 8.10 exists, always returning `approval_required` and routing to human review.
- **`destructive`**: Permanently hard-banned in code (`unsafe_operation`), checked **before** capability checks, and never offered to the model.

### 3.2 Capability Naming & Attenuation
- Strict two-part `tools.<action>` keys (`r"tools\.[a-z][a-z0-9_]{2,63}"`) aligned with Phase 3's `PermissionDefinition` convention.
- Django computes `ExecutionContext.allowed_capabilities` by intersecting org permissions, connected/healthy integrations, and `AgentVersion.configuration`.
- Platform Planner attenuates `allowed_capabilities` to the subset declared by the target specialist agent before invoking it.

### 3.3 Global & Per-Turn Execution Budgets
- `ExecutionBudget` travels in the runtime contract (`max_delegation_depth=1` in MVP, `remaining_tool_calls=4`, `max_tool_rounds=2`, `deadline_epoch_ms` capped at `15s` for tool work).
- Individual read tools use `3–5s` timeouts and `max_attempts <= 2`. Exhausting any budget routes cleanly to `escalate`.

### 3.4 Prompt-Injection & Response Guards
- External tool outputs (product descriptions, order notes) are wrapped in escaped untrusted-data delimiters before returning to Claude, matching Phase 7's `<source>` escaping.
- **Agent Response Guard:** Validates length, `[S#]` RAG citations (max 1 regeneration), `ESCALATE:` / `no_source`, and Task 8.13 safety rules (blocking forbidden textual promises of refunds/cancellations or false claims that a human already acted).
- **Platform Response Guard:** Deterministic cross-agent policy & metadata-leak check before returning to Django.

---

## 4. Phase 8 Task Sequence (Dependencies Fixed)

Integrations and credentials (`4.13`, `5.10`, `8.11`) are explicitly sequenced **before** concrete commerce tools (`8.06`–`8.09`) so tools build against real contracts instead of throwaway stubs.

| Order | Task | Scope |
|---|---|---|
| **1** | **8.01** | Multi-agent architecture ADR, exact `ai/` -> `agents/customer-support-agent/` migration map, `packages/agent-contracts/` design, `agents/platform-planner/` skeleton proposal |
| **2** | **8.02** | Central Platform Planner service (stateless FastAPI, HMAC hop 1, deterministic MVP router, attenuation, budgets, platform response guard) |
| **3** | **8.03** | Agent Registry (deployment catalogue) & Versioned Agent Runtime Contract (`v1`) |
| **4** | **8.04** | Customer Support Agent extraction (`ai/` -> `agents/customer-support-agent/`), independent FastAPI runtime adapter, preserving all Phase 6 & 7 tests + RAG/Celery |
| **5** | **8.05** | Agent-local Tool Architecture, `ToolRegistry` & `ToolGateway` (carrying all hardened validation, `allow_nan=False`, `MAX_INPUT_BYTES`, recursive `extra="forbid"`, `internal_write`, `exception_type`, `conversation_id`/`agent_version` audit fields) |
| **6** | **4.13 + 8.11 + 5.10** | Django `IntegrationConnection` model (`4.13`), cloud-portable `SecretStore` protocol + credential rotation/revocation/redaction (`8.11`), tenant-scoped Integration APIs (`5.10`) |
| **7** | **8.09 + 8.06** | Independent tool permission/tenant/integration validator (`8.09`), Bedrock Converse `toolConfig` verification + LangGraph `tool_node` + per-turn budgets + `get_product_information` (`8.06`) |
| **8** | **8.07** | Read-only `get_order_status` tool with server-side two-factor customer verification (`order_number` + `email`/`postcode`) and minimized fulfilment output |
| **9** | **8.08 + 8.10** | `create_support_ticket` (`internal_write`, 1 open ticket/conversation idempotency, `8.08`) + Human approval & escalation workflow for `write` / out-of-scope operations (`8.10`) |
| **10** | **8.13 + 8.12** | Response-level safety guard blocking forbidden financial promises & false human claims (`8.13`) + Full multi-agent & 10-scenario tool execution/security test suite (`8.12`) |

*(Post-MVP backlog: LLM-based central planner strategy, parallel/sequential multi-agent aggregation, and extracting `knowledge/` to a shared `services/knowledge-service/` when Agent #2 is added.)*

---

## 5. Phase Acceptance Criteria

- [ ] Repository follows the approved `agents/` + `packages/agent-contracts/` layout; `ai/` migration and rollback are verified.
- [ ] All application AI traffic flows `Frontend -> Django/DRF -> Platform Planner -> Customer Support Agent`; no direct frontend-to-agent calls.
- [ ] `platform-planner` is stateless, uses deterministic routing in MVP (`0` extra LLM calls), enforces capability attenuation and budgets, and runs the platform response guard.
- [ ] `customer-support-agent` runs independently with all Phase 6 & 7 RAG/Celery functionality and tests intact.
- [ ] Both service hops reuse HMAC-SHA256 + `X-Key-Id` + Redis nonce replay protection with separate per-hop keys.
- [ ] `IntegrationConnection`, `SecretStore`, and Integration APIs are live with zero raw secrets in DB or logs.
- [ ] Tools are explicitly registered with strict schemas, 4-tier risk rules, independent tenant/integration checks, timeouts, read-only retries, untrusted-data escaping, and safe audit logs.
- [ ] All MVP safety prohibitions are enforced at both `ToolGateway` and `validate` response-guard layers.
- [ ] All Task 8.12 tests pass in CI; coverage >= 80%; `ruff` and `mypy` clean.

**AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.**