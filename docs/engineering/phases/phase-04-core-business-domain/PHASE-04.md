
# PHASE 4 — CORE BUSINESS DOMAIN

**Objective:** Implement the main business data structures required by the MVP.

All models must follow the approved ERD and tenant model.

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

Define:

- Knowledge base.
- Organisation.
- Name.
- Description.
- Status.
- Ownership.
- Timestamps.

### Task 4.05 — Knowledge sources

Define supported source types:

- Website.
- Document.
- Manually entered content.

Track:

- Source identity.
- Original location.
- Processing status.
- Refresh status.
- Last successful processing.
- Error information.
- Ownership.

### Task 4.06 — Document management

Define:

- Document metadata.
- File reference.
- File type.
- File size.
- Processing state.
- Upload owner.
- Storage reference.
- Retention requirements.

### Task 4.07 — Knowledge processing records

Track:

- Processing job.
- Source.
- Processing version.
- Extraction status.
- Chunking status.
- Embedding status.
- Failure reason.
- Completion time.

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

- All approved models are implemented.
- Model tests pass.
- Relationships match the ERD.
- Tenant ownership is explicit.
- Constraints and indexes are verified.
- Sensitive information is protected.

