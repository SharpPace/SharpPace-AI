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
| 6 | AI service foundation | Completed with open items (6.01–6.08 GREEN; 158 AI tests passed, 100% coverage, ruff/format/mypy clean. Open: D-5 Bedrock model ID and region not confirmed, no live model call; no `ai` service in docker-compose.yml; nonce store is per-process (Redis needed for multi-worker, D-3); requested-capability check (D-6) not implemented; AmosProduction and AmosFastapi packs not re-checked at close-out; nothing pushed. Record: phases/phase-06-ai-service-foundation/PHASE-06.md, proposal: phases/phase-06-ai-service-foundation/phase-06-consolidated-proposal.md) |
| 7 | Knowledge and RAG | Awaiting project-owner approval. Governing proposal: proposals/phase-07-consolidated-proposal.md (owner-reviewed, supersedes phases/phase-07-knowledge-and-rag/phase-07-consolidated-proposal.md). Owner decisions recorded: P7-D2 Celery+Redis (was Lambda+SQS); P7-OD4 Option A, Phase 6 HMAC scheme plus Redis nonce store (no Phase 6 contract change). Still for owner acknowledgement: RR-A adds RLS; 7.02 website crawl as Slice B. Incorporation runs one task at a time in roadmap order on approval. |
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
| 4.01 | Agent model | Completed | — | Consolidated proposal `docs/engineering/phases/phase-04-core-business-domain/phase-04-consolidated-proposal.md` §4. `Agent` (app `agents`, inherits `core.tenancy.TenantOwnedModel`). Tests `agents/tests/test_agent_model.py` (26). OD-1 applied (`UniqueConstraint(organisation, name)`). Migration `agents/migrations/0001_initial.py`. |
| 4.02 | Agent configuration | Completed | — | Consolidated proposal §4 (`AgentVersion`, immutable published versions, draft guard) and §7 (`validate_agent_configuration`). Migration `agents/migrations/0002_agentversion.py` (composite tenant FK, RunSQL). Tests `agents/tests/test_agent_version_model.py`, `test_agent_configuration_validation.py`. One strict xfail remains until the PostgreSQL immutability trigger lands (proposal §14.1). |
| 4.03 | Agent publishing and lifecycle | Completed | — | Consolidated proposal §6 (`agents/services.py` lifecycle state machine: draft, publish, activate, rollback, pause, resume, archive; row locks; one audit event per transition). Tests `agents/tests/test_agent_lifecycle_service.py` (39 passed). The `Agent.active_version` composite FK is migration `0003_agent_active_version.py` (created; verified by 4.15). |
| 4.04 | Knowledge base | Verification passed | — | Owner approved the proposal 2026-12-10 (`proposals/phase-07-consolidated-proposal.md` §4.2, per OB-1). RED: 25 tests, collection error `No module named 'knowledge.models'`. GREEN: `knowledge/tests/test_knowledge_base_model.py` 25 passed. Full suite 1227 passed, 1 xfailed (existing Phase 4 strict xfail), coverage 100%. Changes: `knowledge` added to `INSTALLED_APPS`; `knowledge/apps.py` corrected (was copied from audit: name `audit`, now `knowledge`); migration `knowledge/migrations/0001_initial.py` generated by `makemigrations` and includes all four knowledge models from `models.py` (owner decision 2026-12-10: keep all four in 0001; the 4.05–4.07 tables are therefore in this migration, and their tasks still need their own approval for tests and code; rollback is `migrate knowledge zero`, which drops all four tables); `core/tests/test_app_structure.py` and `test_project_bootstrap.py` updated so `knowledge` counts as an approved app. Migration not yet applied to a database. Owner to confirm before Completed. |
| 4.05 | Knowledge sources | Verification passed | — | `proposals/phase-07-consolidated-proposal.md` §4.2 (`KnowledgeSource`) + Appendix A.1 per OB-1. RED: 26 passed, 1 failed (composite-FK isolation). GREEN after owner-approved migration `knowledge/migrations/0002_composite_fks.py` (owner approved 2026-12-10; verbatim from Appendix A.1): `knowledge/tests/test_knowledge_source_model.py` 27 passed. 0002 adds the four OB-2 composite FKs (source→KB, document→source, job→source, job→document), all ON DELETE CASCADE; rollback is `migrate knowledge 0001` (reverse_sql drops the four constraints). Full suite 1279 passed, 1 xfailed, coverage 100%. Shared helpers in `knowledge/tests/helpers.py`; 4.04 tests moved to them. Migration not yet applied outside the test DB. |
| 4.06 | Document management | Verification passed | — | `proposals/phase-07-consolidated-proposal.md` §4.2 (`KnowledgeDocument`, `storage_key` P7-OD1, edit flow P7-OD5) per OB-1. Tests `knowledge/tests/test_knowledge_document_model.py` (23): all pass against the already-incorporated `models.py` and migrations 0001/0002, so no new code or migration for this task. Covers opaque `storage_key` (no bytes), active-only SHA dedup (`kdoc_org_src_sha_active_unique`, superseded row frees the hash), eight processing states, composite FK document→source, SET_NULL uploader. Full suite 1302 passed, 1 xfailed, coverage 100%. |
| 4.07 | Knowledge processing records | Verification passed | — | `proposals/phase-07-consolidated-proposal.md` §4.2 (`KnowledgeIngestionJob`) + Appendix A.1 per OB-1. Tests `knowledge/tests/test_knowledge_ingestion_job_model.py` (29): all pass against the incorporated `models.py` and migrations 0001/0002, so no new code/migration for this task. Covers three per-stage statuses + check constraints, `processing_version>=1`, `idempotency_key` partial-unique per org (blank default never collides), outbox/heartbeat timestamps nullable, job→source and job→document composite FKs (0002), and the three-way consistency `job.document.source == job.source`. Full suite 1331 passed, 1 xfailed, coverage 100%. This completes the Phase 7 knowledge-model tasks (4.04–4.07); migrations 0001/0002 applied to the test DB only. |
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
| 5.06 | Knowledge APIs | Verification passed (lint follow-ups for owner) | — | Appendix A.3/K/L incorporated by owner 2026-12-10, plus owner fix to `knowledge/views.py` (`InternalActiveSourcesView` now uses `apps.get_model("organisations","Organisation")` — no cross-domain import). Deps installed into `.venv` from `requirements/dev.txt` (celery[redis] 5.4.0, redis 5.2.1, boto3, django-storages). `.env`/`.env.example`: added `KNOWLEDGE_S3_BUCKET`, `AWS_S3_REGION` placeholders (prod.py requires them at import, like `SENDGRID_API_KEY`). **Full suite: 1372 passed, 1 xfailed (existing Phase 4), coverage 100%.** Knowledge tests ruff check + format clean. Test fixes applied (mine): blank-name KB = DRF field-error shape; upload response nested `{source,document}`; upload dedup pinned to delivered behaviour (new source per upload → no cross-upload dedup); internal callback signature-rejection asserts 403 (DRF converts `AuthenticationFailed` to 403 on no-authenticator views; §5.4 said 401); replay test uses a unique nonce (shared real Redis). Permission snapshot tests updated 44→45 (A.3). OWNER FOLLOW-UPS (app-code, not blocking tests): ruff on app code — `views.py:213` B904 (`raise ... from`), `tasks.py:62` import order, `migrations/0001_initial.py:3` import order, and `ruff format` of `services.py`/`views.py`/`tasks.py`. OPEN FINDINGS: (1) `DELETE /knowledge/documents/{id}/` in §5.4 has no view/route in K.6/K.7; (2) upload content-dedup effectively dead (per-new-source scope) vs §9 matrix "dedup"; (3) 401-vs-403 on internal endpoints. Source check still partly owed before the 5.06 record: AmosDrf view-viewset/serializer/auth-permissions/service-pattern/celery-tasks + Context7 (DRF). |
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
| 7.01 | Source ingestion design | Verification passed (code already incorporated) | — | `phase-07-consolidated-proposal.md` §6 + Appendix D/E (Celery+Redis runtime, P7-D2 Option 1, behind cloud-agnostic ports RR-B; `stages.py` entry points). Tests authored per D.7/E.6: `ai/tests/unit/test_messages.py`, `test_redis_nonce_store.py`, `test_django_client.py`, `test_worker.py`, `test_stages.py` — **49 passed** against the already-present AI modules (owner incorporated the whole Phase 7 AI tree at once, so GREEN not RED). Ruff clean. NOTE for 7.06/7.08: the bundled graph/history incorporation breaks 16 **pre-existing** Phase 6 tests (`test_graph.py` ×14 — async `retrieve` node vs sync `.invoke`; `test_execution_history.py` ×2 — new retrieval count keys); those belong to the 7.06/7.08 J.13 test map, not 7.01. |
| 7.02 | Website ingestion security | Verification passed for Slice B (URL policy, pinned crawl, and Option A wiring: one `KnowledgeDocument` per crawled page via signed internal routes). Proposals: `task-7.02-proposal.md` (Slice B.1), `task-7.02-wiring-django-proposal.md`, `task-7.02-wiring-ai-proposal.md` (both approved, incorporated). **7.02b domain verification:** proposal `task-7.02b-domain-verification-proposal.md` APPROVED 2026-12-10; RED tests written (backend 40 failed of 40; AI domain tests 16 failed and 7 errors); owner to incorporate and generate migration `0004_domain_verification`. Backend **1404 passed, 1 xfailed**, coverage 100%; AI **400 passed, 2 skipped** (opt-in HNSW gate and real Bedrock eval), coverage 91.45%. Migration `knowledge/0003_website_pages` applied. Retired `test_website_refused_in_slice_a` deleted per decision A1. **Gate open:** legal review and domain-verification UX must be confirmed before any live website source is enabled. Domain verification (7.02b) has no proposal yet. | — | `phase-07-consolidated-proposal.md` §7 Slice B — **deferred until Slice A green** (allowlist + private-IP block + per-hop redirect re-validation + byte/redirect/crawl caps, P7-OD10); `ingestion/crawl.py` + SSRF RED tests authored at that point |
| 7.03 | Document extraction | Verification passed (code already incorporated) | — | `phase-07-consolidated-proposal.md` Appendix G (`extract.py` detect-by-content, `normalise.py`). Tests in `ai/tests/unit/test_extract_and_chunk.py` (shared with 7.04): sniff-by-bytes vs declared MIME, empty terminal, encrypted PDF, PDF page cap, valid DOCX, DOCX ZIP-bomb cap, non-Word zip, corrupt archive, HTML strips script/hidden/comments + keeps title, text char cap, normalise zero-width/BOM/control stripping. **23 passed** (with 7.04). **Finding (owner, config):** `extract._extract_html` triggers lxml's `strip_cdata` `DeprecationWarning`; under the suite's `filterwarnings=error` this errors, so the HTML test carries a narrow per-test ignore — pyproject `[tool.pytest.ini_options] filterwarnings` should gain the same narrow ignore (as it already has for opentelemetry). |
| 7.04 | Content chunking | Verification passed with 1 defect flagged (code already incorporated) | — | `phase-07-consolidated-proposal.md` Appendix G (`chunk.py` token-bounded, overlap, P7-OD6; final-flush `dirty` fix). Tests in `test_extract_and_chunk.py`: empty→no chunks, param validation, citation carries base+chunk_index+heading_path, heading hierarchy, overlap shared between consecutive chunks, large sub-ceiling unit stays one chunk <8192, normal chunks <8192, and G.4 `test_no_trailing_overlap_only_chunk`. **Defect for owner (7.04):** `_hard_wrap`/`add_unit` can infinite-recurse — a single unit above `MAX_CHUNK_TOKENS` (≥~8000 tokens, no `.!?` or blank-line boundaries) made of uniform-length tokens yields a greedy piece that is *still* over the ceiling, re-entering `_hard_wrap` unchanged with no progress (reproduced by `"word " * 40000`). The ceiling test was written to avoid triggering it; a progress-guaranteed hard-wrap fix is needed. **Decision approved (`phase-07-open-items-proposal.md` D-7.04):** owner-applied fix; RED test `ai/tests/unit/test_chunk_hard_wrap.py` (2 chunker tests raise RecursionError, 1 hard-wrap bound test fails, 1 no-words-lost guard passes). Proposal `task-7.04-7.05-fixes-proposal.md` APPROVED 2026-12-11 (adds `tokens.py`, a full `chunk.py` and a full `bedrock.py`; overlap tail dropped for oversize units). Incorporated; full AI suite **429 passed, 2 skipped, 0 failed** (2026-12-11). The two `RecursionError` tests now pass. |
| 7.05 | Embeddings | Verification passed (code already incorporated) | — | `phase-07-consolidated-proposal.md` Appendix H (`bedrock.py` Titan v2, `fake.py`, `provider.py`). Tests in `ai/tests/unit/test_embeddings.py`: Titan V2 request body + vector/`input_tokens`, `model_key=model@dim`, bad dimension rejected, empty text rejected w/o call, `ClientError` throttling→retryable / validation→terminal, `BotoCoreError`→retryable, wrong-length & non-list response→terminal, `embed_batch([])`→[], **bounded concurrency** (semaphore caps in-flight calls), FakeEmbeddingProvider parity (protocol isinstance, deterministic, unit-normalised, distinct vectors, empty rejected, batch parallels inputs). Bedrock client faked — no AWS. **17 passed.** **Note (owner):** `bedrock.MAX_INPUT_TOKENS = 8192` is defined but unused — no input-length guard exists (the adapter relies on Titan to reject oversize input); confirm whether a pre-send token guard was intended. **Decision approved (`phase-07-open-items-proposal.md` D-7.05):** pre-send guard at `len(text) > MAX_INPUT_TOKENS * TOKEN_CHARS` (amended from the `//` form, which does not refuse 32,769 chars), terminal, before any provider call. Proposal `task-7.04-7.05-fixes-proposal.md` APPROVED 2026-12-11. RED test `ai/tests/unit/test_embedding_input_guard.py`. Incorporated; passes in the full AI suite run of 2026-12-11. |
| 7.06 | Vector retrieval | Verification passed (code already incorporated) | — | `phase-07-consolidated-proposal.md` Appendix F + J (AI-owned pgvector store P7-D3/RR-A; HNSW P7-OD7; `retrieve` node). **Appendix F (DB-backed, pgvector harness `ai/tests/integration/conftest.py` — isolated `sharppace_ai_test` DB, real Alembic migration in subprocess, non-superuser `rls_probe` role for RLS, skips cleanly if Postgres down):** `test_repository.py` (replace writes version+embeddings, idempotent redelivery, older versions removed, invalid chunks refused before write, requires transaction, non-uuid refused, search orders by distance, dedup+2-chunk/document cap, digest lookup org-scoped, HNSW `ix_chunk_embedding_hnsw` present), `test_budget.py` (over-limit refused, idempotent per job, isolated by org/day, concurrent reservations respect limit). **`test_repository_isolation.py` = RR-A RELEASE GATE (also 7.07):** app-filter cross-tenant search empty **and** RLS-alone blocks cross-tenant via raw SELECT as `rls_probe` (fail-closed unset-GUC check runs first on a fresh connection). **Appendix J (`retrieve` node wiring):** `test_graph.py` rewritten to async (`await graph.ainvoke`; happy trace `prepare→retrieve→generate→validate→decide_escalation`; retrieval-error escalates with `error_category=retrieval_error`; invalid-citation regenerate-then-escalate), `test_nodes.py` (source-block escaping, `make_validate` answer_status transitions), `test_retrieval.py` (signed-context org, empty query/no-kb → [], min_score + S#-labelling), `test_service.py` (retrieval skipped w/o capability or kb, Phase-6 path unchanged, counts recorded when enabled), `test_execution_history.py` fixed for new `retrieval_hit_count`/`answer_status`/`citation_count` keys. **Full AI suite: 281 passed / 0 failed, coverage 92.33%** (the 16 pre-existing Phase-6 graph/history failures from the 7.01 bundled incorporation are now resolved). Ruff clean. HNSW ≥10k-row EXPLAIN gate + golden eval remain 7.07. |
| 7.07 | Retrieval quality | Verification passed (code already incorporated) | — | `phase-07-consolidated-proposal.md` §9 (7.06–7.07) + Appendix F. CI gate `ai/tests/integration/test_retrieval_quality.py`: `ix_knowledge_chunk_tsv` GIN index present; curated 28-case e-commerce golden set (`golden_corpus.py`) recall@1 = 1.0 with the deterministic embedder; topic query ranks its own chunk first. **HNSW EXPLAIN gate** `test_hnsw_index_used_on_10k_rows`: 10,000 embeddings, planner uses `ix_chunk_embedding_hnsw` — **passed** (run with `AI_RUN_HNSW_GATE=1`, ~120 s, so opt-in). Nightly `test_retrieval_eval_real.py`: Bedrock recall@3 on paraphrases, gated by `AI_RUN_REAL_EVAL` (skipped by default, not run here — needs AWS). Cross-tenant RR-A release gate remains in `test_repository_isolation.py` (7.06). **P7-OD8 per-model calibration (owner chose settings):** tests authored RED in `ai/tests/unit/test_retrieval_calibration.py` (8 cases: `retrieval_min_score_by_model` settings field and env JSON, values in [0,1], uncalibrated or empty map refuses before any DB/embed work, per-model threshold applied). Proposal `docs/engineering/phases/phase-07-knowledge-and-rag/proposals/task-7.07-calibration-proposal.md` **approved and incorporated** (`config.py`, `retrieval.py`, `main.py`); §7.4 test updates applied (`test_retrieval.py`, `test_retrieval_quality.py`, `test_retrieval_eval_real.py`). The old global `retrieval_min_score` is removed. **Full AI suite: 301 passed, 2 skipped (the opt-in gates above).** Ruff format and check clean on all files changed in this change. |
| 7.08 | Grounded response generation | Verification passed (code already incorporated) | — | `phase-07-consolidated-proposal.md` Appendix J + P7-OD9 (delimited sources, `[S#]` validation, `answer_status` cited/partial/no_source, one-regeneration-then-escalate, no tools bound). The J.13 formal map (`test_retrieval.py`, `test_nodes.py` answer-status, `test_graph.py` invalid-citation-regenerate-then-escalate + retrieval-error, `test_service.py` retrieval skip/Phase-6/counts, `test_execution_history.py` counts-only) was authored under 7.06. **Added for 7.08 (P7-OD9 controls not yet covered):** `test_nodes.py` generate-node prompt construction — grounds prompt with directive + bracket-label rule + delimited SOURCES block, no-evidence directs escalation (no SOURCES block), Phase-6 prompt verbatim when retrieval off, appends validation feedback on retry, **`test_generate_binds_no_tools`** (the `LLMProvider.generate` contract has no tool parameter and the node calls it with only system/messages/config); new `test_grounded_execute.py` end-to-end over async `execute_agent` — customer message isolated in the user turn while the injection-defence rule stays in the trusted system prompt (instruction hierarchy), retrieved `</source>`/`<source`/`<script>` markup neutralised before reaching the model, empty-evidence turn escalates (`uncertain`) as `no_source` with no citations and the generic hand-off line (control token never leaked). **+8 tests; full AI suite 289 passed / 0 failed, coverage 92.43%.** Ruff clean. Provider/retriever stubbed — no network, no AWS, no DB. |
| 7.09 | Manual refresh workflow | Verification passed (owner incorporated purge + outbox code). Backend **1384 passed, 1 xfailed**; AI **308 passed, 2 skipped** (skips: HNSW gate and real Bedrock eval, both opt-in). | — | `phase-07-consolidated-proposal.md` Appendix E/K/L (Celery+Redis P7-D2 Option 1 behind cloud-agnostic ports RR-B; transactional outbox + signed status callback, Option A). Purge design: `docs/engineering/phases/phase-07-knowledge-and-rag/proposals/task-7.09-purge-proposal.md` (approved). RED tests: `backend/app/knowledge/tests/test_purge.py`, `ai/tests/unit/test_purge_consumer.py`. Defect: `services.py` integer org id in source purge message. **Closed (`phase-07-open-items-proposal.md` D-7.09-org):** the code sends `str(public_id)`, and `test_purge.py` asserts it (lines 163, 203). Open sub-item: AI application role DELETE grants on budget tables, blocked on RR-A owner sign-off (consolidated Appendix F.4). |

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
