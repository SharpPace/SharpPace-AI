# Task 8.01 — Multi-Agent Architecture and Repository Restructuring (Final Proposal)

**Status:** FINAL PROPOSAL — awaiting project-owner approval. No files in `ai/src/` or `backend/app/` have been moved or modified.  
**Branch:** Cut a clean `phase-08` branch from `main` before incorporating (do **not** incorporate onto `phase-07`).  
**Phase:** 8 — Multi-Agent Platform, Planning and Integrations  

---

## 1. Objective

Establish SharpPace's two-tier multi-agent foundation before building Phase 8 tools and integrations:

- `agents/platform-planner/` — internal, stateless central FastAPI orchestrator (the sole AI entry point called by Django/DRF).
- `agents/customer-support-agent/` — the first independently deployable specialist agent, migrated cleanly from `ai/` (preserving all Phase 6 & 7 functionality, RAG, Alembic migrations, and Celery workers).
- `packages/agent-contracts/` — thin, versioned Pydantic schemas and shared HMAC signing helpers only.

In MVP, `platform-planner` executes with **deterministic routing (`0` LLM calls)** and a **deterministic response guard** to keep chat latency low and comply with `PRD.md` §4.2, while locking in the exact runtime contract needed to plug in future specialist agents (`sales-agent`, `operations-agent`, etc.) without redesigning Django or the orchestrator.

---

## 2. Target Architecture & Trust Boundaries

### 2.1 Mandatory Request Path (`PRD.md` §13.4)

```mermaid
flowchart LR
    FE["Frontend (React/MUI)"] -->|Session / Widget Auth| DJ["Django / DRF<br/>(Auth, RBAC, Tenant Entitlements)"]
    DJ -->|HMAC Hop 1 + Redis Nonce| PP["Platform Planner<br/>(Stateless, Deterministic MVP)"]
    PP -->|HMAC Hop 2 + Attenuated Context<br/>Versioned Runtime Contract v1| CSA["Customer Support Agent<br/>(FastAPI + LangGraph + RAG + ToolGateway)"]
    CSA -->|Structured AgentResponse| PP
    PP -->|Validated Buffered Response| DJ
    DJ --> FE
```

### 2.2 Two Levels of Planning

- **Platform-level planner (`agents/platform-planner/`):**
  - Internal-only; accepts requests exclusively from Django/DRF over HMAC Hop 1.
  - Stateless (no database). Reads static/deployment agent metadata from `AgentRegistry` and tenant entitlements from Django's signed `ExecutionContext`.
  - Produces a structured `OrchestrationPlan` (`delegate`, `respond`, `clarify`, `escalate`, `refuse`).
  - Uses `DeterministicPlanner` in MVP (`<1 ms`, zero LLM tokens); exposes `PlatformPlanner` protocol for a future `LLMPlanner` when 2+ agents are active.
  - Attenuates `allowed_capabilities` to the target agent's declared scope and decrements `ExecutionBudget`.
  - Runs the deterministic Platform Response Guard before returning buffered JSON to Django.
- **Agent-level planner (`agents/customer-support-agent/`):**
  - Independent FastAPI project implementing Agent Runtime Contract `v1`.
  - Verifies HMAC Hop 2, validates `ExecutionContext` and `ExecutionBudget`, and runs its own bounded ReAct LangGraph workflow (`prepare` -> `retrieve` -> `plan/generate` <-> `ToolGateway` -> `validate` -> `escalate`/`finalize`).
  - Owns its own `ToolRegistry`, `ToolGateway`, and Agent Response Guard.

Neither planner is a security authority. All LLM decisions are untrusted proposals validated by deterministic code.

### 2.3 Phase 7 Knowledge / RAG Placement Decision

The existing `ai/` service owns Phase 7's `knowledge/` module (`pgvector` store, Alembic `migrations/`, `ai-worker`, `ai-beat`).
- **MVP placement:** Moves intact into `agents/customer-support-agent/` so Phase 7 RAG works without an extra network hop or third service in MVP.
- **Future extraction seam:** `customer-support-agent` accesses retrieval strictly through the `KnowledgeRetriever` protocol; when Agent #2 needs company-wide knowledge post-MVP, `knowledge/` extracts cleanly into `services/knowledge-service/` behind the same internal contract.

---

## 3. Target Repository Layout

```text
SharpPace/
├── backend/                              # Django / DRF
├── frontend/                             # React + JS/JSX + MUI
├── agents/
│   ├── platform-planner/                 # NEW stateless FastAPI project
│   │   ├── src/
│   │   │   ├── infrastructure/           # config, logging, HMAC/Redis nonce auth
│   │   │   ├── modules/
│   │   │   │   ├── health/
│   │   │   │   ├── execution_context/
│   │   │   │   ├── agent_registry/
│   │   │   │   ├── planner/
│   │   │   │   ├── orchestration/
│   │   │   │   ├── response_guard/
│   │   │   │   └── observability/
│   │   │   └── main.py
│   │   ├── tests/
│   │   ├── Dockerfile
│   │   ├── pyproject.toml
│   │   └── README.md
│   └── customer-support-agent/           # MIGRATED from ai/
│       ├── migrations/                   # Phase 7 Alembic (pgvector)
│       ├── src/
│       │   ├── infrastructure/
│       │   ├── modules/
│       │   │   ├── health/
│       │   │   ├── execution_context/
│       │   │   ├── llm/
│       │   │   ├── knowledge/
│       │   │   ├── agent/
│       │   │   └── tools/                # Added in Task 8.05
│       │   └── main.py
│       ├── tests/
│       ├── Dockerfile
│       ├── alembic.ini
│       ├── pyproject.toml
│       └── README.md
├── packages/
│   └── agent-contracts/                  # Versioned Pydantic schemas + HMAC helper ONLY
│       ├── src/agent_contracts/
│       │   ├── v1/                       # AgentRequest, AgentResponse, ExecutionBudget, ErrorEnvelope
│       │   └── signing.py                # Shared HMAC-SHA256 + X-Key-Id canonical signer/verifier
│       ├── tests/
│       └── pyproject.toml
├── docs/
└── infrastructure/
```

---

## 4. Versioned Agent Runtime Contract (`v1`) & Security

All schemas live in `packages/agent-contracts` with `ConfigDict(extra="forbid")`.

### 4.1 `AgentRequest` (`v1`)
- `contract_version: Literal["1.0"]`
- `execution_id: UUID`, `root_execution_id: UUID`, `parent_execution_id: UUID | None`, `correlation_id: str`
- `agent_id: str` (must match target service's registered ID)
- `context: ExecutionContext` (Django-originated `organisation_id`, `agent_version`, `conversation_id`, `knowledge_base_ids`, attenuated `allowed_capabilities`)
- `budget: ExecutionBudget` (`max_delegation_depth`, `remaining_llm_calls`, `remaining_tool_calls`, `max_tool_rounds`, `deadline_epoch_ms`)
- `message: str` (size-capped) + optional structured `task_payload`

### 4.2 `AgentResponse` (`v1`)
- `contract_version: Literal["1.0"]`
- `execution_id: UUID`, `agent_id: str`
- `status: Literal["completed", "needs_clarification", "escalated", "refused", "failed", "partial"]`
- `answer: str | None`, `answer_status: Literal["cited", "partial", "no_source"] | None`
- `citations: list[Citation]` (customer-safe `display_title`, `fetched_at`)
- `escalation_required: bool`, `escalation_reason: str | None`
- `error_code: str | None` (fixed safe code; never raw exceptions)
- `telemetry: SafeExecutionTelemetry` (token counts, latency, tool-call count; never raw prompts/secrets)

### 4.3 Service-to-Service Authentication
- Reuses the approved Phase 7 HMAC scheme (`METHOD\npath\nsorted_query\ntimestamp\nnonce\nsha256(body)`), `X-Key-Id` (up to 2 active keys per direction for zero-downtime rotation, >= 32 bytes), 30s past / 5s future window, and Redis nonce replay (`SET nonce:{key_id}:{nonce} 1 NX EX 60`).
- **Separate per-hop keys:** `DJANGO_TO_PLANNER_KEYS`, `PLANNER_TO_AGENT_KEYS`, `AGENT_TO_DJANGO_KEYS`.
- TLS required in all deployed environments; private agent endpoints never exposed to the public internet.

---

## 5. Migration Plan & Safeguards (`ai/` -> `agents/customer-support-agent/`)

Before any file is moved:
1. Inspect the live repository tree and produce an exact source-to-destination move map covering:
   - `ai/` -> `agents/customer-support-agent/` (using `git mv` to preserve Git history).
   - `docker-compose.yml` (`ai`, `ai-worker`, `ai-beat` build contexts + new `platform-planner` service).
   - `scripts/run-ai-tests.ps1` and CI workflow paths (`.github/workflows/`).
   - `backend/app/app_settings/settings/` (`AI_SERVICE_BASE_URL` pointing to `platform-planner`).
   - `.env.example`, Terraform/deployment references, and `README.md`.
2. Define exact rollback steps (`git revert` of the move commit restores `ai/` and Compose/CI config cleanly).
3. Verify `packages/agent-contracts` installs cleanly as an editable local dependency in both `platform-planner` and `customer-support-agent` Dockerfiles and test environments.

---

## 6. Test-First (RED -> GREEN) Plan

1. **Contract tests (`packages/agent-contracts/tests/`):** Valid `v1` request/response round-trip; unsupported version rejected; `extra="forbid"` rejects smuggled fields; oversized payload rejected; shared HMAC test vectors pass in Django, `platform-planner`, and `customer-support-agent`.
2. **Platform Planner tests (`agents/platform-planner/tests/`):** HMAC + Redis nonce replay rejected; unknown/disabled/unentitled agent refused; deterministic MVP routing delegates to `customer-support-agent` with `0` LLM calls; capability attenuation strips non-support capabilities; budget deadline/depth enforced; timeout/malformed agent response handled safely; platform response guard runs before delivery.
3. **Migration & independent runtime tests (`agents/customer-support-agent/tests/`):** All existing Phase 6 & 7 unit/integration tests pass from the new root; `alembic check` and Celery worker startup succeed; HMAC Hop 2 rejects missing/forged signatures; Docker Compose health checks pass for both `platform-planner` and `customer-support-agent`.

---

## 7. Deliverables & Acceptance Criteria

Task 8.01 is complete when:
- [ ] This ADR, target directory layout, and `v1` runtime contract are approved.
- [ ] Exact `ai/` -> `agents/customer-support-agent/` migration map (code, tests, Docker/Compose, CI, env vars, rollback) is inspected and approved.
- [ ] `packages/agent-contracts/` and `agents/platform-planner/` skeleton RED tests are written and verified failing for the expected reason.
- [ ] No destructive file moves or Compose/CI edits occur until owner approval is granted.
