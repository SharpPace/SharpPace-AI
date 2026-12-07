# Task Status Record

**Source:** `docs/engineering/Master-Development-Roadmap.md` (Part B task list, Part C section 14 states).
**Rule:** Update this file in the same change that moves a task. Do not duplicate status in the roadmap or phase files.
**Jira:** No Jira issue IDs have been provided yet. The Jira column stays `—` until they are.

## Status values

Planned · Ready for analysis · Test planning · Tests being written · Initial tests executed · Implementation proposal in progress · Awaiting project-owner approval · Changes requested · Approved for manual incorporation · Awaiting manual incorporation · Ready for verification · Verification in progress · Refactoring or correction required · Verification passed · Completed

## Phase summary

| Phase | Name | Status |
|---|---|---|
| 0 | Development foundation | Completed |
| 1 | Django project foundation | Completed (closed 2026-12-06) |
| 2 | Identity and authentication | In progress (2.02 to 2.09 completed; 2.01 to be confirmed) |
| 3 | Multi-tenancy and RBAC | Planned |
| 4 | Core business domain | Planned |
| 5 | Core REST API | Planned |
| 6 | AI service foundation | Planned |
| 7 | Knowledge and RAG | Planned |
| 8 | Agent tools and integrations | Planned |
| 9 | Conversation and human support | Planned |
| 10 | Frontend application | Planned |
| 11 | Integration and quality | Planned |
| 12 | Infrastructure and deployment | Planned |
| 13 | Pilot readiness | Planned |

## Task status


### Phase 0 — Development foundation

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 0.01 | Repository structure review | Completed | — | Structure approved by owner; see phase-00-spec.md (Part A) |
| 0.02 | Repository conventions | Completed | — | Approved by owner; see phase-00-spec.md (Part B) |
| 0.03 | Backend environment specification | Completed | — | Approved by owner; PyPI pins confirmed; PostgreSQL and Redis server patches carried to 0.05 (phase-00-spec.md Part C) |
| 0.04 | Test infrastructure specification | Completed | — | Approved by owner; see phase-00-spec.md (Part D) |
| 0.05 | Local development architecture | Completed | — | Approved by owner; see phase-00-spec.md (Part E) |
| 0.06 | Architecture documentation review | Completed | — | Approved by owner; see phase-00-spec.md (Part F). Corrections tracked as follow-ups |

### Phase 1 — Django project foundation

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 1.01 | Django project bootstrap | Completed | — | Proposal approved and incorporated; proposal file removed after completion; approved record in phases/phase-01-django-project-foundation/phase-01-spec.md. pytest backend/app core/tests/test_project_bootstrap.py: 29 collected, 29 passed. Compose: /health/ returns 200 {"status": "ok"} with Postgres on host port 5433 (5432 is held by the local PostgreSQL install and by a Docker WSL port forwarder). Jira ID not yet provided |
| 1.02 | Shared backend utilities | Completed | — | Tests in core/tests/test_shared_utilities.py, run in the full suite at closure (220 passed, 1 skipped, coverage 100%). Proposal removed from working tree; last version in commit d15b928 (owner decisions in phase-01-spec.md, Task 1.02; 500 message wording updated). Timestamp scope confirmed by owner |
| 1.03 | Database foundation | Completed | — | Proposal approved and incorporated; proposal file removed after completion; approved record in phases/phase-01-django-project-foundation/phase-01-spec.md. Host helper scripts/run-backend-tests.ps1. pytest (full core suite): 76 collected, 76 passed, coverage 100%. /health/db/ readiness probe added. Jira ID not yet provided |
| 1.04 | Custom user model | Completed | — | Approved record in phases/phase-01-django-project-foundation/phase-01-spec.md (proposal removed after completion). Tests user/tests/test_user_model.py: 41 passed. Full suite: 117 passed, coverage 100%. Owner decisions recorded in phase-01-spec.md. Jira ID not yet provided |
| 1.05 | Shared base model conventions | Completed | — | Approved record in phase-01-spec.md (Task 1.05). Tests core/tests/test_base_model.py: 28 passed. Ruff check and format pass. Jira ID not yet provided |
| 1.06 | Application module structure | Completed | — | Map approved (phase-01-spec.md, Task 1.06; owner decisions O1–O4 as recommended). No app folders created. Tests core/tests/test_app_structure.py. Jira ID not yet provided |
| 1.07 | Backend error handling | Completed | — | Approved record in phase-01-spec.md (Task 1.07). core/exceptions.py: domain exceptions and mapping. Tests core/tests/test_domain_exceptions.py: 29 passed. Full suite: 178 passed, 1 skipped, coverage 100%. Ruff check and format pass. Jira ID not yet provided |
| 1.08 | Logging and observability foundation | Completed | — | Approved record in phase-01-spec.md (Task 1.08; O1 request_id, O2 JSON default, O3 LOG_FORMAT in .env.example, O4 OpenTelemetry deferred to Phase 12). core/observability.py. Tests core/tests/test_observability.py: 42 passed. Full suite: 220 passed, 1 skipped, coverage 100%. Ruff check and format pass. Jira ID not yet provided |

### Phase 2 — Identity and authentication

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 2.01 | Authentication architecture | Approved for manual incorporation | — | Approved record in phases/phase-02-identity-and-authentication/phase-02-spec.md. Django sessions; 14-day absolute lifetime; 30-minute idle timeout with sliding renewal; 403 for unauthenticated; R1 response shape kept. Owner applies the session settings to base.py |
| 2.02 | Registration | Completed | — | Decisions D1–D7 approved 2026-12-07 as recommended; recorded in phases/phase-02-identity-and-authentication/phase-02-spec.md. Owner-incorporated code (one fix: @staticmethod removed from validate_email). user/tests/test_registration.py: 33 passed. Full suite: 253 passed, 1 skipped, coverage 100%. Code is uncommitted on task/2.02-registration |
| 2.03 | Login | Completed | — | Decisions L1–L7 approved 2026-12-07 as recommended. Throttle correction: LoginRateThrottle keys by IP on every request, so a successful login cannot reset the budget (user/throttles.py). Full suite: 282 passed, 1 skipped, coverage 100%. Ruff check and format pass. Tests: user/tests/test_login.py (29), test_registration.py (33). Merged with 2.02 in one PR (same files) |
| 2.04 | Logout and token revocation | Completed | — | Decisions K1–K5 approved 2026-12-07 as recommended; recorded in phases/phase-02-identity-and-authentication/phase-02-spec.md. Code incorporated by the owner and in commit ca7f782. Full suite at completion (with 2.05, 2.06): 397 passed, 1 skipped, coverage 100% |
| 2.05 | Password management | Completed | — | Decisions O1–O5 and E1–E7 approved 2026-12-07 as recommended. Code incorporated by the owner and in commit ca7f782. Full suite at completion (with 2.04, 2.06): 397 passed, 1 skipped, coverage 100% |
| 2.06 | Email verification | Completed | — | Decisions V1–V8 approved 2026-12-07 as recommended; recorded in phases/phase-02-identity-and-authentication/phase-02-spec.md. Migration 0002_user_is_verified. Red tests (30) now green. Full suite at completion: 397 passed, 1 skipped, 0 failed, coverage 100%. Auth routes moved to api/v1 with user/urls.py (U1 to U4) |
| 2.07 | Account lifecycle | Completed | — | Decisions approved with three adjustments (atomic savepoint in `update_profile`, admin self-skip in `deactivate_accounts`, `if keys:` guard in `_end_sessions_of`). Code in commit 53d192c. Admin mount deferred by owner. Tests: user/tests/test_account_lifecycle.py |
| 2.08 | Authentication APIs | Completed | — | Proposal approved by the project owner with Q1 (no refresh endpoint; sliding renewal), Q2 (keep `{"detail", "code"}`, R1) and Q3 (profile PATCH shares the `password_change` throttle scope). Adds `GET /api/v1/auth/csrf/`, `GET` and `PATCH /api/v1/auth/me/`. Red tests: user/tests/test_profile_and_csrf.py (22; 21 fail on missing routes, 1 guard passes). Owner incorporated user/views.py, user/urls.py and user/serializers.py. Proposal removed on completion; record in phases/phase-02-identity-and-authentication/phase-02-spec.md |
| 2.09 | Google sign-in | Completed | — | Moved from Phase 1 (1.09) by project-owner decision. Approved with DEP-1 (`google-auth` and `requests`), STRUCT-1 and G1 to G12, plus three adjustments. Implemented on `task/2.09-google-sign-in` in commit 7559778; Merged to `main` (PR #11) and `dev` (PR #13). Proposal removed on completion; record in phase-02-spec.md. Migrations `accounts/0001_initial` and `audit/0001_initial` generated and reviewed. Full suite: 469 passed, 0 skipped, coverage 100%. Needs `GOOGLE_CLIENT_ID` in production |

### Phase 3 — Multi-tenancy and RBAC

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 3.01 | Organisation model | Planned | — |  |
| 3.02 | Organisation membership | Planned | — |  |
| 3.03 | Organisation invitations | Planned | — |  |
| 3.04 | Permission catalogue | Planned | — |  |
| 3.05 | Roles | Planned | — |  |
| 3.06 | Role assignments | Planned | — |  |
| 3.07 | Permission scopes | Planned | — |  |
| 3.08 | Platform administration | Planned | — |  |
| 3.09 | Tenant-aware querysets and managers | Planned | — |  |
| 3.10 | Tenant resolution | Planned | — |  |
| 3.11 | Permission enforcement | Planned | — |  |
| 3.12 | Owner protection | Planned | — |  |
| 3.13 | Tenant isolation tests | Planned | — |  |
| 3.14 | Tenant-aware authentication APIs | Planned | — |  |

### Phase 4 — Core business domain

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 4.01 | Agent model | Planned | — |  |
| 4.02 | Agent configuration | Planned | — |  |
| 4.03 | Agent publishing and lifecycle | Planned | — |  |
| 4.04 | Knowledge base | Planned | — |  |
| 4.05 | Knowledge sources | Planned | — |  |
| 4.06 | Document management | Planned | — |  |
| 4.07 | Knowledge processing records | Planned | — |  |
| 4.08 | Conversations | Planned | — |  |
| 4.09 | Messages | Planned | — |  |
| 4.10 | Customer records | Planned | — |  |
| 4.11 | Support tickets | Planned | — |  |
| 4.12 | Escalations | Planned | — |  |
| 4.13 | Integrations | Planned | — |  |
| 4.14 | Audit events | Planned | — |  |
| 4.15 | Model relationship verification | Planned | — |  |

### Phase 5 — Core REST API

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 5.01 | API conventions | Planned | — |  |
| 5.02 | Organisation APIs | Planned | — |  |
| 5.03 | Membership APIs | Planned | — |  |
| 5.04 | Role APIs | Planned | — |  |
| 5.05 | Agent APIs | Planned | — |  |
| 5.06 | Knowledge APIs | Planned | — |  |
| 5.07 | Conversation APIs | Planned | — |  |
| 5.08 | Support APIs | Planned | — |  |
| 5.09 | Escalation APIs | Planned | — |  |
| 5.10 | Integration APIs | Planned | — |  |
| 5.11 | Audit APIs | Planned | — |  |
| 5.12 | API security tests | Planned | — |  |

### Phase 6 — AI service foundation

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 6.01 | FastAPI project structure | Planned | — |  |
| 6.02 | Internal service authentication | Planned | — |  |
| 6.03 | Execution context | Planned | — |  |
| 6.04 | LLM provider abstraction | Planned | — |  |
| 6.05 | LangGraph foundation | Planned | — |  |
| 6.06 | Agent execution lifecycle | Planned | — |  |
| 6.07 | Execution history | Planned | — |  |
| 6.08 | AI service tests | Planned | — |  |

### Phase 7 — Knowledge and RAG

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 7.01 | Source ingestion design | Planned | — |  |
| 7.02 | Website ingestion security | Planned | — |  |
| 7.03 | Document extraction | Planned | — |  |
| 7.04 | Content chunking | Planned | — |  |
| 7.05 | Embeddings | Planned | — |  |
| 7.06 | Vector retrieval | Planned | — |  |
| 7.07 | Retrieval quality | Planned | — |  |
| 7.08 | Grounded response generation | Planned | — |  |
| 7.09 | Manual refresh workflow | Planned | — |  |

### Phase 8 — Agent tools and integrations

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 8.01 | Tool architecture | Planned | — |  |
| 8.02 | Product information tool | Planned | — |  |
| 8.03 | Order status tool | Planned | — |  |
| 8.04 | Support ticket creation tool | Planned | — |  |
| 8.05 | Tool permission validation | Planned | — |  |
| 8.06 | Human approval and escalation | Planned | — |  |
| 8.07 | Integration credentials | Planned | — |  |
| 8.08 | Tool execution tests | Planned | — |  |
| 8.09 | Safety restrictions | Planned | — |  |

### Phase 9 — Conversation and human support

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 9.01 | Conversation lifecycle | Planned | — |  |
| 9.02 | Customer message processing | Planned | — |  |
| 9.03 | Human escalation workflow | Planned | — |  |
| 9.04 | Agent handover | Planned | — |  |
| 9.05 | Widget API | Planned | — |  |
| 9.06 | Conversation security | Planned | — |  |

### Phase 10 — Frontend application

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 10.01 | Frontend project foundation | Planned | — |  |
| 10.02 | Brand design system | Planned | — |  |
| 10.03 | Authentication screens | Planned | — |  |
| 10.04 | Organisation onboarding | Planned | — |  |
| 10.05 | Dashboard | Planned | — |  |
| 10.06 | Agent management | Planned | — |  |
| 10.07 | Knowledge management | Planned | — |  |
| 10.08 | Conversations | Planned | — |  |
| 10.09 | Integrations | Planned | — |  |
| 10.10 | Team and permissions | Planned | — |  |
| 10.11 | Analytics | Planned | — |  |
| 10.12 | Customer chat widget | Planned | — |  |

### Phase 11 — Integration and quality

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 11.01 | Django and FastAPI integration | Planned | — |  |
| 11.02 | Database integration | Planned | — |  |
| 11.03 | Redis and Celery integration | Planned | — |  |
| 11.04 | End-to-end customer enquiry | Planned | — |  |
| 11.05 | Security verification | Planned | — |  |
| 11.06 | Performance verification | Planned | — |  |
| 11.07 | Failure recovery | Planned | — |  |
| 11.08 | User acceptance testing | Planned | — |  |

### Phase 12 — Infrastructure and deployment

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 12.01 | Cloud foundations | Planned | — |  |
| 12.02 | Terraform foundation | Planned | — |  |
| 12.03 | Remote state | Planned | — |  |
| 12.04 | Networking modules | Planned | — |  |
| 12.05 | Database modules | Planned | — |  |
| 12.06 | Redis modules | Planned | — |  |
| 12.07 | Container infrastructure | Planned | — |  |
| 12.08 | Object storage | Planned | — |  |
| 12.09 | Secrets management | Planned | — |  |
| 12.10 | AWS development environment | Planned | — |  |
| 12.11 | GCP development environment | Planned | — |  |
| 12.12 | Development application deployment | Planned | — |  |
| 12.13 | Testing environments | Planned | — |  |
| 12.14 | Production environments | Planned | — |  |
| 12.15 | CI/CD | Planned | — |  |
| 12.16 | Deployment verification | Planned | — |  |

### Phase 13 — Pilot readiness

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 13.01 | Product acceptance | Planned | — |  |
| 13.02 | Security sign-off | Planned | — |  |
| 13.03 | Operational readiness | Planned | — |  |
| 13.04 | Customer onboarding | Planned | — |  |
| 13.05 | Pilot acceptance | Planned | — |  |
| 13.06 | Release decision | Planned | — |  |
