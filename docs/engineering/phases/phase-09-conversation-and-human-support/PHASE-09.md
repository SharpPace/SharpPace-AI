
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

## Tasks moved from Phase 4

Moved from Phase 4 by decision OB-1 (`docs/engineering/phases/phase-04-core-business-domain/phase-04-consolidated-proposal.md` §1). Task numbers are unchanged for traceability.

### Task 4.08 — Conversations

Define:

- Conversation.
- Organisation.
- Agent.
- Customer or visitor identity.
- Channel.
- Status.
- Assignment.
- Created and updated timestamps.

### Task 4.09 — Messages

Define:

- Conversation.
- Sender type.
- Message content.
- Message metadata.
- Delivery status.
- Timestamp.
- Related execution where appropriate.

### Task 4.10 — Customer records

Define the minimum customer identity needed for support.

Avoid collecting unnecessary personal information.

### Task 4.11 — Support tickets

Define:

- Ticket identifier.
- Organisation.
- Conversation.
- Customer.
- Status.
- Priority.
- Category.
- Assignment.
- Resolution.
- Timestamps.

### Task 4.12 — Escalations

Define:

- Escalation reason.
- Conversation.
- Ticket.
- Assigned staff member.
- Priority.
- Status.
- Escalation history.

## Tasks moved from Phase 5

Moved from Phase 5 by decision P5-S1 (`docs/engineering/phases/phase-05-core-rest-api/phase-05-consolidated-proposal.md` §1, P5-S1). Task numbers are unchanged for traceability.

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
