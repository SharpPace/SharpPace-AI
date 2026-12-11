
# PHASE 8 — AGENT TOOLS AND INTEGRATIONS

**Objective:** Allow agents to use explicitly authorised business tools.

### Task 8.01 — Tool architecture

Define:

- Tool registry.
- Tool schemas.
- Input validation.
- Output validation.
- Permission requirements.
- Execution timeouts.
- Retry behaviour.
- Audit records.

### Task 8.02 — Product information tool

Support approved product information retrieval.

### Task 8.03 — Order status tool

Where an approved e-commerce integration exists, support read-only order status retrieval.

### Task 8.04 — Support ticket creation tool

Allow an agent to create a support ticket under approved rules.

### Task 8.05 — Tool permission validation

Every tool must independently validate that:

- The tool is enabled.
- The organisation has the integration.
- The execution context is valid.
- The requested operation is permitted.
- The target resource belongs to the correct tenant.

### Task 8.06 — Human approval and escalation

Require human review for operations that are outside the approved autonomous capabilities.

### Task 8.07 — Integration credentials

Define:

- Secure storage.
- Access restrictions.
- Rotation.
- Revocation.
- Connection testing.
- Credential redaction.

### Task 8.08 — Tool execution tests

Test:

- Valid tool call.
- Invalid input.
- Missing integration.
- Invalid credentials.
- Permission denial.
- Tenant mismatch.
- Timeout.
- Provider error.
- Duplicate request.
- Unsafe operation.

### Task 8.09 — Safety restrictions

The MVP agent must not autonomously:

- Issue refunds.
- Cancel orders.
- Process payments.
- Change customer accounts.
- Make binding commitments.
- Perform unapproved state-changing actions.

### Phase 8 acceptance criteria

- Tools are explicitly registered.
- Permissions are enforced.
- Tool inputs and outputs are validated.
- Tool actions are auditable.
- Unsafe operations are blocked.
- Tests pass.

## Tasks moved from Phase 4

Moved from Phase 4 by decision OB-1 (`docs/engineering/phases/phase-04-core-business-domain/phase-04-consolidated-proposal.md` §1). Task numbers are unchanged for traceability.

### Task 4.13 — Integrations

Define:

- Integration type.
- Organisation.
- Connection status.
- Configuration reference.
- Credential reference.
- Last successful sync.
- Error state.

Credentials must be stored securely using the approved secrets strategy.

## Tasks moved from Phase 5

Moved from Phase 5 by decision P5-S1 (`docs/engineering/phases/phase-05-core-rest-api/phase-05-consolidated-proposal.md` §1, P5-S1). Task numbers are unchanged for traceability.

### Task 5.10 — Integration APIs

Implement:

- List available integrations.
- Connect integration.
- Validate connection.
- Disconnect integration.
- Retrieve connection status.
