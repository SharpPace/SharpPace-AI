# Phase 4 — Core Business Domain: Specification Record

Scope and decisions are in `docs/engineering/phases/phase-04-core-business-domain/phase-04-consolidated-proposal.md` (approved 2026-12-09, OB-1, OB-2, OD-1 to OD-7). This file records what was built and verified.

## Task status summary

| Task | Title | Status | Evidence |
|---|---|---|---|
| 4.01 | Agent model | Completed | `agents/tests/test_agent_model.py` (26) |
| 4.02 | Agent configuration | Completed | `agents/tests/test_agent_version_model.py`, `test_agent_configuration_validation.py` |
| 4.03 | Agent publishing and lifecycle | Completed | `agents/tests/test_agent_lifecycle_service.py` (39) |
| 4.04–4.13 | Knowledge, conversations, customers, tickets, escalations, integrations | Deferred per OB-1 | Phases 7, 8 and 9 |
| 4.14 | Audit events | Completed | `audit/tests/test_domain_audit_event.py` (19) |
| 4.15 | Model relationship verification | Completed | `core/tests/test_phase4_model_relationships.py` (16) — see the review below |

## 4.15 — Model relationship verification review

### What was verified

The suite checks the two cross-model tenant-owned relationships in proposal §5 against the real PostgreSQL schema. The database tests use `bulk_create`, `QuerySet.update` and raw SQL, which bypass the model's own `save()` checks. A passing test therefore shows the database constraint works, not just the application code.

| Relationship | Constraint | Verified by |
|---|---|---|
| 1. `agents_agentversion(organisation_id, agent_id)` → `agents_agent(organisation_id, id)` | `agents_agentversion_tenant_agent_fk`, `ON DELETE CASCADE` (migration 0002) | Constraint exists in `pg_constraint`; `confdeltype` is `c`; `bulk_create` and `update()` pointing at another organisation's agent are refused; deleting an agent row removes its versions in the database |
| 2. `agents_agent(organisation_id, id, active_version_id)` → `agents_agentversion(organisation_id, agent_id, id)` | `agents_agent_tenant_active_version_fk`, `ON DELETE SET NULL (active_version_id)` (migration 0003) | Constraint exists; `update()` pointing at another organisation's version and at another agent's version in the same organisation is refused; a null pointer is allowed for a draft agent; deleting the version nulls only `active_version_id`; the model's `save()` also refuses another agent's version |

The remaining checks are structural: `agents` is an installed app; the `agents` domain code imports no other domain app (checked by parsing the source with `ast`); both parent unique keys named in proposal §10.1 exist; the PostgreSQL server is version 15 or later; and `makemigrations --check` reports no pending changes.

### Results

- Before migration 0003: 12 passed, 4 failed. All four failures were relationship-2 checks, and the cause was the missing constraint, not the tests.
- After migration 0003 (`--create-db`): 16 passed, 0 failed.
- Full backend suite: 1104 passed, 1 xfailed, 0 failed. Coverage 98.23%, gate 80%.

The xfailed test is the 4.02 strict test for `QuerySet.update()` on a published configuration. It stays xfail until the PostgreSQL immutability trigger lands (proposal §14.1).

### What was not verified

- **Reverse migration.** `0003` has `reverse_sql` that drops the constraint. The reverse was not run against a live database; only the SQL was checked.
- **Column-list behaviour as catalogue data.** The SET NULL behaviour is verified by behaviour (only `active_version_id` is nulled), not by reading `pg_constraint.confdelsetcols`.
- **PostgreSQL version floor.** The suite requires 15 or later, which is the minimum for the column-list `SET NULL` form. Infrastructure must pin an image at or above that version.
- **Concurrent writes to the foreign keys.** The composite FKs are tested for refusal and cascade, not under concurrent transactions.

### Residual risks carried forward

1. **Relationship 2 has `db_constraint=False` on the Django field.** If someone removes migration 0003's raw SQL, enforcement is lost silently. The compensating control (proposal §5) is that `test_relationship_2_composite_fk_exists_on_agent` fails if the constraint is missing. That control is now in place.
2. **Published-version immutability at the data layer** depends on a PostgreSQL trigger that is not yet written (proposal §14.1). Until then the `QuerySet.update()` gap is documented by the strict xfail.
3. **Append-only `DomainAuditEvent` at the data layer** depends on the infrastructure `REVOKE UPDATE, DELETE` (OD-5, Phase 12). Model and queryset guards are the active protection until then.
4. **Audit payload keys.** Proposal §8 requires an allowlist of redacted-payload keys, but the keys are not defined. Only the 8 KB size limit is enforced.

### Open decisions that affect Phase 4

- Version-archival operation (Review.md §6, item 6). Not yet decided; no test covers it.
- `accounts` is missing from `testpaths` in `backend/app/pyproject.toml`. This is a pre-existing gap and needs a separate owner decision.

## Bookkeeping

- Migrations created in Phase 4: `agents/0001_initial`, `agents/0002_agentversion`, `agents/0003_agent_active_version`, `audit/0003_domainauditevent`.
- Task status: `docs/engineering/task-status.md`.
- Not yet committed or pushed. Branch `Phase-04`; never commit to `main`.
