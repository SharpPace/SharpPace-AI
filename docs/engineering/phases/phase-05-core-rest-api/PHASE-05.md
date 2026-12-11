
# PHASE 5 — CORE REST API

**Status:** Completed 2026-12-10 for Tasks 5.01 to 5.05, 5.11 and 5.12. Tasks 5.06 to 5.10 moved to Phases 7, 8 and 9 (P5-S1). Record: `phase-05-spec.md` in this folder. Proposal: `docs/engineering/phases/phase-05-core-rest-api/phase-05-consolidated-proposal.md`.

**Objective:** Expose the core business capabilities through secure, validated DRF APIs.

### Task 5.01 — API conventions

Define:

- URL versioning.
- Response structure.
- Error structure.
- Pagination.
- Filtering.
- Sorting.
- Validation.
- Status codes.
- Authentication.
- Permission conventions.

### Task 5.02 — Organisation APIs

Implement approved operations for:

- Create organisation.
- Retrieve organisation.
- Update organisation.
- List memberships.
- Organisation settings.

### Task 5.03 — Membership APIs

Implement:

- Invite member.
- Accept invitation.
- Retrieve members.
- Update membership.
- Suspend membership.
- Remove membership.

### Task 5.04 — Role APIs

Implement:

- List roles.
- Create custom role.
- Update role.
- Assign permissions.
- Assign role.
- Revoke role.

### Task 5.05 — Agent APIs

Implement:

- Create agent.
- Retrieve agent.
- Update agent.
- List agents.
- Pause agent.
- Publish agent.
- Archive agent.
- Retrieve agent versions.

### Task 5.06 — Knowledge APIs

Moved to Phase 7 (P5-S1). Full text: `phase-07-knowledge-and-rag/PHASE-07.md`, section "Tasks moved from Phase 5".

### Task 5.07 — Conversation APIs

Moved to Phase 9 (P5-S1). Full text: `phase-09-conversation-and-human-support/PHASE-09.md`, section "Tasks moved from Phase 5".

### Task 5.08 — Support APIs

Moved to Phase 9 (P5-S1). Full text: `phase-09-conversation-and-human-support/PHASE-09.md`, section "Tasks moved from Phase 5".

### Task 5.09 — Escalation APIs

Moved to Phase 9 (P5-S1). Full text: `phase-09-conversation-and-human-support/PHASE-09.md`, section "Tasks moved from Phase 5".

### Task 5.10 — Integration APIs

Moved to Phase 8 (P5-S1). Full text: `phase-08-agent-tools-and-integrations/PHASE-08.md`, section "Tasks moved from Phase 5".

### Task 5.11 — Audit APIs

Expose only the audit information that the requesting user is authorised to access.

### Task 5.12 — API security tests

Test:

- Authentication.
- Tenant isolation.
- Role permissions.
- Object ownership.
- Invalid payloads.
- Missing fields.
- Invalid state transitions.
- Unauthorized operations.
- Rate-limiting requirements.

### Phase 5 acceptance criteria

- API contracts are documented.
- All endpoint tests pass.
- Permissions are enforced.
- Tenant isolation is preserved.
- Error responses are consistent.
- API documentation is available.

