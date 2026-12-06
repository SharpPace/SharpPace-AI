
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

**Approved record:** see `phase-01-spec.md` (Task 1.01). Status: Verification passed (`docs/engineering/task-status.md`).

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

**Approved record:** `docs/engineering/proposals/task-1.05-proposal.md` (approved by project owner; implementation incorporated in `core/models.py`).

- `BaseModel` (abstract): `created_at` (auto_now_add), `updated_at` (auto_now). Integer primary key kept (Django default).
- `SoftDeleteModel` (abstract, opt-in): nullable `deleted_at`, `soft_delete()`, `restore()`, `objects` (hides soft-deleted rows, default manager), `all_objects` (includes them). Plain `.delete()` is a soft delete; `delete(hard=True)` is the real delete.
- `objects` is declared before `all_objects` so it remains the default manager for child models, including those that declare their own `Meta`.
- Not included: audit fields on the base (audit belongs to the `audit` app, Task 1.06).
- Open: R1 (`deleted` boolean vs `deleted_at`) and R2 (nullable timestamps) from the proposal were raised as recommendations; the implementation follows the proposal, not those recommendations.
- Tests: `core/tests/test_base_model.py`, 28 passed. Ruff check and format pass on both files.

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

**Approved record:** `docs/engineering/proposals/archive/task-1.06-proposal.md` (approved by project owner; owner decisions O1 to O4 taken as recommended).

Approved map. No app folder is created in Task 1.06; each app is created in the phase that first needs it.

| App | Responsibility | Created in |
|---|---|---|
| `core` | Shared abstract bases, helpers, health checks, exceptions, pagination. No domain models. | Exists (1.01–1.05) |
| `user` | Custom user identity (login by email, password, flags, public UUID). Kept as `user`, not renamed to `accounts` (O1). | Exists (1.04) |
| `organisations` | Tenants and memberships; the tenant key for all business data. | Phase 3 |
| `permissions` | Roles and permission classes (one per rule). Created in Phase 3 (O3). | Phase 3 |
| `accounts` | Sign-in provider links (Google `SocialAccount`) and sessions. Not the user model (O1). | Phase 1.09 / Phase 2 |
| `agents` | Agent definitions, configuration and status per organisation. | Phase 4 |
| `knowledge` | Knowledge sources and document metadata. | Phase 7 |
| `conversations` | Customer conversations and messages (message content is untrusted data). | Phase 9 |
| `support` | Human escalation queue and handoff state. | Phase 9 |
| `integrations` | Connectors to external platforms; read-only tools first. | Phase 8 |
| `audit` | Append-only audit records; no secrets or unnecessary message content. | First audit writer (Phase 2) |
| `analytics` | Aggregated reporting over other apps' data. | Phase 11 |

Dependency rule: apps depend on `core` and `user` only. Domain apps do not import each other's models; they call the owning app's service. `audit` and `analytics` are not imported by domain models.

Tests: `core/tests/test_app_structure.py`.

### Task 1.07 — Backend error handling

**Approved record:** `docs/engineering/proposals/archive/task-1.07-proposal.md` (approved by project owner; implemented in `core/exceptions.py`).

- Services raise `DomainError` and subclasses (`DomainNotFoundError` 404, `DomainConflictError` 409, `DomainPermissionError` 403, `DomainValidationError` 400). They do not depend on DRF.
- The shared handler returns `{"detail", "code"}` for domain errors. DRF authentication and serializer validation keep their own shapes. Unknown exceptions return the generic 500.
- Tenant rule: a foreign-tenant object is reported as not found (404), never forbidden (403).
- Open for later: response envelope (R1) and unauthenticated status with session auth (R2), both raised in the proposal.
- Tests: `core/tests/test_domain_exceptions.py`, 29 passed. Full suite 178 passed, 1 skipped, coverage 100%.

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

**Approved record:** `docs/engineering/proposals/archive/task-1.08-proposal.md` (approved by project owner; O1 `request_id` as the field name, O2 JSON logs by default, O3 `LOG_FORMAT` added to `.env.example`, O4 OpenTelemetry deferred to Phase 12).

- `core/observability.py`: `RequestIdMiddleware` (safe incoming `X-Request-ID` or UUID, echoed in responses), `RequestContextFilter`, `JsonFormatter`, redaction by key and by text, one access-log line per request (no query string, no headers).
- `LOG_FORMAT` selects `json` (default) or `text`. Standard library only.
- Health: `/health/` is liveness (no database); `/health/db/` is readiness. Code unchanged.
- Tests: `core/tests/test_observability.py`, 42 passed. Full suite 220 passed, 1 skipped, coverage 100%.

Define:

- Structured logging.
- Correlation identifiers.
- Request identifiers.
- Error logging.
- Sensitive-data redaction.
- Log levels.
- Health checks.

### Task 1.09 — Google sign-in (added by project owner)

Define:

- Sign-in approach: Google ID-token verification on the backend (preferred) or django-allauth socialaccount. Decision needed before design.
- Social account link model: provider, provider subject (Google `sub`), user foreign key, unique on provider and subject.
- Account linking rules: no automatic linking to an existing password account by email unless the owner approves the takeover risk.
- Token verification: issuer, audience (client ID), expiry, and `email_verified`.
- Client ID and secret stored in the secrets manager, never in code.
- Relationship to the token strategy (Task 2.01). Depends on that decision.
- Frontend sign-in flow (Task 10.03 consumes it).

Required tests:

- Valid Google ID token creates or signs in the linked user.
- Wrong audience, wrong issuer, expired token, and unverified email are rejected.
- A forged or altered token is rejected.
- Existing password account is not linked by email without approval.
- Unauthenticated and inactive-user cases.
- Sign-in events are audited without storing tokens.

### Phase 1 acceptance criteria

- Django application structure is approved.
- Custom user model is implemented by the project owner.
- Database configuration is verified.
- Shared conventions are consistent.
- Initial backend tests pass.
- No business modules are built on an unstable foundation.

