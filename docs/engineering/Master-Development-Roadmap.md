# SharpPace AI — Master Development Roadmap & AI Agent Execution Specification

**Document:** `docs/engineering/Master-Development-Roadmap.md`  
**Product:** SharpPace AI Business Operations Agent Platform  
**Document version:** 1.0  
**Status:** Draft — awaiting project-owner approval  
**Development methodology:** Test-Driven Development (TDD)  
**Primary implementation language:** Python (backend), JavaScript/JSX (frontend)

---

# PART A — GOVERNING DEVELOPMENT RULES

## 1. Purpose

This document is the central development instruction for SharpPace AI.

It defines:

- How the application must be developed.
- How AI coding agents must operate.
- Which files AI agents may modify directly.
- Which files must be proposed in Markdown for human approval.
- How TDD must be applied.
- How development phases and tasks are organised.
- How code is reviewed, approved, integrated and tested.
- What constitutes completion of a task or phase.

All AI coding agents must read and follow this document before performing development work.

The project owner is the final authority on backend implementation approval.

## 2. Approved Technology Stack

### 2.1 Frontend

| Component | Technology |
|---|---|
| Framework | React |
| Build tool | Vite |
| Language | JavaScript |
| Component format | JSX |
| UI library | Material UI (MUI) |
| Styling | MUI styling system and approved CSS |
| API communication | REST APIs |
| Testing | Appropriate JavaScript testing framework |

**TypeScript is prohibited.**

Do not create `.ts` or `.tsx` files unless the project owner explicitly changes this decision.

### 2.2 Core backend

| Component | Technology |
|---|---|
| Framework | Django |
| API framework | Django REST Framework |
| Language | Python |
| Database | PostgreSQL |
| Authentication | Approved Django authentication and token strategy |
| Background jobs | Celery |
| Message broker/cache | Redis |
| Testing | pytest and appropriate Django testing utilities |

### 2.3 AI service

| Component | Technology |
|---|---|
| API framework | FastAPI |
| Agent orchestration | LangGraph |
| Language | Python |
| Retrieval | RAG |
| Vector storage | pgvector where appropriate |
| Background execution | Integrated asynchronous processing |
| Testing | pytest and appropriate FastAPI testing utilities |

### 2.4 Infrastructure

- Docker.
- Docker Compose.
- Terraform.
- AWS.
- Google Cloud Platform.
- CI/CD.
- Centralised logging and monitoring.
- Managed PostgreSQL and Redis services.

The AWS and GCP environments must remain separately configurable and independently deployable.

## 3. Mandatory AI Agent Permissions

The project uses a controlled implementation model.

### 3.1 Backend application code — conversation only

AI agents MUST NOT directly write, modify, overwrite, delete or refactor backend application code in the IDE.

This applies to:

- Django models.
- Django managers and querysets.
- Django serializers.
- Django views and viewsets.
- Django services.
- Django permissions.
- Django middleware.
- Django authentication.
- Django signals.
- Django admin configuration.
- Django URL configurations.
- Django settings.
- Django migrations.
- Django management commands.
- FastAPI application modules.
- FastAPI routes.
- FastAPI dependencies.
- LangGraph graphs and nodes.
- AI agent tools.
- Retrieval and embedding implementations.
- Backend integrations.
- Background task implementations.
- Backend configuration and supporting modules.

For every backend implementation, the agent must provide the complete proposed file contents in the conversation.

The project owner will manually copy approved code into the repository.

### 3.2 Backend tests — IDE permitted

AI agents MAY directly create, modify, organise and execute backend test files in the IDE.

Examples:

- Unit tests.
- Model tests.
- Serializer tests.
- API tests.
- Permission tests.
- Authentication tests.
- Tenant-isolation tests.
- Service tests.
- Integration tests.
- FastAPI route tests.
- LangGraph node tests.
- Tool execution tests.
- Background-task tests.
- Security tests.

Test configuration files that are not themselves test files must follow the backend implementation restriction and be proposed in Markdown.

### 3.3 Frontend — IDE permitted

AI agents have permission to work directly on frontend implementation.

They may:

- Create and modify React components.
- Create pages and layouts.
- Implement navigation.
- Configure routing.
- Implement forms and validation.
- Implement application state.
- Integrate approved APIs.
- Implement responsive layouts.
- Apply MUI themes and components.
- Create frontend hooks and utilities.
- Create frontend tests.
- Refactor frontend code.
- Run builds and fix frontend issues.

The agent may make any necessary frontend changes within the approved product requirements, architecture, API contracts and design system.

### 3.4 Infrastructure and deployment files

Infrastructure code is subject to a separate review boundary.

AI agents may inspect infrastructure and run approved validation commands.

New or modified Terraform, deployment configuration, CI/CD workflows, Dockerfiles, production configuration and security policies must be proposed for review before being applied.

The project owner must approve changes that create cloud resources, incur costs, modify production infrastructure or change security boundaries.

### 3.5 Prohibited actions

Without explicit project-owner approval, agents must not:

- Bypass the backend code approval process.
- Modify backend implementation to make tests pass.
- Delete valid tests to hide failures.
- Weaken security checks.
- Change approved architecture.
- Introduce unapproved dependencies.
- Change the database design without review.
- Apply production migrations.
- Deploy to production.
- Expose secrets or credentials.
- Claim that proposed code has been implemented.
- Mark tasks complete without evidence.

## 4. Mandatory Test-Driven Development Process

Every backend development task must follow TDD.

The required sequence is:

### Step 1 — Select the task

The project owner identifies a specific phase and task.

Example:

`Phase 1 — Task 01: Define the Custom User Model`

The agent must not start implementing a different task without permission.

### Step 2 — Inspect and understand

Before writing tests, the agent must:

1. Read this specification.
2. Inspect the relevant architecture documents.
3. Inspect the current repository.
4. Review existing backend models and dependencies.
5. Check the related Jira task.
6. Identify previously approved implementation decisions.
7. Identify dependencies on earlier tasks.
8. Identify any missing requirements.

The agent must not invent existing files or assume that unapproved code is already present.

### Step 3 — Produce the test plan

Before creating test files, the agent must explain:

- What behaviour is being tested.
- Why the behaviour is required.
- Which test files will be created or modified.
- Which test cases will be included.
- Expected passing behaviour.
- Expected failure behaviour.
- Security and permission cases.
- Dependencies required to run the tests.

### Step 4 — Write tests first in the IDE

After the test plan is clear, the agent writes the test files directly in the IDE.

Tests must cover the actual requirements.

For example, a user-model task may require tests for:

- Successful user creation.
- Required fields.
- Unique email behaviour.
- Normalised email behaviour, where approved.
- Password handling.
- Invalid input.
- User activation status.
- Superuser behaviour.
- Expected database constraints.

The agent must not implement the backend model while writing these tests.

### Step 5 — Run the initial tests (RED)

The agent executes the relevant tests before the backend implementation exists.

It must report:

- Command executed.
- Number of tests discovered.
- Number passed.
- Number failed.
- Number skipped.
- Failure reasons.
- Whether failures are expected because implementation is missing.

A missing implementation may cause import or collection failures. The agent must distinguish those from test defects and fix test-only problems without implementing backend application code.

### Step 6 — Prepare the backend implementation in Markdown

Once the tests have been written and the initial results reported, the agent prepares the implementation proposal in the conversation.

It must include:

1. Task identifier.
2. Implementation objective.
3. Design explanation.
4. Complete file list.
5. Exact repository paths.
6. Complete code for every file.
7. Dependencies.
8. Database implications.
9. Security implications.
10. Integration requirements.
11. Test coverage mapping.
12. Acceptance criteria.

Every backend file must be complete and ready for manual incorporation.

### Step 7 — Human review and approval

The project owner reviews the proposed implementation.

The agent must wait for an explicit approval.

Possible outcomes:

- Approved.
- Approved with changes.
- Rejected.
- Requires clarification.

If changes are requested, the agent must update the complete affected file in Markdown and resubmit it.

Approval of one file does not automatically approve unrelated files.

### Step 8 — Manual code incorporation

The project owner copies the approved implementation into the IDE.

The agent must not perform the copy or make the same backend implementation changes itself.

### Step 9 — Run tests again (GREEN)

After the owner confirms that the approved code has been incorporated, the agent runs the relevant tests again.

It must report actual results.

If tests fail because of a backend implementation defect:

1. Identify the failing test.
2. Explain the defect.
3. Identify the affected file.
4. Propose the corrected complete file in Markdown.
5. Wait for approval.
6. Allow the owner to incorporate the correction.
7. Run the tests again.

The agent must not silently modify backend application code.

### Step 10 — Refactor and verify

Once tests pass, the agent checks:

- Code quality.
- Maintainability.
- Security.
- Database integrity.
- Performance considerations.
- Error handling.
- Compatibility with existing modules.
- Test coverage.
- Documentation.

Any backend refactoring must also be proposed in Markdown and approved.

### Step 11 — Task completion

The agent provides a completion report and updates the relevant Jira task only when the completion criteria are satisfied.

## 5. Mandatory Backend Code Presentation Format

All backend implementation proposals must follow this format.

### 5.1 Task header

```text
PHASE: [Phase number]
TASK: [Task number]
TASK NAME: [Name]
JIRA ISSUE: [Issue key]
STATUS: Awaiting implementation approval
```

### 5.2 Implementation summary

Explain:

- Business purpose.
- Technical purpose.
- Architectural responsibility.
- Dependencies.
- Expected behaviour.
- Security considerations.

### 5.3 File implementation register

List every file in the order it must be incorporated.

| File number | Exact path | Action | Responsibility |
|---|---|---|---|
| 01 | `backend/path/file.py` | Create | Description |
| 02 | `backend/path/other.py` | Modify | Description |

### 5.4 Complete file delivery

For every file:

**File number:** 01

**Path:** `backend/path/file.py`

**Action:** Create or modify.

**Purpose:** Explanation.

**Dependencies:** Required modules and packages.

**Implementation:**

Provide the complete file in a code block.

Do not provide only fragments when a complete file is required.

Do not use unexplained placeholders, pseudocode or ellipses to omit implementation details.

If a file is too large for one response, split it into numbered consecutive parts and clearly identify their order.

### 5.5 Explanation

Explain the important classes, methods, fields, relationships, validation, error handling and security behaviour.

### 5.6 Test mapping

Map every important implementation behaviour to the corresponding test.

### 5.7 Approval checkpoint

Explicitly state:

`AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.`

## 6. Database and Model Design Rules

Database models must be designed before implementation.

For each model, document:

1. Model name.
2. Business purpose.
3. Database table name.
4. Primary key.
5. Fields.
6. Field types.
7. Required and optional fields.
8. Default values.
9. Foreign keys.
10. Relationship cardinality.
11. Unique constraints.
12. Check constraints.
13. Database indexes.
14. Validation rules.
15. Tenant ownership.
16. Resource ownership.
17. Deletion behaviour.
18. Audit requirements.
19. Expected query patterns.
20. Related models.
21. Migration implications.
22. Required tests.

All relationships must be consistent with the approved ERD.

Do not duplicate data unnecessarily.

Do not introduce circular dependencies without a documented architectural reason.

### 6.1 Migration control

Migrations are backend implementation artefacts.

The agent must:

- Explain the expected schema change.
- Propose migration contents in Markdown when required.
- Identify data migration risks.
- Explain rollback considerations.
- Wait for approval before application.

The agent may inspect migration state and run approved validation commands. It must not silently generate, edit or apply backend migrations.

## 7. Security and RBAC Rules

Security must be built into each feature.

Every protected operation must account for:

- Authentication.
- Tenant identification.
- Role permissions.
- Resource ownership.
- Object-level authorization.
- Data visibility.
- Cross-tenant isolation.
- Input validation.
- Audit logging.
- Sensitive-data handling.
- Error disclosure.

The frontend must never be treated as the authority for permissions.

The backend must independently enforce authorization.

The permission architecture must distinguish:

- Platform-level permissions.
- Organisation-level roles.
- Tenant membership.
- Team membership where required.
- Resource ownership.
- Tenant-wide access.
- Team-scoped access.
- Assigned-resource access.
- Own-resource access.

Critical security tests must include attempts to access resources belonging to another tenant.

## 8. Django and FastAPI Architectural Boundaries

### 8.1 Django responsibilities

Django and DRF own:

- User identity.
- Authentication.
- Organisations.
- Tenant membership.
- RBAC.
- Agent records and configurations.
- Knowledge-source records.
- Conversations.
- Messages.
- Support tickets.
- Human escalations.
- Integration records.
- Audit logs.
- Business permissions.
- Core application APIs.

### 8.2 FastAPI responsibilities

FastAPI and LangGraph own:

- AI execution.
- Agent orchestration.
- Graph state and execution.
- Retrieval workflows.
- Model-provider communication.
- Tool orchestration.
- Response generation.
- Confidence and validation workflows.
- Escalation recommendations.
- AI execution observability.

### 8.3 Service boundary

Django remains the authority for identity, tenancy and business permissions.

Django authenticates the user, resolves the tenant, checks permissions and provides validated execution context to FastAPI.

FastAPI must not independently invent tenant permissions or bypass Django authorization.

FastAPI must not become a second owner of core business records.

AI tools must receive only the context and capabilities required for their specific operation.

All internal service communication must be authenticated and validated.

## 9. Frontend Implementation Rules

Frontend implementation is allowed directly in the IDE.

The agent must:

1. Follow approved product requirements.
2. Follow the approved design system.
3. Use JavaScript and JSX.
4. Use Material UI.
5. Respect API contracts.
6. Respect RBAC capability definitions.
7. Implement responsive layouts.
8. Implement loading states.
9. Implement empty states.
10. Implement error states.
11. Implement success feedback.
12. Validate user input.
13. Avoid exposing sensitive information.
14. Write appropriate frontend tests.
15. Run the frontend build.
16. Report modified files and results.

The visual identity must follow the approved SharpPace logo:

- Neon-inspired.
- Elegant.
- Premium.
- Professional.
- Gradient accents.
- Subtle drop shadows.
- Readable typography.
- Accessible contrast.

Do not invent brand HEX values. Use the approved logo asset as the colour reference.

## 10. AI Agent Task Operating Protocol

At the beginning of each task, the agent must report:

```text
Current phase:
Current task:
Task objective:
Jira issue:
Prerequisites:
Existing files inspected:
Approved dependencies:
Files permitted to modify:
Files prohibited from modifying:
Planned tests:
Expected initial test result:
Implementation approval required:
```

The agent must work only on the selected task unless the project owner authorises additional work.

If an architectural problem is discovered, stop and explain it before proceeding.

If requirements conflict, identify the conflict and request a decision.

Never silently change an approved design.

---

# PART B — DEVELOPMENT ROADMAP

## 11. Roadmap Overview

Development will proceed in dependency order.

| Phase | Name | Primary outcome |
|---|---|---|
| 0 | Development foundation | Repository and development standards |
| 1 | Django project foundation | Working core backend foundation |
| 2 | Identity and authentication | Secure user identity and authentication |
| 3 | Multi-tenancy and RBAC | Tenant isolation and permissions |
| 4 | Core business domain | Agents, knowledge, conversations and support models |
| 5 | Core REST API | Secure and validated business APIs |
| 6 | AI service foundation | FastAPI and LangGraph execution |
| 7 | Knowledge and RAG | Grounded business knowledge retrieval |
| 8 | Agent tools and integrations | Controlled external actions |
| 9 | Conversation and human support | Complete support workflow |
| 10 | Frontend application | Operational SaaS interface |
| 11 | Integration and quality | Full-system verification |
| 12 | Infrastructure and deployment | AWS and GCP environments |
| 13 | Pilot readiness | Secure MVP release and customer validation |

The phases are sequential at the architectural dependency level. Independent frontend tasks may proceed in parallel once their API contracts and design requirements have been approved.

A phase must not be marked complete while critical dependencies remain unresolved.

---

# PHASE 0 — DEVELOPMENT FOUNDATION

**Objective:** Establish a consistent, maintainable and testable development environment.

### Task 0.01 — Repository structure review

- Inspect the existing GitHub repository.
- Review the current PRD.
- Review architecture documentation.
- Identify existing files and directories.
- Identify missing documentation.
- Identify existing conventions.
- Produce the proposed monorepo structure.
- Avoid duplicating existing files.
- Obtain approval for structural changes.

### Task 0.02 — Repository conventions

Define:

- Naming conventions.
- Python formatting.
- Python linting.
- JavaScript formatting.
- Import conventions.
- Environment-variable naming.
- Documentation conventions.
- Branch and commit conventions.
- Test naming conventions.
- Application module organisation.

### Task 0.03 — Backend environment specification

Document the required:

- Python version.
- Django version.
- DRF version.
- FastAPI version.
- PostgreSQL version.
- Redis version.
- Celery version.
- Testing dependencies.
- Environment variables.
- Local development services.

Exact dependency versions must be verified against compatibility requirements before approval.

### Task 0.04 — Test infrastructure specification

Define:

- pytest configuration.
- Django test configuration.
- FastAPI test configuration.
- Test database strategy.
- Fixtures.
- Factories.
- Mocking conventions.
- Coverage measurement.
- Test naming and organisation.

Configuration files must be proposed in Markdown for approval.

### Task 0.05 — Local development architecture

Document:

- Docker Compose services.
- Database service.
- Redis service.
- Django service.
- FastAPI service.
- Celery worker.
- Frontend service.
- Environment configuration.
- Service networking.
- Health checks.

### Task 0.06 — Architecture documentation review

Verify that the following are available and consistent:

- Application architecture.
- Agent execution sequence.
- Deployment architecture.
- Database ERD.
- RBAC design.
- Security and privacy strategy.
- API boundaries.

### Phase 0 acceptance criteria

- Repository structure is documented.
- Technology versions are agreed.
- Development conventions are documented.
- Test strategy is defined.
- Local environment design is approved.
- Architecture dependencies are understood.

---

# PHASE 1 — DJANGO PROJECT FOUNDATION

**Objective:** Establish the core Django application and database foundation before implementing business functionality.

Each task must follow the mandatory TDD process.

### Task 1.01 — Django project bootstrap

**Scope:**

- Define project package structure.
- Define settings organisation.
- Define URL configuration.
- Define WSGI and ASGI entry points.
- Define environment configuration.
- Define application registration.
- Define database configuration.
- Define logging configuration.
- Define health-check strategy.

**TDD:**

- Identify configuration and application-startup tests.
- Write tests first.
- Run initial tests.
- Present all configuration and backend implementation files in Markdown.
- Obtain approval.
- Manually incorporate approved code.
- Run tests again.

### Task 1.02 — Shared backend utilities

**Scope:**

- Shared exception strategy.
- Standard API error structure.
- Common validation utilities.
- Shared constants.
- Common response conventions.
- Reusable pagination conventions.
- Common timestamp handling.

Do not create abstractions without a real use case.

### Task 1.03 — Database foundation

**Scope:**

- PostgreSQL connection.
- Database settings.
- Connection handling.
- Transaction conventions.
- Database health checks.
- Test database configuration.
- Migration conventions.

### Task 1.04 — Custom user model

**This task must be completed before implementing dependent identity and tenant models.**

**Scope:**

- Determine user identity strategy.
- Define primary key.
- Define login identifier.
- Define email uniqueness.
- Define normalisation rules.
- Define password handling.
- Define active and inactive status.
- Define staff and superuser behaviour.
- Define creation and update timestamps.
- Define manager behaviour.
- Define validation.
- Define indexes and constraints.
- Define compatibility with Django authentication.
- Define admin integration.

**Required tests:**

- User creation.
- Required-field validation.
- Unique identifier.
- Email handling.
- Password hashing.
- Invalid password behaviour.
- Active and inactive status.
- Superuser creation.
- Manager behaviour.
- Database constraints.

**Implementation boundary:**

The agent writes all user-model tests in the IDE first. It then presents the complete model, manager, configuration and any required supporting files in Markdown.

The project owner approves and manually incorporates the backend implementation.

### Task 1.05 — Shared base model conventions

Define and implement, subject to approval:

- Primary-key convention.
- Created timestamp.
- Updated timestamp.
- Soft deletion policy where required.
- Audit-compatible metadata.
- Shared model behaviour.

Do not force every model to inherit unnecessary fields or behaviours.

### Task 1.06 — Application module structure

Define the Django applications and their responsibilities.

Proposed domain boundaries:

- `accounts`
- `organisations`
- `permissions`
- `agents`
- `knowledge`
- `conversations`
- `support`
- `integrations`
- `audit`
- `analytics`
- `core`

The final app names and boundaries must be reviewed before creation.

### Task 1.07 — Backend error handling

Define:

- Domain exceptions.
- Validation errors.
- Authentication errors.
- Permission errors.
- Not-found errors.
- Conflict errors.
- Internal errors.
- Safe error responses.
- Logging behaviour.

### Task 1.08 — Logging and observability foundation

Define:

- Structured logging.
- Correlation identifiers.
- Request identifiers.
- Error logging.
- Sensitive-data redaction.
- Log levels.
- Health checks.

### Phase 1 acceptance criteria

- Django application structure is approved.
- Custom user model is implemented by the project owner.
- Database configuration is verified.
- Shared conventions are consistent.
- Initial backend tests pass.
- No business modules are built on an unstable foundation.

---

# PHASE 2 — IDENTITY AND AUTHENTICATION

**Objective:** Provide secure authentication and account lifecycle management.

### Task 2.01 — Authentication architecture

Define:

- Authentication mechanism.
- Token or session strategy.
- Token expiry.
- Refresh behaviour.
- Revocation.
- Logout behaviour.
- Device/session considerations.
- Secure storage expectations.

### Task 2.02 — Registration

Tests must cover:

- Valid registration.
- Invalid registration.
- Duplicate identifiers.
- Required fields.
- Password validation.
- Account status.
- Validation responses.

### Task 2.03 — Login

Tests must cover:

- Valid credentials.
- Invalid credentials.
- Inactive accounts.
- Invalid account state.
- Token or session creation.
- Rate-limiting requirements.

### Task 2.04 — Logout and token revocation

Test:

- Valid logout.
- Invalid token.
- Repeated logout.
- Revoked token behaviour.
- Expired credentials.

### Task 2.05 — Password management

Implement approved workflows for:

- Password change.
- Password reset request.
- Secure reset token.
- Token expiry.
- Token reuse prevention.
- Password validation.

### Task 2.06 — Email verification

Define and implement:

- Verification token.
- Expiry.
- Resend behaviour.
- Verified status.
- Duplicate requests.
- Invalid token handling.

### Task 2.07 — Account lifecycle

Implement:

- Account activation.
- Account deactivation.
- Account suspension where required.
- Profile updates.
- Account status validation.

### Task 2.08 — Authentication APIs

Implement approved endpoints and contracts for:

- Registration.
- Login.
- Logout.
- Refresh.
- Password change.
- Password reset.
- Email verification.
- Profile retrieval.
- Profile update.

### Task 2.09 — Google sign-in (moved from Phase 1 by project-owner decision)

Runs after normal login (Task 2.03) and the authentication architecture decision (Task 2.01), because Google sign-in must plug into the approved session or token strategy.

Define:

- Sign-in approach: Google ID-token verification on the backend (preferred) or django-allauth socialaccount. Decision needed before design.
- Social account link model: provider, provider subject (Google `sub`), user foreign key, unique on provider and subject. Lives in the `accounts` app (see `PHASE-01.md`, app map).
- Account linking rules: no automatic linking to an existing password account by email unless the owner approves the takeover risk.
- Token verification: issuer, audience (client ID), expiry, and `email_verified`.
- Client ID stored in configuration; any client secret stored in the secrets manager, never in code.
- Relationship to the token strategy (Task 2.01). Depends on that decision.
- Frontend sign-in flow (Task 10.03 consumes it).

Required tests:

- Valid Google ID token creates or signs in the linked user.
- Wrong audience, wrong issuer, expired token, and unverified email are rejected.
- A forged or altered token is rejected.
- Existing password account is not linked by email without approval.
- Unauthenticated and inactive-user cases.
- Sign-in events are audited without storing tokens.

### Phase 2 acceptance criteria

- Authentication tests pass.
- Passwords are securely handled.
- Tokens or sessions follow approved lifecycle rules.
- Invalid and expired credentials are rejected.
- Authentication is ready for tenant-aware enforcement.

---

# PHASE 3 — MULTI-TENANCY AND RBAC

**Objective:** Establish strict organisation isolation and role-based access control.

This is a critical architectural phase.

### Task 3.01 — Organisation model

Define:

- Organisation identity.
- Organisation name.
- Slug or unique identifier.
- Status.
- Subscription or plan relationship if required.
- Creation and update timestamps.
- Ownership relationship.
- Constraints and indexes.

### Task 3.02 — Organisation membership

Define:

- User relationship.
- Organisation relationship.
- Membership status.
- Invitation status.
- Join date.
- Membership role relationship.
- Unique membership constraints.

### Task 3.03 — Organisation invitations

Define:

- Invitation token.
- Invited email.
- Inviter.
- Target organisation.
- Expiry.
- Acceptance.
- Revocation.
- Duplicate invitations.

### Task 3.04 — Permission catalogue

Establish a centrally controlled permission catalogue.

Define:

- Permission identifier.
- Description.
- Application module.
- Action.
- Resource.
- Platform or tenant scope.

Permissions must not be arbitrary strings scattered throughout the application.

### Task 3.05 — Roles

Define:

- System roles.
- Tenant-defined roles.
- Role descriptions.
- Role status.
- Role-permission relationships.
- Role assignment restrictions.

### Task 3.06 — Role assignments

Define:

- User.
- Organisation.
- Role.
- Assignment status.
- Assignment history.
- Assignment constraints.

### Task 3.07 — Permission scopes

Implement the agreed scope model:

- Own resources.
- Assigned resources.
- Team resources.
- Organisation-wide resources.

Every scope must be enforced server-side.

### Task 3.08 — Platform administration

Define platform-level administrative capabilities separately from tenant-level permissions.

Do not automatically grant platform administrators ordinary tenant access.

### Task 3.09 — Tenant-aware querysets and managers

Implement reusable tenant filtering.

Every tenant-owned query must enforce the correct organisation boundary.

### Task 3.10 — Tenant resolution

Define how the current organisation is resolved for each authenticated request.

Never trust an arbitrary tenant identifier supplied by the frontend without server-side membership and permission validation.

### Task 3.11 — Permission enforcement

Implement:

- API-level permission checks.
- Object-level permission checks.
- Service-level permission checks.
- Ownership validation.
- Scope enforcement.
- Administrative exceptions where explicitly approved.

### Task 3.12 — Owner protection

Implement protection for organisation ownership.

Consider:

- Last active owner.
- Owner transfer.
- Owner removal.
- Owner suspension.
- Organisation closure.

Do not allow an organisation to become ownerless through ordinary administrative actions.

### Task 3.13 — Tenant isolation tests

Test:

- Cross-tenant list access.
- Cross-tenant object retrieval.
- Cross-tenant modification.
- Cross-tenant deletion.
- Forged tenant identifiers.
- Missing membership.
- Suspended membership.
- Revoked membership.
- Insufficient role permissions.
- Scope violations.
- Last-owner protection.

### Task 3.14 — Tenant-aware authentication APIs

Implement organisation selection and membership-aware API behaviour.

### Phase 3 acceptance criteria

- Tenant isolation tests pass.
- RBAC tests pass.
- Resource ownership is enforced.
- Scope rules are enforced.
- Cross-tenant access is rejected.
- Organisation ownership protections work.
- No critical permission bypass remains.

---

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

---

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

---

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

# PHASE 7 — KNOWLEDGE AND RAG

**Objective:** Enable agents to retrieve trusted organisation-specific information.

### Task 7.01 — Source ingestion design

Define ingestion for:

- Website pages.
- Uploaded documents.
- Manually entered content.

### Task 7.02 — Website ingestion security

Implement safeguards for:

- SSRF.
- Private and internal IP addresses.
- Redirect validation.
- Domain allowlisting.
- URL validation.
- File-size limits.
- Crawl depth.
- Request limits.
- Timeouts.
- Malicious content.
- Untrusted instructions embedded in source content.

### Task 7.03 — Document extraction

Support approved document types and define:

- File validation.
- Extraction.
- Error handling.
- Text normalisation.
- Metadata extraction.

### Task 7.04 — Content chunking

Define:

- Chunk size.
- Overlap.
- Metadata.
- Source references.
- Versioning.
- Deduplication.

### Task 7.05 — Embeddings

Define:

- Embedding provider.
- Embedding dimensions.
- Model version.
- Storage.
- Reprocessing.
- Failure handling.

### Task 7.06 — Vector retrieval

Implement:

- Tenant-scoped retrieval.
- Knowledge-base filters.
- Similarity search.
- Metadata filters.
- Retrieval limits.
- Source attribution.

### Task 7.07 — Retrieval quality

Test:

- Relevant queries.
- Irrelevant queries.
- Empty knowledge bases.
- Cross-tenant retrieval.
- Outdated sources.
- Duplicate content.
- Missing source references.

### Task 7.08 — Grounded response generation

Require the agent to:

- Use retrieved evidence.
- Avoid inventing business policies.
- Communicate uncertainty.
- Escalate unsupported questions.
- Preserve source traceability where appropriate.

### Task 7.09 — Manual refresh workflow

Implement the MVP manual refresh process.

Scheduled crawling is outside the initial MVP unless separately approved.

### Phase 7 acceptance criteria

- Approved source types can be ingested.
- Retrieval is tenant-isolated.
- Sources are traceable.
- Retrieval tests pass.
- Unsupported questions are handled safely.

---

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

---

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

---

# PHASE 10 — FRONTEND APPLICATION

**Objective:** Build the operational SaaS interface.

Frontend work may be performed directly in the IDE.

### Task 10.01 — Frontend project foundation

- Configure Vite.
- Configure React.
- Configure MUI.
- Configure routing.
- Configure theme.
- Configure API client.
- Configure error handling.
- Configure frontend testing.

Use JavaScript and JSX only.

### Task 10.02 — Brand design system

- Extract approved logo colours.
- Configure typography.
- Configure spacing.
- Configure responsive breakpoints.
- Configure buttons.
- Configure form controls.
- Configure cards.
- Configure tables.
- Configure navigation.
- Configure status indicators.

### Task 10.03 — Authentication screens

- Registration.
- Login.
- Password reset.
- Email verification.
- Logout.
- Profile.

### Task 10.04 — Organisation onboarding

- Create organisation.
- Organisation details.
- Invite team members.
- Select or create roles.
- Onboarding progress.

### Task 10.05 — Dashboard

- Overview.
- Agent status.
- Conversation metrics.
- Escalation metrics.
- Recent activity.
- Operational summaries.

### Task 10.06 — Agent management

- Agent list.
- Create agent.
- Guided configuration.
- Advanced configuration.
- Agent status.
- Publishing.
- Version history.

### Task 10.07 — Knowledge management

- Knowledge-base list.
- Upload documents.
- Add website sources.
- Manage source status.
- Refresh source.
- View processing results.

### Task 10.08 — Conversations

- Conversation inbox.
- Conversation details.
- Message history.
- Filters.
- Assignment.
- Status updates.
- Human handover.

### Task 10.09 — Integrations

- Integration catalogue.
- Connection workflow.
- Connection status.
- Disconnect workflow.

### Task 10.10 — Team and permissions

- Members.
- Invitations.
- Roles.
- Permissions.
- Membership status.

### Task 10.11 — Analytics

- Conversation volume.
- Response activity.
- Escalation volume.
- Agent activity.
- Basic operational reporting.

### Task 10.12 — Customer chat widget

- Chat launcher.
- Chat interface.
- Message input.
- Loading state.
- Error state.
- Conversation continuity.
- Responsive behaviour.

### Phase 10 acceptance criteria

- Main screens are functional.
- API integration uses approved contracts.
- Responsive behaviour is verified.
- RBAC-aware UI behaviour works.
- Accessibility and usability checks are completed.
- Frontend tests and build pass.

---

# PHASE 11 — INTEGRATION AND QUALITY

**Objective:** Verify the full platform as one integrated system.

### Task 11.01 — Django and FastAPI integration

Verify:

- Internal authentication.
- Execution context.
- Error handling.
- Timeouts.
- Correlation identifiers.
- Response validation.

### Task 11.02 — Database integration

Verify:

- Database integrity.
- Migration consistency.
- Transaction behaviour.
- Indexes.
- Query performance.
- Tenant isolation.

### Task 11.03 — Redis and Celery integration

Verify:

- Task dispatch.
- Worker execution.
- Retry policy.
- Failed task handling.
- Duplicate task protection.
- Task monitoring.

### Task 11.04 — End-to-end customer enquiry

Verify:

1. Customer opens the widget.
2. Customer sends an enquiry.
3. Backend resolves the organisation.
4. Agent configuration is loaded.
5. Knowledge is retrieved.
6. Approved tools are considered.
7. Response is generated.
8. Response is stored.
9. Customer receives the response.
10. Escalation occurs when required.

### Task 11.05 — Security verification

Test:

- Authentication bypass.
- Cross-tenant access.
- RBAC bypass.
- Object ownership.
- Input validation.
- SSRF protections.
- Prompt injection resistance.
- Secrets exposure.
- Rate limits.
- Audit integrity.

### Task 11.06 — Performance verification

Measure:

- API response times.
- Database query performance.
- Retrieval latency.
- AI execution latency.
- Background task performance.
- Concurrent conversation handling.

Targets must be agreed and measured rather than assumed.

### Task 11.07 — Failure recovery

Test:

- Database unavailable.
- Redis unavailable.
- LLM provider unavailable.
- Integration unavailable.
- Worker failure.
- Invalid agent configuration.
- Knowledge retrieval failure.

### Task 11.08 — User acceptance testing

Validate the primary e-commerce support workflows with representative users.

### Phase 11 acceptance criteria

- Critical integration tests pass.
- Security checks pass.
- Main customer workflows work.
- Failure handling is verified.
- Performance is measured.
- Outstanding risks are documented.

---

# PHASE 12 — INFRASTRUCTURE AND DEPLOYMENT

**Objective:** Build independently deployable AWS and GCP environments using Terraform.

## 12.1 Required environments

AWS:

- Development.
- Testing.
- Production.

GCP:

- Development.
- Testing.
- Production.

Each environment must have separate:

- Credentials.
- Secrets.
- Database.
- Redis.
- Storage.
- Network.
- Application configuration.
- Terraform state.

Prefer separate AWS accounts and GCP projects for stronger isolation.

## 12.2 Initial service mapping

| Capability | AWS | GCP |
|---|---|---|
| Frontend | S3 + CloudFront | Cloud Storage + Cloud CDN |
| Django | ECS Fargate | Cloud Run |
| FastAPI | ECS Fargate | Cloud Run |
| Workers | ECS Fargate | Cloud Run jobs/services |
| PostgreSQL | RDS PostgreSQL | Cloud SQL |
| Redis | ElastiCache | Memorystore |
| Object storage | S3 | Cloud Storage |
| Container registry | ECR | Artifact Registry |
| Secrets | Secrets Manager | Secret Manager |
| Monitoring | CloudWatch | Cloud Monitoring |
| Networking | VPC | VPC |

Final service selection must consider cost, availability, security, operational complexity and deployment requirements.

## 12.3 Terraform repository structure

```text
infrastructure/
└── terraform/
    ├── modules/
    │   ├── networking/
    │   ├── database/
    │   ├── redis/
    │   ├── containers/
    │   ├── frontend/
    │   ├── storage/
    │   ├── secrets/
    │   ├── monitoring/
    │   └── security/
    ├── aws/
    │   ├── dev/
    │   ├── test/
    │   └── prod/
    ├── gcp/
    │   ├── dev/
    │   ├── test/
    │   └── prod/
    ├── policies/
    ├── scripts/
    └── README.md
```

## 12.4 Infrastructure tasks

### Task 12.01 — Cloud foundations

- Confirm AWS accounts.
- Confirm GCP projects.
- Define naming conventions.
- Define regions.
- Define tagging and labels.
- Define budget controls.
- Define access boundaries.

### Task 12.02 — Terraform foundation

- Terraform version.
- Provider versions.
- Module conventions.
- Formatting.
- Validation.
- State management.
- State locking where supported.

### Task 12.03 — Remote state

- Separate state per environment.
- Secure state storage.
- Access restrictions.
- State backup.
- State recovery.

### Task 12.04 — Networking modules

- VPC.
- Subnets.
- Routing.
- Security groups or firewall rules.
- Private database connectivity.
- Service ingress.

### Task 12.05 — Database modules

- Managed PostgreSQL.
- Backups.
- Encryption.
- Network restrictions.
- Monitoring.
- Recovery.

### Task 12.06 — Redis modules

- Managed Redis.
- Private connectivity.
- Authentication.
- Encryption.
- Availability.

### Task 12.07 — Container infrastructure

- Registry.
- Runtime.
- Service configuration.
- Health checks.
- Scaling.
- Logging.

### Task 12.08 — Object storage

- Bucket configuration.
- Encryption.
- Access policies.
- Retention.
- Upload constraints.

### Task 12.09 — Secrets management

- Secret creation.
- Access policies.
- Rotation strategy.
- Workload identity.
- Credential isolation.

### Task 12.10 — AWS development environment

Build and validate the AWS development environment.

### Task 12.11 — GCP development environment

Build and validate the GCP development environment.

### Task 12.12 — Development application deployment

Deploy:

- Frontend.
- Django.
- FastAPI.
- Workers.
- Database connectivity.
- Redis connectivity.

### Task 12.13 — Testing environments

Build independent AWS and GCP testing environments.

### Task 12.14 — Production environments

Build production infrastructure with:

- High availability where appropriate.
- Backup and recovery.
- Monitoring.
- Alerting.
- Restricted access.
- Security controls.
- Documented recovery procedures.

### Task 12.15 — CI/CD

Define:

- Build pipeline.
- Test pipeline.
- Image creation.
- Image scanning.
- Deployment approvals.
- Environment promotion.
- Rollback.

Use OIDC or workload identity federation where supported instead of long-lived cloud keys.

### Task 12.16 — Deployment verification

Verify:

- Health checks.
- Database migrations.
- Service connectivity.
- Logs.
- Metrics.
- Alerts.
- Rollback procedures.

### Phase 12 acceptance criteria

- AWS development and testing environments work.
- GCP development and testing environments work.
- Production infrastructure is reviewed and validated.
- Secrets are protected.
- Terraform state is secure.
- Deployment and rollback processes are documented.

**Multi-cloud rule:** Do not introduce active-active database synchronisation as an assumed MVP requirement. AWS and GCP should initially be independently deployable installations with separate databases. Any cross-cloud replication or disaster-recovery design requires a separate architecture decision.

---

# PHASE 13 — PILOT READINESS

**Objective:** Prepare the MVP for controlled customer testing.

### Task 13.01 — Product acceptance

Verify all MVP requirements against the PRD.

### Task 13.02 — Security sign-off

Review:

- Authentication.
- Tenant isolation.
- RBAC.
- Secrets.
- Data retention.
- Logging.
- Integrations.
- Website ingestion.
- AI execution controls.

### Task 13.03 — Operational readiness

Prepare:

- Monitoring.
- Alerts.
- Error tracking.
- Backup verification.
- Incident procedures.
- Support procedures.

### Task 13.04 — Customer onboarding

Prepare:

- Organisation setup.
- Agent setup.
- Knowledge ingestion.
- Integration setup.
- Team invitations.
- User guidance.

### Task 13.05 — Pilot acceptance

Validate:

- Customer enquiry handling.
- Knowledge accuracy.
- Escalation behaviour.
- Staff handover.
- Operational usability.
- Performance.
- Customer feedback.

### Task 13.06 — Release decision

The project owner reviews:

- Outstanding defects.
- Security risks.
- Performance results.
- Operational readiness.
- Customer feedback.
- MVP acceptance criteria.

Production release requires explicit approval.

---

# PART C — TASK EXECUTION AND GOVERNANCE

## 13. Standard Task Record

Every Jira task and development activity must follow this structure:

```text
PHASE:
TASK:
TITLE:
JIRA ISSUE:

OBJECTIVE:
BUSINESS REQUIREMENT:
TECHNICAL REQUIREMENT:

PREREQUISITES:
DEPENDENCIES:
FILES AFFECTED:

TEST PLAN:
TEST FILES:
INITIAL TEST RESULTS:

BACKEND IMPLEMENTATION PROPOSAL:
APPROVAL STATUS:

MANUAL INCORPORATION:
FINAL TEST RESULTS:

SECURITY REVIEW:
DOCUMENTATION:
ACCEPTANCE CRITERIA:
DEFINITION OF DONE:
```

## 14. Task Statuses

Use the following development states:

1. Planned.
2. Ready for analysis.
3. Test planning.
4. Tests being written.
5. Initial tests executed.
6. Implementation proposal in progress.
7. Awaiting project-owner approval.
8. Changes requested.
9. Approved for manual incorporation.
10. Awaiting manual incorporation.
11. Ready for verification.
12. Verification in progress.
13. Refactoring or correction required.
14. Verification passed.
15. Completed.

Jira statuses must be mapped to the actual workflow configured in the project. Do not invent unavailable Jira statuses.

## 15. Definition of Done

A task is complete only when:

- The requirements are understood.
- Dependencies are satisfied.
- The test plan is documented.
- Tests have been written first.
- Initial test results are recorded.
- Backend implementation has been proposed in Markdown.
- Required approval has been obtained.
- The project owner has incorporated the backend implementation.
- Final tests have passed.
- Security requirements have been checked.
- Documentation has been updated.
- Acceptance criteria are satisfied.
- Jira reflects the actual status.

For frontend tasks, direct implementation is permitted, but tests, build validation and acceptance criteria still apply.

## 16. Test Quality Standards

Tests must be meaningful and maintainable.

They must:

- Test behaviour rather than private implementation details.
- Be deterministic where possible.
- Avoid dependence on production services.
- Use controlled fixtures and mocks.
- Cover both valid and invalid behaviour.
- Cover permissions.
- Cover tenant boundaries.
- Cover failure cases.
- Avoid unnecessary duplication.
- Be readable and independently understandable.

Do not pursue a coverage percentage at the expense of meaningful tests.

Coverage targets must be agreed for each layer and critical security paths must receive explicit coverage.

## 17. Change Management

When requirements or architecture need to change:

1. Identify the existing decision.
2. Explain why it needs to change.
3. Identify affected modules.
4. Identify affected tests.
5. Identify database implications.
6. Identify security implications.
7. Present the proposed change.
8. Obtain project-owner approval.
9. Update architecture documentation.
10. Update the roadmap and Jira where necessary.

## 18. Final Instructions to All AI Coding Agents

The following instructions are mandatory:

1. Read this document before development.
2. Read the relevant PRD and architecture documents.
3. Inspect the actual repository before making assumptions.
4. Work on one selected task at a time.
5. Apply TDD to backend development.
6. Write backend tests directly in the IDE before implementation.
7. Run and report the initial test results.
8. Write all backend application implementation in the conversation as complete Markdown file proposals.
9. Never directly implement backend application code in the IDE.
10. Wait for project-owner approval.
11. Allow the project owner to manually incorporate approved backend code.
12. Run tests again after incorporation.
13. Propose backend corrections in Markdown.
14. Implement frontend changes directly in the IDE when permitted.
15. Respect approved API contracts and architecture.
16. Never bypass authentication, tenant isolation or RBAC.
17. Never silently change approved requirements.
18. Report actual test results.
19. Keep Jira and documentation accurate.
20. Never mark work complete without meeting its acceptance criteria.

---

# FINAL GOVERNING PRINCIPLE

**The project owner controls backend implementation.**

AI agents are responsible for understanding requirements, designing the solution, writing the tests first, presenting complete backend implementation proposals and verifying the approved code.

The project owner reviews and manually incorporates all approved backend application code.

**Frontend implementation is delegated to the AI agent**, which may directly create, modify, refactor and test frontend files within the approved architecture and product requirements.

All development follows TDD, task-by-task approval, explicit acceptance criteria and documented completion.

This specification governs every phase of SharpPace AI development.