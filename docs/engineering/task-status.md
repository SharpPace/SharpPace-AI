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
| 3 | Multi-tenancy and RBAC | Completed (3.01–3.14; 3.04–3.14 approved by project owner 2026-12-08, code in commit 356a702, backend suite 938 passed, coverage 100%) |
| 4 | Core business domain | In progress (consolidated proposal approved 2026-12-09; 4.01–4.03 completed; 4.14, 4.15 approved for incorporation; 4.04–4.13 deferred to mapped phases per OB-1) |
| 5 | Core REST API | Completed for the approved scope (5.01–5.05, 5.11, 5.12; 5.06–5.10 moved to Phases 7–9 per P5-S1). 123 Phase 5 tests passed; full suite 1227 passed, 1 xfailed; coverage gate 100%. Record: phases/phase-05-core-rest-api/phase-05-spec.md |
| 6 | AI service foundation | Completed with open items (6.01–6.08 GREEN; 158 AI tests passed, 100% coverage, ruff/format/mypy clean. Open: D-5 Bedrock model ID and region not confirmed, no live model call; no `ai` service in docker-compose.yml; nonce store is per-process (Redis needed for multi-worker, D-3); requested-capability check (D-6) not implemented; AmosProduction and AmosFastapi packs not re-checked at close-out; nothing pushed. Record: phases/phase-06-ai-service-foundation/PHASE-06.md, proposal: proposals/phase-06-consolidated-proposal.md) |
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
| 3.01 | Organisation model | Completed | — | Decisions D1–D8 approved as recommended 2026-12-08; code incorporated. Approved record in phases/phase-03-multi-tenancy-and-rbac/phase-03-spec.md (proposal removed after completion). App `organisations`, model `Organisation`; `created_by` provenance only, ownership deferred to 3.02/3.12; no plan/subscription in MVP. Amendment 1: `Status.values` in `Meta` raised `NameError`, fixed with a literal status list. Foundation-test carve-out for `organisations` in test_app_structure.py and test_project_bootstrap.py. Tests organisations/tests/test_organisation_model.py (19). Full suite: 491 passed, coverage 100%. Ruff check and format pass. Migration organisations/0001_initial | Proposal `docs/engineering/proposals/task-3.01-proposal.md` (model `Organisation` in app `organisations`; `created_by` provenance only, ownership deferred to 3.02/3.12; no plan/subscription in MVP). Tests `organisations/tests/test_organisation_model.py` (11), RED at collection: `ModuleNotFoundError: No module named 'organisations.models'`. Source check: AmosDrf + Context7 (Django 5.2) recorded in the proposal. Green pass pending owner confirmation of incorporation |
| 3.02 | Organisation membership | Completed | — | Proposal `docs/engineering/proposals/task-3.02-proposal.md` (model `OrganisationMembership` in app `organisations`; decisions M1–M11). Durable one-row-per-(organisation, user); `status` active/suspended/revoked/expired; `joined_at`, `authorization_version`; organisation FK CASCADE, user FK PROTECT. Role assignment deferred to 3.06, invitations to 3.03, revocation/ownership services to 3.11/3.12. Tests `organisations/tests/test_organisation_membership.py` (23). Incorporated by owner; formatting fix in `0002_organisationmembership.py` applied by owner. Full suite 514 passed, coverage 100%; ruff check and format --check pass. Approved record in phases/phase-03-multi-tenancy-and-rbac/phase-03-spec.md (proposal removed after completion). Source check: AmosDrf (model-patterns, rbac-org-scoping, test-matrix, never) + Context7 (Django 5.2 constraints) recorded in the proposal |
| 3.03 | Organisation invitations | Completed | — | Approved record in phases/phase-03-multi-tenancy-and-rbac/phase-03-spec.md (proposal removed after completion). `OrganisationInvitation` (I1–I12): SHA-256 token digest only, single-use, expiring; services `create_invitation`, `accept_invitation`, `revoke_invitation`, `expire_stale_invitations` (no permission gate until 3.11). Migration `organisations/0003_organisationinvitation`. Tests `organisations/tests/test_organisation_invitation_model.py` (24) and `test_organisation_invitation_services.py` (27). One test corrected: `EmailField` asserted via `isinstance` (Django reports `CharField` internally). Full suite 565 passed, coverage 100%. Ruff check and format pass. |
| 3.04 | Permission catalogue | Completed | — | Consolidated proposal `docs/engineering/proposals/phase_3_consolidated_proposal_revised.md` §3.04. Creates the `permissions` app + `PermissionDefinition` + seed migration. |
| 3.05 | Roles | Completed | — | Consolidated proposal §3.05. `TenantRole`, `RolePermissionGrant`, system role templates, `instantiate_system_roles`. |
| 3.06 | Role assignments | Completed | — | Consolidated proposal §3.06. `MembershipRole`, `TenantGroup`/`GroupMembership`/`GroupRole`, `effective_grants`, `assign_role`/`revoke_role`, `AuthorizationAuditEvent` (audit app) + `core.audit` bridge. |
| 3.07 | Permission scopes | Completed | — | Consolidated proposal §3.07. `Scope` enum + `scopes_for`/`apply_scope`; `team` scope deferred to a team-owned resource. |
| 3.08 | Platform administration | Completed | — | Consolidated proposal §3.08. `permissions/platform.py`; platform admin never implies tenant access. |
| 3.09 | Tenant-aware querysets and managers | Completed | — | Consolidated proposal §3.09. `core/tenancy.py` (`TenantQuerySet`/`TenantManager`/`TenantOwnedModel`, `get_tenant_object_or_404`). |
| 3.10 | Tenant resolution | Completed | — | Consolidated proposal §3.10. `organisations.middleware.TenantResolutionMiddleware`; `X-Organisation-ID` header + session fallback, validated. |
| 3.11 | Permission enforcement | Completed | — | Consolidated proposal §3.11. Authorization engine (`permissions.services`) + `core.authorization` facade + `core.permissions` DRF classes. |
| 3.12 | Owner protection | Completed | — | Consolidated proposal §3.12. `OrganisationOwnership` + transactional last-owner/transfer/offboarding services. |
| 3.13 | Tenant isolation tests | Completed | — | Consolidated proposal §3.13. Tests-only: cross-tenant/forged/suspended/revoked/scope/last-owner matrix. |
| 3.14 | Tenant-aware authentication APIs | Completed | — | Consolidated proposal §3.14. Organisation select/list, capabilities, members, invitations create/accept/revoke under `/api/v1/organisations/`. |

### Phase 4 — Core business domain

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 4.01 | Agent model | Completed | — | Consolidated proposal `docs/engineering/proposals/phase-04-consolidated-proposal.md` §4. `Agent` (app `agents`, inherits `core.tenancy.TenantOwnedModel`). Tests `agents/tests/test_agent_model.py` (26). OD-1 applied (`UniqueConstraint(organisation, name)`). Migration `agents/migrations/0001_initial.py`. |
| 4.02 | Agent configuration | Completed | — | Consolidated proposal §4 (`AgentVersion`, immutable published versions, draft guard) and §7 (`validate_agent_configuration`). Migration `agents/migrations/0002_agentversion.py` (composite tenant FK, RunSQL). Tests `agents/tests/test_agent_version_model.py`, `test_agent_configuration_validation.py`. One strict xfail remains until the PostgreSQL immutability trigger lands (proposal §14.1). |
| 4.03 | Agent publishing and lifecycle | Completed | — | Consolidated proposal §6 (`agents/services.py` lifecycle state machine: draft, publish, activate, rollback, pause, resume, archive; row locks; one audit event per transition). Tests `agents/tests/test_agent_lifecycle_service.py` (39 passed). The `Agent.active_version` composite FK is migration `0003_agent_active_version.py` (created; verified by 4.15). |
| 4.04 | Knowledge base | Planned | — | Deferred to Phase 7 (`knowledge` app) per OB-1. |
| 4.05 | Knowledge sources | Planned | — | Deferred to Phase 7 per OB-1. |
| 4.06 | Document management | Planned | — | Deferred to Phase 7 per OB-1. |
| 4.07 | Knowledge processing records | Planned | — | Deferred to Phase 7 per OB-1. |
| 4.08 | Conversations | Planned | — | Deferred to Phase 9 (`conversations` app) per OB-1. |
| 4.09 | Messages | Planned | — | Deferred to Phase 9 per OB-1. |
| 4.10 | Customer records | Planned | — | Deferred to Phase 9 per OB-1. |
| 4.11 | Support tickets | Planned | — | Deferred to Phase 9 (`support` app) per OB-1. |
| 4.12 | Escalations | Planned | — | Deferred to Phase 9 (`support` app) per OB-1. |
| 4.13 | Integrations | Planned | — | Deferred to Phase 8 (`integrations` app) per OB-1. |
| 4.14 | Audit events | Completed | — | Consolidated proposal §4/§8: `DomainAuditEvent` in existing `audit` app (immutable snapshots, append-only), `record_domain_event` writer with 8 KB payload check, and `core.audit` bridge. Migration `audit/migrations/0003_domainauditevent.py`. Tests `audit/tests/test_domain_audit_event.py` (19 passed). |
| 4.15 | Model relationship verification | In progress (tests GREEN: 16 passed) | — | Consolidated proposal §5/§12: `core/tests/test_phase4_model_relationships.py`. Migration `agents/migrations/0003_agent_active_version.py` (composite FK for `active_version`, proposal §10.1) created on owner request. Pending: the written review appended to `phase-04-spec.md`. |
### Phase 5 — Core REST API

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 5.01 | API conventions | Completed | — | api-conventions.md; test_phase5_api_conventions.py. Response shape kept (P5-E1). |
| 5.02 | Organisation APIs | Completed | — | Create, current, rename (owner-only, C-1). Settings deferred (O-1). phase-05-spec.md. |
| 5.03 | Membership APIs | Completed | — | Retrieve, suspend, remove, reinstate (O-2). Invite and accept from 3.14. phase-05-spec.md. |
| 5.04 | Role APIs | Completed | — | Roles CRUD, set permissions (C-4), assign and revoke. test_phase5_role_api.py, test_phase5_role_services.py. |
| 5.05 | Agent APIs | Completed | — | Agents CRUD, versions, publish, pause, resume (O-3), archive. test_phase5_agent_api.py, test_phase5_management_services.py. |
| 5.06 | Knowledge APIs | Planned | — | Moved to Phase 7 (P5-S1); full text in that phase file. |
| 5.07 | Conversation APIs | Planned | — | Moved to Phase 9 (P5-S1); full text in that phase file. |
| 5.08 | Support APIs | Planned | — | Moved to Phase 9 (P5-S1); full text in that phase file. |
| 5.09 | Escalation APIs | Planned | — | Moved to Phase 9 (P5-S1); full text in that phase file. |
| 5.10 | Integration APIs | Planned | — | Moved to Phase 8 (P5-S1); full text in that phase file. |
| 5.11 | Audit APIs | Completed | — | Read-only audit lists, entity-scoped visibility (O-4, C-5). test_phase5_audit_api.py. |
| 5.12 | API security tests | Completed | — | Security cases in each module; TenantWriteThrottle 60/min (O-5, C-3). test_phase5_api_conventions.py. |

### Phase 6 — AI service foundation

| Task | Title | Status | Jira | Notes |
|---|---|---|---|---|
| 6.01 | FastAPI project structure | GREEN (9 passed: health + config) | — | ai/tests (health, config). Needed pyproject filterwarnings ignore for upstream opentelemetry._logs deprecation (owner-approved) |
| 6.02 | Internal service authentication | GREEN (34 passed: unit + route auth cases) | — | HMAC over method.path.timestamp.nonce.sha256(body); tests/unit/test_internal_auth.py + route auth cases. Fix: signature compared as bytes (non-ASCII no longer 500) |
| 6.03 | Execution context | GREEN (51 passed: unit + route) | — | Strict Pydantic ExecutionContext (extra=forbid, strict scalars, agents.execute gate → 403); tests/unit/test_execution_context.py + route cases. Requested-capability check not implemented (no field in request) |
| 6.04 | LLM provider abstraction | GREEN (28 passed) | — | LLMProvider Protocol + BedrockProvider (boto3 converse, mocked); tests/unit/test_llm_provider.py. Adds ProviderUnavailable (D-8), total_max_attempts retry config (D-10), ResourceNotFound → invalid request (D-8); missing-usage → zero tokens pinned (D-9) |
| 6.05 | LangGraph foundation | GREEN (15 passed) | — | StateGraph prepare→generate→validate→decide_escalation, bounded loop + recursion backstop; tests/unit/test_graph.py. Amos LangGraph pack checked (stop on every loop, no import-time side effects) |
| 6.06 | Agent execution lifecycle | GREEN (30 passed: route suite) | — | execute_agent orchestration; tests/integration/test_execute_route.py. Recursion limit → failed escalation (200); fallback customer message; opaque 500; D-1 (failures return 200 + escalate) confirmed |
| 6.07 | Execution history | GREEN (43 passed: unit + route) | — | ExecutionRecord (no secrets/content, extra=forbid, ge=0 counts/duration, status Literal) + structured log (one event, signed correlation id, no content); tests/unit/test_execution_history.py + route log cases. D-11 applied |
| 6.08 | AI service tests | GREEN: 158 passed, 100% coverage. Nonce store fails closed at capacity (D-12a applied); mypy clean; ruff clean | — | Whole AI suite: config 7, execution_context 30, history 10, graph 15, internal_auth 17, llm_provider 28, llm_dependencies 4, agent_service 6, execute route 35, health 3, app_errors 3 |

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
