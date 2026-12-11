
# PHASE 6 — AI SERVICE FOUNDATION

**Objective:** Establish the independent AI execution service using FastAPI and LangGraph.

### Task 6.01 — FastAPI project structure

Define:

- Application entry point.
- Route organisation.
- Configuration.
- Dependency injection.
- Error handling.
- Logging.
- Health checks.
- Test structure.

### Task 6.02 — Internal service authentication

Define:

- Service identity.
- Authentication mechanism.
- Request validation.
- Trust boundaries.
- Request signing or token verification.
- Replay considerations.
- Error handling.

### Task 6.03 — Execution context

Define the validated context received from Django:

- Organisation identifier.
- User identifier where applicable.
- Agent identifier.
- Conversation identifier.
- Allowed capabilities.
- Permission context.
- Correlation identifier.

Do not accept arbitrary frontend-supplied permissions as trusted execution context.

### Task 6.04 — LLM provider abstraction

Define:

- Provider interface.
- Model configuration.
- Credentials handling.
- Timeout.
- Retry policy.
- Rate limits.
- Failure handling.
- Provider observability.

### Task 6.05 — LangGraph foundation

Define:

- Graph state.
- Input schema.
- Output schema.
- Node responsibilities.
- Edges.
- Conditional transitions.
- Error paths.
- Execution limits.

### Task 6.06 — Agent execution lifecycle

Define:

- Request validation.
- Context preparation.
- Agent configuration loading.
- Knowledge retrieval.
- Tool selection.
- Response generation.
- Output validation.
- Escalation decision.
- Execution logging.

### Task 6.07 — Execution history

Track:

- Execution identifier.
- Agent version.
- Start and end time.
- Execution status.
- Node results where safe.
- Tool usage.
- Error category.
- Token and cost metadata where available.

Avoid logging secrets or unnecessarily retaining sensitive content.

### Task 6.08 — AI service tests

Test:

- Valid execution context.
- Invalid execution context.
- Authentication failure.
- Missing agent.
- Invalid configuration.
- Provider timeout.
- Provider error.
- Graph failure.
- Invalid output.
- Execution limits.

### Phase 6 acceptance criteria

- FastAPI service starts successfully.
- Internal authentication works.
- Execution context is validated.
- LangGraph executes a controlled basic flow.
- Failure handling works.
- Tests pass.


---

## Phase 6 close-out record

**Status:** Completed with open items. Tasks 6.01–6.08 are GREEN in `docs/engineering/task-status.md`. Source of the per-task approvals: `docs/engineering/phases/phase-06-ai-service-foundation/phase-06-consolidated-proposal.md`.

**Evidence (2026-12-10):**

- AI test suite: 158 passed, 0 failed, 0 skipped (`scripts/run-ai-tests.ps1`, from `ai/` with `ai/.venv`).
- Coverage: 100% of `src` (gate 80%, `fail_under` in `ai/pyproject.toml`).
- Static checks: ruff check, ruff format, and mypy clean.
- Commit for the test runner: `f2754e4` on branch `phase-6`. The `ai/` service itself is still untracked and uncommitted.

**Acceptance criteria against this phase:**

| Criterion | Result |
|---|---|
| FastAPI service starts successfully | Verified by the app factory and test suite. Not yet run as a live server with real `AI_*` settings. |
| Internal authentication works | Verified: HMAC over method, path, timestamp, nonce, and body hash; replay protection; nonce store fails closed at capacity (D-12a). |
| Execution context is validated | Verified: strict models, `extra="forbid"`, `agents.execute` gate returning 403. |
| LangGraph executes a controlled basic flow | Verified with mocked provider: prepare → generate → validate → decide_escalation, bounded retry, recursion backstop. |
| Failure handling works | Verified: provider timeout, throttling, unavailable, auth, and invalid-request errors each map to a defined outcome. |
| Tests pass | Verified: see evidence above. |

**Open items (carried forward):**

1. **D-5, Bedrock model ID and region.** Not confirmed. No live Bedrock call has been made.
2. **Compose integration.** `docker-compose.yml` has no `ai` service. `ai/Dockerfile` exists on port 8001 but is unreferenced. Adding the service needs owner approval.
3. **Nonce store is per-process (D-3).** Multi-worker deployment needs a shared store such as Redis before it is enabled.
4. **Requested-capability check (D-6, partial).** Not implemented, because the request has no capability field yet.
5. **Escalation detail must not reach customers.** To be covered by a Phase 9 test.
6. **Amos packs.** AmosProduction and AmosFastapi were not re-checked at close-out.
7. **Git state.** Nothing pushed. The rest of `ai/` is untracked. Test runner committed as `f2754e4`.

**Next phase:** Phase 7 (knowledge and RAG) depends on the D-5 decision for embedding and model configuration, which is still open.
