# Phase 3 — Multi-tenancy and RBAC — Approved records

Approved implementation records for Phase 3. Task definitions live in
`PHASE-03.md`; task status lives in `docs/engineering/task-status.md`. Proposals
are removed from `docs/engineering/proposals/` once their record lands here.

## Task 3.01 — Organisation model

**Approved record** (proposal removed after completion; decisions D1–D8 approved
as recommended on 2026-12-08).

- App `organisations`, model `Organisation`. The Organisation is the tenant root;
  later tenant-owned records carry an `organisation` foreign key (D1). This
  resolves the ERD's `Tenant` naming against the approved Phase 1 app map
  (`PHASE-01.md`, Task 1.06) and roadmap Task 3.01 in favour of `organisations`.
- Integer `BigAutoField` primary key (never exposed) plus a unique, non-editable
  UUID `public_id`, mirroring `user.User` (D2).
- `name`: required `CharField(255)`, not globally unique — two SMEs may share a
  display name (D3).
- `slug`: `SlugField(64)`, unique case-insensitively via
  `UniqueConstraint(Lower("slug"), name="organisation_slug_ci_unique")`. No
  redundant field-level `unique=True` (D4).
- `status`: `TextChoices` `active` / `suspended` / `closed`, default `active`,
  with `CheckConstraint(name="organisation_status_valid")`. Closure is a status
  transition, not a row deletion (D5). The check condition uses the literal value
  list (see Amendment 1).
- Inherits `core.BaseModel` (created_at / updated_at); not `SoftDeleteModel` (D6).
- `created_by`: nullable FK to `AUTH_USER_MODEL`, `on_delete=SET_NULL`,
  `related_name="organisations_created"` — provenance only, not the authority for
  ownership. Protected ownership (`OrganisationOwnership`) depends on membership
  and is deferred to Tasks 3.02 and 3.12 (ERD section 16). No `owner` field (D7).
- No subscription/plan relationship in the MVP; billing is modelled separately if
  scoped (D8).
- Index `organisation_status_idx` on `status`; `Meta.ordering = ["name"]`.

**Files:** `organisations/__init__.py`, `apps.py` (`OrganisationsConfig`),
`models.py`, `migrations/0001_initial.py`; `"organisations"` added to
`INSTALLED_APPS` (`app_settings/settings/base.py`) and to `testpaths`
(`pyproject.toml`). Tenant-aware managers/querysets are deferred to Task 3.09.

**Amendment 1 (post-incorporation fix):** the first green run failed with
`NameError: name 'Status' is not defined` — `Meta.constraints` referenced
`Status.values`, but a `Meta` class body does not see names from the enclosing
`Organisation` body. Fixed by using the literal list
`["active", "suspended", "closed"]` in the check constraint condition, matching
the migration. `Status` remains nested so later code can use
`Organisation.Status.ACTIVE`.

**Foundation-test updates:** registering the app required adding `organisations`
to `INSTALLED_PROJECT_APPS` in `core/tests/test_app_structure.py` and removing it
from the not-yet-started guard in
`core/tests/test_project_bootstrap.py::test_no_business_app_is_registered_in_phase_1`
— the same carve-out pattern used for the Phase 2 apps `accounts` and `audit`.

**Tests:** `organisations/tests/test_organisation_model.py` (19 cases). Initial
RED: `ModuleNotFoundError: No module named 'organisations.models'`. Final GREEN:
full suite 491 passed, coverage 100%. `ruff check` and `ruff format --check` pass.

**Sources consulted:** AmosDrf (`amos-drf-model-patterns`, `-workflow-tdd`,
`-rbac-org-scoping`, `-testing`, `-test-matrix`, `-never`) and Context7 for
Django 5.2 (`CheckConstraint(condition=…)`, functional `UniqueConstraint`). The
approved SharpPace RBAC architecture (catalogue + roles + grants + scopes +
separate ownership) was kept over Amos's simpler single-role pattern.

**Status:** Completed 2026-12-08.

## Task 3.02 — Organisation membership

**Approved record** (proposal removed after completion; decisions M1–M11 approved
as recommended on 2026-12-08).

- Model `OrganisationMembership` in app `organisations` (M1). The durable join
  between a global `user.User` and an `Organisation` (the tenant). The ERD's
  `TenantMembership`.
- Integer `BigAutoField` pk plus unique, non-editable UUID `public_id` (M2).
- `organisation`: required FK, `on_delete=CASCADE`, `related_name="memberships"`
  (M3). The tenant is closed by status, so cascade fires only on an exceptional
  hard delete.
- `user`: required FK to `AUTH_USER_MODEL`, `on_delete=PROTECT`,
  `related_name="organisation_memberships"` (M4). Offboarding revokes the
  membership; it never deletes the global user.
- `status`: `TextChoices` `active` / `suspended` / `revoked` / `expired`, default
  `active`, with `CheckConstraint(name="organisation_membership_status_valid")`
  (M5). The pre-acceptance `invited` state lives in `TenantInvitation` (3.03).
- `joined_at`: nullable `DateTimeField`, set by the creation/acceptance flow, not
  `auto_now_add` (M6).
- `authorization_version`: `PositiveIntegerField`, default 1, for cache and
  session invalidation (M7).
- No `role` and no invitation field on the membership (M8). Role assignment is
  `MembershipRole` (3.06).
- Inherits `core.BaseModel`; not `SoftDeleteModel` (M9).
- Uniqueness: `UniqueConstraint(fields=["organisation", "user"],
  name="organisation_membership_unique")` (M10). History is kept by status.
- Index `org_membership_org_status_idx` on `(organisation, status)`;
  `Meta.ordering = ["-created_at"]`.
- M11: the ERD's composite `(tenant_id, id)` FK pattern is realised at the
  queryset layer (3.09), not as native composite FKs at this task.

**Files:** `organisations/models.py` (adds `OrganisationMembership`),
`organisations/migrations/0002_organisationmembership.py`. No settings,
`pyproject.toml`, or foundation-test change.

**Amendment 1 (formatting, owner-applied):** `ruff format --check` flagged the
`CheckConstraint` condition in `0002_organisationmembership.py` as wrapped
across lines. Owner collapsed it to one line. Behaviour is unchanged.

**Tests:** `organisations/tests/test_organisation_membership.py` (23 cases). Initial
RED: `ImportError: cannot import name 'OrganisationMembership'`. Final GREEN:
full suite 514 passed, coverage 100%. `ruff check` and `ruff format --check`
pass.

**Sources consulted:** AmosDrf (`amos-drf-model-patterns`,
`amos-drf-rbac-org-scoping`, `amos-drf-test-matrix`, `amos-drf-never`) and
Context7 for Django 5.2 (`UniqueConstraint(fields=…)`,
`CheckConstraint(condition=…)`). The approved SharpPace RBAC architecture was kept
over Amos's single-role `Member.role` pattern.

**Status:** Completed 2026-12-08.

## Task 3.03 — Organisation invitations

**Approved record** (proposal removed after completion; invitation model and
services incorporated by the project owner from the consolidated Phase 3 proposal,
`phase_3_consolidated_proposal_revised.md`, Task 3.03).

- Model `OrganisationInvitation` in app `organisations` (I1–I12). Stores only a
  SHA-256 hex digest of the raw token (`token_hash`, unique). The raw token is
  returned once at creation and is never stored or logged.
- Integer `BigAutoField` pk plus unique, non-editable UUID `public_id`.
- `organisation`: FK `CASCADE`, `related_name="invitations"`. `inviter`: FK
  `PROTECT`, `related_name="organisation_invitations_sent"`.
- `invited_email`: `EmailField(max_length=254)`, case-insensitive uniqueness among
  pending invitations via `UniqueConstraint(Lower("invited_email"), "organisation",
  condition=Q(status="pending"))`.
- `status`: `pending` / `accepted` / `revoked` / `expired`, default `pending`, with
  `CheckConstraint(name="organisation_invitation_status_valid")`. `expires_at`
  required; `accepted_at` and `revoked_at` nullable.
- Services (`organisations/services.py`, new): `create_invitation`,
  `accept_invitation` (row locked with `select_for_update`), `revoke_invitation`
  (atomic, row locked against a concurrent accept), `expire_stale_invitations`.
  No permission gate yet: `members.invite` is enforced in Task 3.11.
- Migration `organisations/migrations/0003_organisationinvitation.py`.

**Test correction (test-side, owner-visible):** the first GREEN run had one failing
case, `test_invited_email_is_bounded_email_field`. It asserted
`field.get_internal_type() == "EmailField"`. Django's `EmailField` inherits
`CharField` and reports `"CharField"` at the database level, so the assertion was
wrong and the model was correct. The case now asserts
`isinstance(field, models.EmailField)` and `max_length == 254`. The validator and
length bound are still checked; no security check was weakened.

**Tests:** `organisations/tests/test_organisation_invitation_model.py` (24) and
`organisations/tests/test_organisation_invitation_services.py` (27). Initial RED:
collection errors (`cannot import name 'OrganisationInvitation'`,
`No module named 'organisations.services'`). Final GREEN: the two files 51 passed;
full suite 565 passed, coverage 100%. `ruff check` and `ruff format --check` pass.

**Sources consulted:** AmosDrf and Context7 (Django 5.2 `EmailField`
`get_internal_type`, verified against the installed Django source) recorded in the
consolidated proposal.

**Status:** Completed 2026-12-08.
