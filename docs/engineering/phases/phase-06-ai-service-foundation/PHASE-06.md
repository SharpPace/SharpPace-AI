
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

