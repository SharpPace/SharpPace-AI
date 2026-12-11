# SharpPace Phase 4 — Final Architecture Review and Correction

## Objective

Review the complete document:

`phase_4_consolidated_proposal_revised.md`

Produce a final, internally consistent Phase 4 proposal that follows SharpPace's approved architecture, repository conventions, security requirements and TDD workflow.

This is a correction and validation exercise only.

**Do not implement application code, create migrations in the repository, modify tests, commit, push or start Phase 4 implementation.**

The final output must be suitable for project-owner approval.

## 1. Mandatory source-of-truth review

Read and compare these actual repository sources:

1. `CLAUDE.md`
2. `docs/product/PRD.md`
3. `docs/engineering/Master-Development-Roadmap.md`
4. `docs/engineering/phases/phase-01-django-project-foundation/PHASE-01.md`
5. `docs/engineering/phases/phase-01-django-project-foundation/phase-01-spec.md`
6. `docs/engineering/architecture/database-erd.md`
7. `docs/engineering/architecture/database-erd-logical.md`
8. `docs/engineering/architecture/rbac-design.md`
9. `docs/engineering/architecture/security-and-privacy-strategy.md`
10. Existing Django model, tenancy, audit, settings and test implementations.

Also follow the mandatory source check in `CLAUDE.md` §8a:

- AmosDrf documentation through `amos-remote`.
- Context7 documentation for Django 5.2.20.
- Relevant existing repository conventions.
- Tavily research where external security or database guidance is useful.

If a required source is unavailable, report it. Do not pretend it was consulted.

Include a Sources Consulted table in the revised proposal.

## 2. Resolve the application-boundary conflict

There is a conflict between the Master Development Roadmap and the approved Phase 1 application map.

The Phase 1 map specifies:

- `agents`: Phase 4.
- `knowledge`: Phase 7.
- `integrations`: Phase 8.
- `conversations`: Phase 9.
- `support`: Phase 9.

The Phase 4 roadmap currently includes tasks for knowledge, conversations, support tickets, escalations and integrations.

Do not silently override either document.

Produce a decision table identifying:

- The conflicting source documents.
- The affected tasks.
- The proposed application ownership.
- The proposed implementation phase.
- The consequences of moving the work.
- Your recommended resolution.

Preserve the current owner-approved decisions unless an explicit decision is needed.

Wait for project-owner approval of any conflict that cannot be resolved from existing approved records.

## 3. Reconcile the ERD

Compare every proposed model, field, relationship, cardinality, identifier and deletion policy against the approved ERD.

In particular, review:

- BigAutoField versus UUID primary-key strategy.
- `KnowledgeSource` → `Agent` versus `KnowledgeSource` → `KnowledgeBase`.
- `Conversation` → `ChannelConnection`.
- `Conversation` → `assigned_team`.
- `SupportTicket` and `HumanEscalation`.
- `DomainAuditEvent` actor and organisation references.
- Integration secret references and verification timestamps.

If an owner-approved decision changes the ERD, identify the exact ERD changes required.

Do not claim that the model proposal matches the approved ERD while these differences remain undocumented.

## 4. Database-enforced tenant isolation

This is a critical requirement.

The current proposal defers composite foreign keys and relies on model and service validation.

That is not sufficient as a database-level guarantee.

Django's `save()` does not automatically call `full_clean()`. QuerySet and bulk operations can bypass model `save()` and model signals. PostgreSQL referential-integrity checks also bypass RLS.

Review a PostgreSQL 18 implementation using:

- A surrogate primary key retained for Django compatibility.
- A unique key on `(organisation_id, id)` for tenant-owned parent records.
- Composite foreign keys on child relationships.
- Appropriate composite uniqueness for relationships requiring more than two columns.
- Correct `ON DELETE` behaviour, including nullable relationships.
- Explicit SQL migrations where Django does not represent the required constraint.

For Agent.active_version, the database relationship must guarantee both:

- The version belongs to the same organisation.
- The version belongs to that particular Agent.

Do not use composite primary keys as a shortcut without checking Django's relationship limitations.

Create a relationship-by-relationship table covering all tenant-owned foreign keys.

For each relationship, state:

1. Parent model.
2. Child model.
3. Tenant columns.
4. Database constraint.
5. Delete behaviour.
6. Whether it is nullable.
7. Required tests.

If a relationship cannot receive database-level enforcement, document the residual risk and compensating protection. Do not describe application validation as equivalent to a database constraint.

## 5. Model validation and write paths

For every model, distinguish:

- Database constraints.
- Explicit `full_clean()` validation.
- Service-layer business validation.
- Model `save()` behaviour.
- Bulk ORM operations.
- Raw SQL and administrative write paths.

Do not use `save()` as the sole security or integrity boundary.

Ensure that validation requirements remain correct for creates, updates, reassignment, bulk operations and background workers.

Review the actual `TenantManager` implementation before describing its behaviour.

## 6. Agent and AgentVersion lifecycle

Define the complete state machine.

Review:

- Draft creation.
- Draft editing.
- Publication.
- Activation.
- Pause.
- Resume.
- Rollback.
- Version archival.
- Agent archival.
- Restoration policy.
- Hard deletion policy.

Resolve the following issues:

1. Publishing a new version must not unintentionally unpause an Agent.
2. Activating or rolling back must not silently change a paused Agent's state.
3. A published configuration must not be modified during a draft-to-published transition.
4. Published and archived snapshots must be protected against bulk updates and raw database writes.
5. Hard deletion must not be prohibited only by service convention.
6. Define an explicit version-archival operation.
7. Define whether an Agent can have a draft version while another version remains active.
8. Define the meaning of `config_version` when no active version exists.
9. Ensure concurrent version creation, publication, activation, rollback and archival remain consistent.

Consider database-level enforcement for immutable published configuration.

Use transaction locking consistently. Test concurrency against PostgreSQL using the correct transactional test approach, not a test that only appears to pass because Django wraps it in an outer transaction.

### Configuration validation

The roadmap's Task 4.02 explicitly requires configuration validation.

Define:

- Configuration schema version.
- Required configuration keys.
- Optional keys and defaults.
- Unknown-key handling.
- Instructions and behaviour settings.
- Allowed capabilities.
- Knowledge configuration.
- Escalation configuration.
- Response configuration.
- Secret-reference rules.
- Configuration size limits.

Knowledge-base references embedded in JSON configuration must be checked against the Agent's organisation.

Define how configuration schema changes affect historical versions.

## 7. Domain-specific completeness

### Knowledge

Define the complete models and validation rules for:

- KnowledgeBase.
- KnowledgeSource.
- KnowledgeDocument.
- KnowledgeIngestionJob.

Clarify:

- Source lifecycle and refresh status.
- Last successful processing versus last attempted processing.
- Processing job lifecycle and retry behaviour.
- Idempotency expectations.
- File-size and metadata constraints.
- Storage-reference handling.
- Content-hash format.
- Retention fields.

URL validation is not SSRF protection. Explicitly reserve DNS resolution, private-IP blocking, redirect validation and bounded fetching for the later ingestion implementation.

### Conversations and messages

Define:

- All Conversation statuses and allowed transitions.
- `resolved_at` and `closed_at` consistency.
- What happens when a resolved conversation receives a new customer message.
- What happens when a closed conversation receives a new message.
- Message sender identity requirements.
- Membership suspension and deletion behaviour.
- Assignment behaviour when a membership becomes inactive.
- Metadata schema, redaction and size limits.

There is a potential inconsistency between `sender_type="staff"` requiring a membership and `sender_membership` using `SET_NULL`.

Resolve this explicitly. A deletion action must not silently leave a message violating its own sender invariant.

### SupportTicket

Define all required fields, standalone creation requirements, status transitions, priority and resolution semantics.

Ensure the ticket remains intelligible when its conversation is removed or anonymised.

### HumanEscalation

Include the roadmap requirements for:

- Escalation reason.
- Conversation.
- Ticket.
- Assigned staff member.
- Priority.
- Status.
- Escalation history.

Define active-escalation cardinality and lifecycle transitions.

### Integrations

Define:

- Provider and integration type.
- Connection identity.
- Multiple-connection rules.
- Configuration reference.
- Secret-manager reference.
- Verification and successful-sync timestamps.
- Error handling and redaction.

Do not store raw credentials.

## 8. DomainAuditEvent

Resolve the conflict between append-only history and `SET_NULL` foreign keys.

If audit history must be immutable:

- Define whether tenant and actor identifiers should be stored as immutable snapshots.
- Define how the application database role is prevented from updating or deleting events.
- Define database-level protection.
- Define an explicitly privileged, audited retention/purge process if one is required.
- Ensure audit writer input is allowlisted and redacted.
- Define payload size and field restrictions.
- Prevent arbitrary PII, message content, credentials and tokens from entering the event.

Test application writes, queryset operations, bulk operations, cascade behaviour and direct database update/delete attempts.

Do not claim genuine append-only enforcement when only model and manager methods are protected.

## 9. Data protection and retention

Do not leave the entire retention design as an unspecified Phase 11 decision.

Exact durations may remain an owner decision, but Phase 4 must define:

- Data categories and purposes.
- Minimum personal information collected.
- Customer anonymisation and deletion behaviour.
- Conversation and message retention mechanisms.
- Document retention.
- Ingestion and integration error retention.
- Audit retention and tenant closure.
- Legal or operational holds where applicable.
- Backup-expiry implications.
- Redaction requirements for logs, errors and audit events.

Clearly identify which rules must be settled before real customer data enters the system.

## 10. Tests and migration strategy

Update the complete TDD matrix.

Include tests for:

- Every composite tenant-safe foreign key.
- Cross-tenant create and reassignment attempts.
- Database-level rejection using direct database operations.
- Bulk write paths.
- Published version immutability.
- Agent lifecycle transitions.
- Concurrent version operations.
- Audit immutability.
- Membership deletion and sender integrity.
- Ticket and escalation lifecycle.
- Retention and redaction.
- All model constraints and indexes.
- Actual application structure and migration dependencies.

Run concurrency and database-integrity tests against PostgreSQL 18.

Use `TransactionTestCase` or the appropriate pytest-django equivalent for row-locking behaviour.

Do not weaken tests to make implementation pass.

Migration instructions must distinguish:

- Development-only rollback.
- Safe reversible migrations.
- Destructive migrations.
- Production forward-only changes.
- Backup and restore requirements.

Do not describe `migrate app zero` as a safe general production rollback.

## 11. Repository accuracy

Verify the actual working tree and remote `main` separately.

The remote repository currently does not contain `backend/app/agents` or the claimed `agents/tests/test_agent_model.py`.

Verify whether local uncommitted tests or files exist before describing them as existing.

The current `pyproject.toml` does not include `accounts` in `testpaths`. Do not claim that it is being preserved without verifying and explaining the actual change.

Update the app structure plan consistently with the approved Phase 1 map.

## 12. Output requirements

Return:

1. Final conflict and owner-decision register.
2. Reconciled application-boundary plan.
3. ERD traceability table.
4. Complete model inventory.
5. Tenant-safe relationship matrix.
6. Agent lifecycle state machine.
7. Configuration validation specification.
8. Audit immutability specification.
9. Data protection and retention specification.
10. Migration and rollback strategy.
11. Complete task-by-task plan.
12. Expanded TDD test matrix.
13. Sources Consulted table.
14. Explicit residual risks.
15. Final implementation-readiness verdict.

Every section must agree with the others.

Do not label the proposal implementation-ready while critical architectural conflicts remain unresolved.

**Stop after delivering the revised proposal. Do not write implementation code or modify the repository. Wait for project-owner approval.**