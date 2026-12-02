
# PHASE 9 — CONVERSATION AND HUMAN SUPPORT

**Objective:** Connect the customer-facing chat experience with the agent and staff workflow.

### Task 9.01 — Conversation lifecycle

Define:

- Conversation creation.
- Conversation status.
- Message ordering.
- Customer identity.
- Agent association.
- Staff assignment.
- Closure and reopening.

### Task 9.02 — Customer message processing

Implement the approved sequence:

1. Receive message.
2. Validate request.
3. Resolve conversation.
4. Resolve organisation and agent.
5. Authenticate and validate execution context.
6. Invoke AI service.
7. Retrieve knowledge.
8. Execute permitted tools.
9. Validate response.
10. Store message and execution metadata.
11. Return response.

### Task 9.03 — Human escalation workflow

Implement:

- Escalation triggers.
- Escalation reasons.
- Priority.
- Staff assignment.
- Conversation handover.
- Resolution.
- Reopening.

### Task 9.04 — Agent handover

Ensure the agent does not continue acting autonomously when a conversation requires human handling.

### Task 9.05 — Widget API

Define the secure API contract for the embeddable customer chat widget.

### Task 9.06 — Conversation security

Test:

- Conversation ownership.
- Tenant isolation.
- Customer access.
- Staff access.
- Agent access.
- Message integrity.
- Rate limits.

### Phase 9 acceptance criteria

- Conversations work end to end.
- AI responses are linked to the correct conversation.
- Escalations work.
- Human staff can take over.
- Conversation permissions are enforced.

