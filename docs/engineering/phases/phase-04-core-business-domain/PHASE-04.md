
# PHASE 4 — CORE BUSINESS DOMAIN

**Objective:** Implement the main business data structures required by the MVP.

All models must follow the approved ERD and tenant model.

**Scope (decision OB-1, owner-approved 2026-12-09).** Phase 4 covers the `agents` app (tasks 4.01–4.03), the domain audit event in the `audit` app (4.14) and model relationship verification (4.15). Tasks 4.04–4.13 moved to later phases so that each domain is built in the phase that owns it. Their full text is kept in the target phase file, with the original task number, so traceability is preserved. Approved designs are in `docs/engineering/phases/phase-04-core-business-domain/phase-04-consolidated-proposal.md`; the review record is in `phase-04-spec.md` in this folder. Status is kept only in `docs/engineering/task-status.md`.

### Task 4.01 — Agent model

Define:

- Agent identity.
- Organisation.
- Name.
- Description.
- Agent type.
- Status.
- Configuration version.
- Model configuration reference.
- Created by.
- Updated by.
- Timestamps.

### Task 4.02 — Agent configuration

Define:

- Instructions.
- Behaviour settings.
- Allowed capabilities.
- Knowledge configuration.
- Escalation configuration.
- Response configuration.
- Version history.
- Validation.

Secrets must not be stored as ordinary configuration text.

### Task 4.03 — Agent publishing and lifecycle

Define:

- Draft.
- Published.
- Paused.
- Archived.
- Version activation.
- Rollback strategy.

### Task 4.04 — Knowledge base

Moved to Phase 7 (OB-1). Full text: `PHASE-07.md`, section "Tasks moved from Phase 4".

### Task 4.05 — Knowledge sources

Moved to Phase 7 (OB-1). Full text: `PHASE-07.md`, section "Tasks moved from Phase 4".

### Task 4.06 — Document management

Moved to Phase 7 (OB-1). Full text: `PHASE-07.md`, section "Tasks moved from Phase 4".

### Task 4.07 — Knowledge processing records

Moved to Phase 7 (OB-1). Full text: `PHASE-07.md`, section "Tasks moved from Phase 4".

### Task 4.08 — Conversations

Moved to Phase 9 (OB-1). Full text: `PHASE-09.md`, section "Tasks moved from Phase 4".

### Task 4.09 — Messages

Moved to Phase 9 (OB-1). Full text: `PHASE-09.md`, section "Tasks moved from Phase 4".

### Task 4.10 — Customer records

Moved to Phase 9 (OB-1). Full text: `PHASE-09.md`, section "Tasks moved from Phase 4".

### Task 4.11 — Support tickets

Moved to Phase 9 (OB-1). Full text: `PHASE-09.md`, section "Tasks moved from Phase 4".

### Task 4.12 — Escalations

Moved to Phase 9 (OB-1). Full text: `PHASE-09.md`, section "Tasks moved from Phase 4".

### Task 4.13 — Integrations

Moved to Phase 8 (OB-1). Full text: `PHASE-08.md`, section "Tasks moved from Phase 4".

### Task 4.14 — Audit events

Define:

- Actor.
- Organisation.
- Action.
- Resource type.
- Resource identifier.
- Timestamp.
- Correlation identifier.
- Relevant non-sensitive metadata.

Audit records must not unnecessarily store secrets or sensitive message content.

### Task 4.15 — Model relationship verification

Review:

- Foreign keys.
- Cardinality.
- Deletion behaviour.
- Tenant ownership.
- Unique constraints.
- Indexes.
- Query patterns.
- Circular dependencies.

### Phase 4 acceptance criteria

For the Phase 4 scope above:

- All approved Phase 4 models are implemented.
- Model tests pass.
- Relationships match the ERD.
- Tenant ownership is explicit.
- Constraints and indexes are verified.
- Sensitive information is protected.

