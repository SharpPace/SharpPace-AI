# Phase 5 — Core REST API: specification record

**Status:** Completed (2026-12-10) for Tasks 5.01 to 5.05, 5.11 and 5.12.
**Scope and decisions:** `docs/engineering/phases/phase-05-core-rest-api/phase-05-consolidated-proposal.md` (scope P5-S1, P5-E1, P5-G1; open decisions O-1 to O-6, approved 2026-12-10).
**Coverage fix:** approved and applied 2026-12-10. The proposal file was removed after application; this record and the Verification section below hold what it changed.
This file records what was built and verified. Status lives only in `docs/engineering/task-status.md`.

## Task status summary

| Task | Title | Status | Evidence |
|---|---|---|---|
| 5.01 | API conventions | Completed | `docs/engineering/architecture/api-conventions.md`; `core/tests/test_phase5_api_conventions.py` |
| 5.02 | Organisation APIs | Completed (settings deferred, O-1) | `organisations/tests/test_phase5_organisation_api.py`; `organisations/tests/test_phase5_organisation_services.py` |
| 5.03 | Membership APIs | Completed (reinstate only, O-2) | `organisations/tests/test_phase5_organisation_api.py` |
| 5.04 | Role APIs | Completed | `permissions/tests/test_phase5_role_api.py`; `permissions/tests/test_phase5_role_services.py` |
| 5.05 | Agent APIs | Completed (resume added, O-3) | `agents/tests/test_phase5_agent_api.py`; `agents/tests/test_phase5_management_services.py` |
| 5.06 | Knowledge APIs | Moved to Phase 7 (P5-S1) | `phases/phase-07-knowledge-and-rag/PHASE-07.md` |
| 5.07 | Conversation APIs | Moved to Phase 9 (P5-S1) | `phases/phase-09-conversation-and-human-support/PHASE-09.md` |
| 5.08 | Support APIs | Moved to Phase 9 (P5-S1) | `phases/phase-09-conversation-and-human-support/PHASE-09.md` |
| 5.09 | Escalation APIs | Moved to Phase 9 (P5-S1) | `phases/phase-09-conversation-and-human-support/PHASE-09.md` |
| 5.10 | Integration APIs | Moved to Phase 8 (P5-S1) | `phases/phase-08-agent-tools-and-integrations/PHASE-08.md` |
| 5.11 | Audit APIs | Completed (O-4 visibility rule) | `audit/tests/test_phase5_audit_api.py` |
| 5.12 | API security tests | Completed (O-5 throttle 60/min) | `core/tests/test_phase5_api_conventions.py`; tenant, permission and forged-field cases in each module above |

## Verification

Run on 2026-12-10, after the owner incorporated the code and applied the coverage fix.

| Check | Command | Result |
|---|---|---|
| Phase 5 modules | `pytest` on the five Phase 5 API modules and the three coverage modules | 123 passed |
| Full backend suite | `pytest` from `backend/app/` | 1227 passed, 1 xfailed |
| Project coverage gate | `pytest --cov=core --cov=app_settings` | 100.00%; required 80% |

The one xfail is `agents/tests/test_agent_version_model.py::test_queryset_update_of_published_configuration_is_rejected`. It is a Phase 4 strict xfail waiting for the PostgreSQL immutability trigger (proposal §14.1), and it is unchanged by Phase 5.

## Corrections made during the phase

These differ from the approved Part 1 text and are recorded in the Part 2 proposal (section 2.2).

| Ref | Change | Reason |
|---|---|---|
| C-1 | Organisation rename requires active ownership, not `members.update`. | The catalogue has no organisation-profile permission. |
| C-2 | Invalid agent transitions return 400, not 409. | The approved 4.03 services raise a validation error. |
| C-3 | Throttle is a `SimpleRateThrottle` subclass. | `ScopedRateThrottle` reads its scope from the view. |
| C-4 | Non-delegable permissions are refused for every caller, owners included. | Owners could otherwise grant `billing.manage`. |
| C-5 | Domain audit visibility is mapped per entity type, default-deny. | O-4. |
| C-6 | Test owner fixture holds every catalogue permission. | Test fixture only; no application change. |
| C-7 | Duplicate role-key test uses the exact key. | Key format and duplicate check are separate rules. |
| C-8 | Replacing a role's grants bumps assignees' `authorization_version`. | Cached capability documents must be invalidated. |

Two further corrections were made after the owner incorporated the code:

- **Convention doc assertion.** The test searched for `{"detail", "code"}`, but the document writes the shape as `{"detail": "<safe message>", "code": "<code>"}`. The assertion was corrected to match the document. The check still confirms that the error shape is recorded.
- **Dead facades removed.** `core/authorization.py` had four facade functions with no callers (`delegable_permission_keys`, `create_custom_role`, `update_custom_role`, `replace_role_permissions`). They were removed per the coverage-fix proposal.

## Known limits

- Agents have no own-scope field, so an "own" scope on `agents.view` returns no agents. Tenant-scope access works. Own-scope access is out of the approved Phase 5 scope.
- Agent version `configuration` is validated by `validate_agent_configuration`. A non-object payload was not covered by a dedicated test.
- Context7 was not connected during the phase. The Django 5.2.20, DRF 3.18.3 and drf-spectacular 0.30.0 APIs were checked against the project's own code and the pinned versions, under the fallback approved on 2026-12-10. A library-level Context7 check is still outstanding.
- Organisation settings (O-1) are not built. They need a migration and their own proposal.
- Filtering and sorting query parameters are not offered on any Phase 5 list (see `api-conventions.md`).
