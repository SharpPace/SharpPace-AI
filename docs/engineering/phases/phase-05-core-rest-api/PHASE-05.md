
# PHASE 5 — CORE REST API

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

Implement:

- Create knowledge base.
- Retrieve knowledge base.
- Add source.
- Upload document.
- List sources.
- Refresh source.
- Retrieve processing status.
- Remove source.

### Task 5.07 — Conversation APIs

Implement:

- Start conversation.
- Retrieve conversation.
- List conversations.
- Retrieve messages.
- Send message.
- Update conversation status.
- Assign conversation.

### Task 5.08 — Support APIs

Implement:

- Create support ticket.
- Retrieve ticket.
- Assign ticket.
- Update priority.
- Update status.
- Record resolution.

### Task 5.09 — Escalation APIs

Implement:

- Create escalation.
- Assign escalation.
- Retrieve escalation.
- Update escalation status.
- Resolve escalation.

### Task 5.10 — Integration APIs

Implement:

- List available integrations.
- Connect integration.
- Validate connection.
- Disconnect integration.
- Retrieve connection status.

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

