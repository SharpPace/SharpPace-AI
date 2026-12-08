# Phase 3 — Multi-tenancy and RBAC — Consolidated Proposal (Tasks 3.03–3.14)

**Status:** Revised — ready for project-owner approval.
**Scope:** Every remaining Phase 3 task in one document, at the project owner's
request ("one full proposal so I review it at once"). Tasks 3.01 (Organisation
model) and 3.02 (Organisation membership) are already completed; their approved
records are in `phase-03-spec.md` and are not repeated here.
**Author process note:** This document front-loads the *design and application
code* for the whole phase. The mandatory TDD loop is preserved at *incorporation*
time: each task still goes RED → owner incorporates → GREEN → §9 bookkeeping,
one task at a time, in task order. Task 3.03's RED tests already exist and fail as
expected; the per-task "Tests" sections below give the test files and case lists
to be written before each task's code is incorporated.

---

## 0. How to read this document

- **Section A** — phase-wide architecture decisions (`PW1`–`PW10`). These bind
  every task below; read them first.
- **Section B** — consolidated settings / structure / foundation-test changes.
- **Section C** — one subsection per task (3.03 … 3.14): context, decisions,
  full files (no placeholders, no ellipses), migration, database impact,
  security impact, and a test-mapping table.
- **Section D** — the consolidated "Sources consulted" table for the whole phase
  (§8a).

Every decision has an ID so you can approve/amend precisely, e.g. "approve all
except P4".

---

## Section A — Phase-wide architecture decisions

### PW1 — App boundaries follow the approved 1.06 map, not the ERD's app list

The logical ERD (`database-erd-logical.md` §10) sketches apps `tenants`,
`authorization`, `teams`, etc. The **approved** Phase 1 app map (`PHASE-01.md`
Task 1.06, decisions O1–O4) is the source of truth and names only these Phase 3
apps:

- **`organisations`** (exists): *"Tenants and memberships; the tenant key for all
  business data."* → `Organisation`, `OrganisationMembership` (done),
  `OrganisationInvitation` (3.03), `OrganisationOwnership` (3.12). Plus the
  invitation/ownership **services**, the **tenant-resolution** middleware (3.10),
  and the member/invitation/organisation-selection/capabilities **APIs** (3.14).
- **`permissions`** (created in 3.04, per O3): *"Roles and permission classes
  (one per rule)."* → the permission **catalogue** (`PermissionDefinition`,
  3.04), **roles** (`TenantRole`, `RolePermissionGrant`, 3.05), **assignments**
  (`MembershipRole`, `TenantGroup`, `GroupMembership`, `GroupRole`, 3.06), the
  **authorization service** and **scope resolver** (3.07, 3.11), and the
  **platform-admin** helpers (3.08).

The ERD's `teams`/`TenantTeam`/`TeamMembership` are **deferred** to the phase that
first owns a team-assignable resource (conversations, Phase 9). The `team`
*scope value* is still defined in 3.07; only its queryset resolver is deferred.

### PW2 — The dependency rule is absolute; cross-tenant/RBAC wiring goes through `core`/`user`

`PHASE-01.md` §1.06 states: *"apps depend on `core` and `user` only. Domain apps
do not import each other's models."* `core/tests/test_app_structure.py
::test_no_domain_app_imports_another_domain_apps_models` enforces this with an AST
scan that flags **any** `from <other-domain-app> …` import inside a domain-app
file. `organisations`, `permissions`, and `audit` are all domain apps.

Consequences, honoured throughout this proposal:

1. **Cross-app foreign keys use string references** (`"organisations.Organisation"`),
   never an imported class.
2. **The central authorization service lives in `permissions`** and never imports
   `organisations`. It receives `membership`, `organisation`, and `obj` as
   **parameters** and reads their attributes (`membership.status`,
   `membership.organisation_id`, `obj.organisation_id`) without importing their
   classes.
3. **The tenant resolver lives in `organisations`** (it queries
   `OrganisationMembership`, its own model) and attaches `request.organisation`
   and `request.membership`.
4. **The DRF permission classes and the `core.authorization` facade live in
   `core`** (non-domain, not scanned). All domain imports inside `core` are
   **lazy** (local to each function call), so `core` has zero load-time
   dependency on any domain app. Feature views and services in `organisations`
   call `core.permissions` / `core.authorization` — never `permissions` directly.
5. **Audit writes route through `core.audit`** (non-domain, lazy import of
   `audit`). Domain services call `core.audit.record_authorization_event`.

### PW3 — Keep the approved richer RBAC over Amos's single-role pattern

We keep the approved SharpPace architecture (`rbac-design.md`,
`database-erd-logical.md`): platform **permission catalogue** + tenant-owned
**roles** + **grants** + **scopes** + direct/group **assignments** + separate
**ownership**. We adopt Amos only for *shape* details: 404-not-403 for
foreign-tenant objects, thin permission classes, organisation set server-side,
and tenant-checked lookups.

### PW4 — Services are module-level functions, matching the project

We keep the project's established style (`user/services.py`,
`accounts/services.py`): **module-level functions** raising `DomainError`
subclasses, rather than Amos's `FeatureService.run()` class pattern.

### PW5 — Model conventions carry over from 3.01/3.02

Every new model: integer `BigAutoField` pk (never exposed) + unique non-editable
UUID `public_id`; inherits `core.models.BaseModel` (`created_at`/`updated_at`);
`status` as `TextChoices` with a `CheckConstraint` whose condition uses a
**literal value list**; `UniqueConstraint` for uniqueness (with `Lower(...)` for
case-insensitive keys/names); `on_delete` chosen per relation (`CASCADE` for
tenant children, `PROTECT` for identity/audit/catalogue references, `SET_NULL`
for provenance). Every multi-FK tenant model enforces same-organisation
consistency in both `clean()` and its mutating services.

### PW6 — Allow-only grants; scope union never widens; active org & active permission required

MVP uses **allow-only** grants (no deny rules). A permission is held if at least
one active role grants an **active** `PermissionDefinition` to an **active**
membership in an **active** organisation. When the same permission is granted at
multiple scopes, the effective record set is the **union** of those scopes'
record sets (`OR` of scope filters) — never silently widened to `tenant`. A
revoked/suspended/expired membership, or a suspended/closed organisation,
contributes **no** grants.

### PW7 — Tenant resolution, SessionAuthentication, and API response format

- **Tenant selector:** Resolved from the `X-Organisation-ID` request header (the
  organisation's `public_id`), falling back to `active_organisation_id` stored in
  the session by `POST /api/v1/organisations/select/` (3.14). The selector is
  only a hint: the resolver verifies an **active** `OrganisationMembership` in an
  **active** `Organisation` before attaching `request.organisation` and
  `request.membership`; otherwise both are `None`.
- **Authentication:** All Phase 3 endpoints use `SessionAuthentication` + CSRF
  (`@csrf_protect` on mutations), matching the Phase 2 SPA/session cookie flow
  (where the frontend sends credentials and `X-CSRFToken`).
- **Response format:** Phase 3 stays consistent with Phase 2: plain DRF JSON for
  success responses and `{"detail", "code"}` from `core.exceptions` for errors.
  If a wrapper envelope is ever desired, it must be decided before Phase 4 CRUD
  endpoints begin so serializers and frontend clients do not need retrofitting.

### PW8 — Capability caching via `authorization_version`, no premature Redis

`OrganisationMembership.authorization_version` (added in 3.02) is the cache key
component (`rbac-design.md` §12). Phase 3 computes effective permissions per
request from PostgreSQL without Redis (Redis is Phase 11). Every mutating
authorization service (direct role assign/revoke, group membership/role changes,
membership suspend/revoke, ownership transfer) increments
`authorization_version` on affected memberships.

### PW9 — Authorization audit coverage includes invitations, roles, groups, membership, and ownership

`AuthorizationAuditEvent` (model in `audit`, no secret fields) is added in 3.06
and written via `core.audit.record_authorization_event` by all high-impact
mutations:
- Role assign/revoke and group membership/role changes (3.06)
- Membership suspend/revoke and ownership transfer (3.12)
- Invitation creation, acceptance, and revocation (wired in 3.06+ once
  `core.audit` exists; never logs raw tokens)

Append-only DB enforcement and the full event taxonomy remain a later task.

### PW10 — Explicit role delegation & service-layer authorization matrix

No undocumented bypasses. Every sensitive service enforces authorization
server-side (defence in depth, so internal callers cannot bypass API views):

| Actor | Can assign / revoke roles? | Target role constraint |
|---|---|---|
| **Protected Owner** (`OrganisationOwnership` active) | Yes (explicit `actor_is_owner=True` verified from `OrganisationOwnership`) | Any active role in the organisation, including `owner` and `administrator`. |
| **Delegated Admin** (holds `roles.assign`, not an owner) | Yes | Only active roles whose granted permissions are a **subset** of `delegable_permission_keys(actor)` (cannot grant `roles.assign`, `permissions.assign`, `billing.view`, `billing.manage`, or any key the actor does not hold). |
| **Any other member** (lacks `roles.assign`) | No (`DomainPermissionError`) | N/A |

- **Non-delegable permissions** (`roles.assign`, `permissions.assign`,
  `billing.view`, `billing.manage`) can never be delegated by a non-owner.
- **Service-layer permission checks** (wired once the engine lands in 3.11):
  `create_invitation` / `revoke_invitation` require `members.invite`;
  `suspend_membership` requires `members.suspend`; `revoke_membership` requires
  `members.remove`; `transfer_ownership` requires `actor` to be an active
  protected owner.

---

## Section B — Consolidated settings, structure and foundation-test changes

**`backend/app/app_settings/settings/base.py`**

- `INSTALLED_APPS`: add `"permissions"` (3.04), after `"organisations"`.
- `MIDDLEWARE`: add `"organisations.middleware.TenantResolutionMiddleware"` (3.10)
  immediately **after** `"user.middleware.SessionAbsoluteLifetimeMiddleware"`.

**`backend/app/core/tests/test_app_structure.py`** (test file)

- `INSTALLED_PROJECT_APPS`: add `"permissions"` (3.04).

**`backend/app/core/tests/test_project_bootstrap.py`** (test file)

- Add `"permissions"` to the Phase-1 guard carve-out set (same pattern as
  `"organisations"`).

---

## Section C — Tasks

## Task 3.03 — Organisation invitations

**Roadmap scope:** invitation token, invited email, inviter, target
organisation, expiry, acceptance, revocation, duplicate invitations.

**RED state (already established):** `test_organisation_invitation_model.py` and
`test_organisation_invitation_services.py` exist and fail at collection.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| I1 | `OrganisationInvitation` in app `organisations` (ERD `TenantInvitation`). | PW1. |
| I2 | `BigAutoField` pk + unique non-editable UUID `public_id`. | PW5. |
| I3 | `organisation` FK → `Organisation`, `on_delete=CASCADE`, `related_name="invitations"`. | Tenant child (PW5). |
| I4 | `invited_email`: `EmailField(254)`, normalised (strip+lower) on every save via `user.models.normalize_email`. | Matches `User` normalisation. |
| I5 | `inviter` FK → `AUTH_USER_MODEL`, `on_delete=PROTECT`, `related_name="organisation_invitations_sent"`, required. | Accountability. |
| I6 | `token_hash`: `CharField(64)`, unique; stores only the SHA-256 hex of a single-use token; raw token returned once and never stored or logged. | ERD §5; Rec #6. |
| I7 | `expires_at`: required `DateTimeField`. | Expiry is mandatory. |
| I8 | `status`: `TextChoices` pending/accepted/revoked/expired, default pending, with `CheckConstraint("organisation_invitation_status_valid")`. | Single-use lifecycle (PW5). |
| I9 | `accepted_at`/`revoked_at`: nullable timestamps. Actor identity is recorded via `AuthorizationAuditEvent` once `core.audit` lands in 3.06 (PW9). | PW9. |
| I10 | Inherits `BaseModel`; not `SoftDeleteModel`. | PW5. |
| I11 | Partial uniqueness: `UniqueConstraint(Lower("invited_email"), "organisation", condition=Q(status="pending"), name="organisation_invitation_pending_unique")`. | One pending invite per (org, email). |
| I12 | Index `org_invitation_org_status_idx` on `(organisation, status)`. | Tenant-scoped lookups. |
| S1 | `create_invitation(*, organisation, inviter, email, now=None) -> (invitation, raw_token)`. | Service contract. |
| S2 | Baseline in 3.03: requires inviter's active membership and active organisation. In 3.11, `members.invite` permission check is added to `create_invitation` and `revoke_invitation` (PW10). | Defence in depth (Rec #4). |
| S3 | `INVITATION_TTL = timedelta(days=7)`. | Test S3. |
| S4 | Duplicates refused (active member → conflict; pending duplicate case-insensitively → conflict), never refreshed. Email is normalised before validation. | ERD §4; test S4. |
| S5 | `accept_invitation(*, raw_token, user, now=None)` locks the row (`select_for_update`) and checks token→pending→expiry→email→org-active→membership in that order. | Single-use, race-safe, fail-closed. |
| S6 | `revoke_invitation(*, invitation, actor, now=None)` locks the invitation row inside `transaction.atomic()` with `select_for_update()` so a concurrent accept+revoke cannot overwrite an accepted row. | Concurrency safety. |
| S7 | `expire_stale_invitations(*, now=None) -> int`: marks past-due pending as expired with `updated_at=now`, returns count. | Test S7. |
| S8 | All failures are `DomainError` subclasses with safe messages. | Security. |

### Files

**`backend/app/organisations/models.py`** — full file (adds
`OrganisationInvitation`; `Organisation` and `OrganisationMembership` unchanged
from 3.01/3.02).

```python
"""Organisation, membership and invitation models (Tasks 3.01, 3.02, 3.03)."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import CheckConstraint, Q, UniqueConstraint
from django.db.models.functions import Lower

from core.models import BaseModel
from user.models import normalize_email


class Organisation(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        CLOSED = "closed", "Closed"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=64)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="organisations_created",
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(Lower("slug"), name="organisation_slug_ci_unique"),
            CheckConstraint(
                condition=Q(status__in=["active", "suspended", "closed"]),
                name="organisation_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["status"], name="organisation_status_idx"),
        ]

    def __str__(self):
        return self.name


class OrganisationMembership(BaseModel):
    """A user's durable membership in one organisation (the tenant)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    # Supports `own` scope on member list queries (Task 3.07/3.14).
    SCOPE_OWN_FIELD = "pk"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    joined_at = models.DateTimeField(null=True, blank=True)
    authorization_version = models.PositiveIntegerField(default=1)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organisation_memberships",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "user"],
                name="organisation_membership_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "suspended", "revoked", "expired"]),
                name="organisation_membership_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "status"],
                name="org_membership_org_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} in {self.organisation}"

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE


class OrganisationInvitation(BaseModel):
    """A pending invitation for one email address to join one organisation.

    Stores only the SHA-256 digest of a single-use token; the raw token is
    returned once by the service and never persisted or logged.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REVOKED = "revoked", "Revoked"
        EXPIRED = "expired", "Expired"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    invited_email = models.EmailField(max_length=254)
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.CASCADE,
        related_name="invitations",
    )
    inviter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="organisation_invitations_sent",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                Lower("invited_email"),
                "organisation",
                condition=Q(status="pending"),
                name="organisation_invitation_pending_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["pending", "accepted", "revoked", "expired"]),
                name="organisation_invitation_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "status"],
                name="org_invitation_org_status_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        self.invited_email = normalize_email(self.invited_email)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.invited_email} to {self.organisation}"
```

**`backend/app/organisations/services.py`** — new file (3.03 slice; 3.06 adds
invitation audit writes, 3.11 adds `members.invite` service check, 3.12 appends
ownership/offboarding).

```python
"""Organisation services (Task 3.03 onward).

Module-level functions raising core.exceptions.DomainError subclasses (PW4).
Imports only organisations, core, and user (PW2).
"""

import hashlib
import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.exceptions import (
    DomainConflictError,
    DomainPermissionError,
    DomainValidationError,
)
from organisations.models import (
    Organisation,
    OrganisationInvitation,
    OrganisationMembership,
)
from user.models import normalize_email

INVITATION_TTL = timedelta(days=7)
_TOKEN_BYTES = 32


def _digest(raw_token):
    """Return the SHA-256 hex digest of a raw token. Never store the raw token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _active_membership(organisation, user):
    """Return the user's active membership in the organisation, or None."""
    return (
        OrganisationMembership.objects.filter(
            organisation=organisation,
            user=user,
            status=OrganisationMembership.Status.ACTIVE,
        )
        .select_related("organisation")
        .first()
    )


def create_invitation(*, organisation, inviter, email, now=None):
    """Create a pending invitation and return (invitation, raw_token) (S1–S4)."""
    now = now or timezone.now()

    actor_membership = _active_membership(organisation, inviter)
    if actor_membership is None:
        raise DomainPermissionError("You cannot invite members to this organisation.")
    if organisation.status != Organisation.Status.ACTIVE:
        raise DomainValidationError("This organisation is not active.")

    email = normalize_email(email or "")
    try:
        validate_email(email)
    except DjangoValidationError:
        raise DomainValidationError("Enter a valid email address.") from None

    already_member = OrganisationMembership.objects.filter(
        organisation=organisation,
        user__email__iexact=email,
        status=OrganisationMembership.Status.ACTIVE,
    ).exists()
    if already_member:
        raise DomainConflictError("That person is already a member of this organisation.")

    pending_exists = OrganisationInvitation.objects.filter(
        organisation=organisation,
        invited_email__iexact=email,
        status=OrganisationInvitation.Status.PENDING,
    ).exists()
    if pending_exists:
        raise DomainConflictError("An invitation for that email is already pending.")

    raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
    try:
        with transaction.atomic():
            invitation = OrganisationInvitation.objects.create(
                organisation=organisation,
                inviter=inviter,
                invited_email=email,
                token_hash=_digest(raw_token),
                status=OrganisationInvitation.Status.PENDING,
                expires_at=now + INVITATION_TTL,
            )
    except IntegrityError:
        raise DomainConflictError("An invitation for that email is already pending.") from None
    return invitation, raw_token


def accept_invitation(*, raw_token, user, now=None):
    """Accept an invitation and return the new active membership (S5)."""
    now = now or timezone.now()
    digest = _digest(raw_token)

    with transaction.atomic():
        invitation = (
            OrganisationInvitation.objects.select_for_update()
            .select_related("organisation")
            .filter(token_hash=digest)
            .first()
        )
        if invitation is None:
            raise DomainValidationError("This invitation link is invalid.")
        if invitation.status != OrganisationInvitation.Status.PENDING:
            raise DomainConflictError("This invitation can no longer be used.")
        if invitation.expires_at <= now:
            raise DomainValidationError("This invitation has expired.")
        if normalize_email(user.email) != invitation.invited_email:
            raise DomainPermissionError("This invitation was issued to a different account.")
        if invitation.organisation.status != Organisation.Status.ACTIVE:
            raise DomainValidationError("This organisation is not active.")

        existing = OrganisationMembership.objects.filter(
            organisation=invitation.organisation, user=user
        ).first()
        if existing is not None:
            if existing.status == OrganisationMembership.Status.ACTIVE:
                raise DomainConflictError("You are already a member of this organisation.")
            raise DomainConflictError(
                "A previous membership exists and cannot be reactivated here."
            )

        membership = OrganisationMembership.objects.create(
            organisation=invitation.organisation,
            user=user,
            status=OrganisationMembership.Status.ACTIVE,
            joined_at=now,
        )
        invitation.status = OrganisationInvitation.Status.ACCEPTED
        invitation.accepted_at = now
        invitation.save(update_fields=["status", "accepted_at", "updated_at"])
    return membership


@transaction.atomic
def revoke_invitation(*, invitation, actor, now=None):
    """Revoke a pending invitation (S6), locked against concurrent acceptance."""
    now = now or timezone.now()
    actor_membership = _active_membership(invitation.organisation, actor)
    if actor_membership is None:
        raise DomainPermissionError("You cannot manage invitations for this organisation.")

    locked = (
        OrganisationInvitation.objects.select_for_update()
        .filter(pk=invitation.pk, organisation=invitation.organisation)
        .first()
    )
    if locked is None or locked.status != OrganisationInvitation.Status.PENDING:
        raise DomainConflictError("Only a pending invitation can be revoked.")
    locked.status = OrganisationInvitation.Status.REVOKED
    locked.revoked_at = now
    locked.save(update_fields=["status", "revoked_at", "updated_at"])
    # Keep the caller's in-memory instance in sync.
    invitation.status = locked.status
    invitation.revoked_at = locked.revoked_at


def expire_stale_invitations(*, now=None):
    """Mark every past-due pending invitation expired and return the count (S7)."""
    now = now or timezone.now()
    return OrganisationInvitation.objects.filter(
        status=OrganisationInvitation.Status.PENDING,
        expires_at__lte=now,
    ).update(status=OrganisationInvitation.Status.EXPIRED, updated_at=now)
```

**`backend/app/organisations/migrations/0003_organisationinvitation.py`**

```python
import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("organisations", "0002_organisationmembership"),
    ]

    operations = [
        migrations.CreateModel(
            name="OrganisationInvitation",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("invited_email", models.EmailField(max_length=254)),
                ("token_hash", models.CharField(max_length=64, unique=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending"),
                            ("accepted", "Accepted"),
                            ("revoked", "Revoked"),
                            ("expired", "Expired"),
                        ],
                        default="pending",
                        max_length=16,
                    ),
                ),
                ("expires_at", models.DateTimeField()),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("revoked_at", models.DateTimeField(blank=True, null=True)),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="invitations",
                        to="organisations.organisation",
                    ),
                ),
                (
                    "inviter",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="organisation_invitations_sent",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="organisationinvitation",
            constraint=models.UniqueConstraint(
                Lower("invited_email"),
                "organisation",
                condition=models.Q(status="pending"),
                name="organisation_invitation_pending_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="organisationinvitation",
            constraint=models.CheckConstraint(
                condition=models.Q(status__in=["pending", "accepted", "revoked", "expired"]),
                name="organisation_invitation_status_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="organisationinvitation",
            index=models.Index(
                fields=["organisation", "status"],
                name="org_invitation_org_status_idx",
            ),
        ),
    ]
```

### Database & security impact

One new table `organisations_organisationinvitation` with partial unique index,
status CHECK, unique `token_hash`, unique `public_id`, and `(organisation,
status)` index. Raw tokens are never stored; both `accept_invitation` and
`revoke_invitation` use `select_for_update()` inside `transaction.atomic()`.

### Tests (exist — RED now)

| File | Cases | Maps to |
|---|---|---|
| `organisations/tests/test_organisation_invitation_model.py` | 24 (config + behaviour) | I1–I12 |
| `organisations/tests/test_organisation_invitation_services.py` | 27 (create/accept/revoke/expire) | S1–S8 |

---

## Task 3.04 — Permission catalogue

**Roadmap scope:** permission identifier, description, application module,
action, resource, platform/tenant scope. Creates the `permissions` app.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| P1 | New app `permissions`; first model `PermissionDefinition`. | PW1/O3. |
| P2 | `PermissionDefinition` is **platform-managed and global** (no `organisation` FK). | rbac-design §9. |
| P3 | Fields: `public_id`, `permission_key` (`CharField(100)`, unique), `resource` (`CharField(50)`), `action` (`CharField(50)`), `description` (`CharField(255)`, blank), `risk_level` (low/medium/high, CHECK), `is_sensitive`, `is_delegable`, `is_active`; inherits `BaseModel`. | ERD + rbac-design §3.1. |
| P4 | Keys are `<resource>.<action>`; `resource`/`action` derived by splitting on the first `.`. `knowledge.source.create` normalised to `knowledge.source_create`. | Single parseable key form. |
| P5 | Canonical catalogue lives in `permissions/catalogue.py` (44 keys). Migration `0002_seed_permission_catalogue.py` seeds from an **immutable snapshot** of those 44 keys so future Phase 4+ catalogue additions never cause historical migration drift. | Prevents migration drift across environments. |
| P6 | `is_delegable=False` for `permissions.assign`, `roles.assign`, `billing.view`, `billing.manage`; `True` otherwise. `DELEGABLE_KEYS` is derived directly from `PERMISSION_CATALOGUE`. | Single source of truth (PW10). |
| P7 | No arbitrary string permissions: `require_permission()` validates `permission_key in PERMISSION_KEYS` at class-definition time (fails fast on typos). | Roadmap requirement. |

### Files

**`backend/app/permissions/__init__.py`** — empty.

**`backend/app/permissions/apps.py`**

```python
from django.apps import AppConfig


class PermissionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "permissions"
```

**`backend/app/permissions/catalogue.py`**

```python
"""The platform permission catalogue (Task 3.04).

Single source of truth for every permission key the application understands (44 keys).
"""

_NON_DELEGABLE = frozenset(
    {
        "permissions.assign",
        "roles.assign",
        "billing.view",
        "billing.manage",
    }
)

_HIGH_RISK = frozenset(
    {
        "members.remove",
        "roles.assign",
        "permissions.assign",
        "integrations.connect",
        "integrations.disconnect",
        "billing.manage",
    }
)

_MEDIUM_RISK = frozenset(
    {
        "members.invite",
        "members.suspend",
        "groups.archive",
        "roles.archive",
        "agents.publish",
        "knowledge.archive",
        "conversations.export",
        "integrations.update",
        "analytics.export",
        "billing.view",
        "audit.view",
    }
)

_KEYS = [
    ("dashboard.view", "View the organisation dashboard."),
    ("members.view", "View organisation members."),
    ("members.invite", "Invite new members."),
    ("members.update", "Update a member's profile within the organisation."),
    ("members.suspend", "Suspend a member."),
    ("members.remove", "Remove (revoke) a member."),
    ("groups.view", "View authorization groups."),
    ("groups.create", "Create an authorization group."),
    ("groups.update", "Update an authorization group."),
    ("groups.archive", "Archive an authorization group."),
    ("roles.view", "View roles."),
    ("roles.create", "Create a role."),
    ("roles.update", "Update a role."),
    ("roles.archive", "Archive a role."),
    ("roles.assign", "Assign a role to a member or group."),
    ("permissions.view", "View the permission catalogue and grants."),
    ("permissions.assign", "Grant or revoke a permission on a role."),
    ("agents.view", "View agents."),
    ("agents.create", "Create an agent."),
    ("agents.configure", "Configure an agent."),
    ("agents.publish", "Publish or activate an agent version."),
    ("agents.pause", "Pause an agent."),
    ("knowledge.view", "View knowledge sources and documents."),
    ("knowledge.source_create", "Register a knowledge source."),
    ("knowledge.ingest", "Trigger knowledge ingestion."),
    ("knowledge.update", "Update a knowledge source."),
    ("knowledge.archive", "Archive a knowledge source."),
    ("conversations.view", "View conversations."),
    ("conversations.reply", "Reply in a conversation."),
    ("conversations.assign", "Assign a conversation."),
    ("conversations.close", "Close a conversation."),
    ("conversations.export", "Export conversations."),
    ("escalations.view", "View escalations."),
    ("escalations.assign", "Assign an escalation."),
    ("escalations.resolve", "Resolve an escalation."),
    ("integrations.view", "View integrations."),
    ("integrations.connect", "Connect an integration."),
    ("integrations.update", "Update an integration."),
    ("integrations.disconnect", "Disconnect an integration."),
    ("analytics.view", "View analytics."),
    ("analytics.export", "Export analytics."),
    ("audit.view", "View the authorization audit trail."),
    ("billing.view", "View billing information."),
    ("billing.manage", "Manage billing and subscription."),
]


def _risk(key):
    if key in _HIGH_RISK:
        return "high"
    if key in _MEDIUM_RISK:
        return "medium"
    return "low"


def _entry(key, description):
    resource, action = key.split(".", 1)
    risk = _risk(key)
    return {
        "permission_key": key,
        "resource": resource,
        "action": action,
        "description": description,
        "risk_level": risk,
        "is_sensitive": risk != "low",
        "is_delegable": key not in _NON_DELEGABLE,
        "is_active": True,
    }


PERMISSION_CATALOGUE = [_entry(key, description) for key, description in _KEYS]

PERMISSION_KEYS = frozenset(entry["permission_key"] for entry in PERMISSION_CATALOGUE)

DELEGABLE_KEYS = frozenset(
    entry["permission_key"] for entry in PERMISSION_CATALOGUE if entry["is_delegable"]
)
```

**`backend/app/permissions/scopes.py`**

```python
"""Resource scope values (rbac-design section 4, ERD section 3.3)."""

from django.db import models


class Scope(models.TextChoices):
    TENANT = "tenant", "Tenant"
    TEAM = "team", "Team"
    ASSIGNED = "assigned", "Assigned"
    OWN = "own", "Own"
```

**`backend/app/permissions/models.py`** — 3.04 slice (clean imports; 3.05 and
3.06 append their models and imports).

```python
"""Authorization models (Tasks 3.04–3.06)."""

import uuid

from django.db import models
from django.db.models import CheckConstraint, Q

from core.models import BaseModel


class PermissionDefinition(BaseModel):
    """One platform permission. Global and immutable to tenants (rbac-design 9)."""

    class Risk(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    permission_key = models.CharField(max_length=100, unique=True)
    resource = models.CharField(max_length=50)
    action = models.CharField(max_length=50)
    description = models.CharField(max_length=255, blank=True)
    risk_level = models.CharField(max_length=8, choices=Risk.choices, default=Risk.LOW)
    is_sensitive = models.BooleanField(default=False)
    is_delegable = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["permission_key"]
        constraints = [
            CheckConstraint(
                condition=Q(risk_level__in=["low", "medium", "high"]),
                name="permission_definition_risk_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["resource"], name="permission_resource_idx"),
        ]

    def __str__(self):
        return self.permission_key
```

**`backend/app/permissions/migrations/__init__.py`** — empty.

**`backend/app/permissions/migrations/0001_initial.py`**

```python
import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="PermissionDefinition",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "public_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("permission_key", models.CharField(max_length=100, unique=True)),
                ("resource", models.CharField(max_length=50)),
                ("action", models.CharField(max_length=50)),
                ("description", models.CharField(blank=True, max_length=255)),
                (
                    "risk_level",
                    models.CharField(
                        choices=[("low", "Low"), ("medium", "Medium"), ("high", "High")],
                        default="low",
                        max_length=8,
                    ),
                ),
                ("is_sensitive", models.BooleanField(default=False)),
                ("is_delegable", models.BooleanField(default=True)),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={
                "ordering": ["permission_key"],
            },
        ),
        migrations.AddConstraint(
            model_name="permissiondefinition",
            constraint=models.CheckConstraint(
                condition=models.Q(risk_level__in=["low", "medium", "high"]),
                name="permission_definition_risk_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="permissiondefinition",
            index=models.Index(fields=["resource"], name="permission_resource_idx"),
        ),
    ]
```

**`backend/app/permissions/migrations/0002_seed_permission_catalogue.py`** —
snapshots the initial 44 keys directly inside the migration so future catalogue
changes never cause historical migration drift.

```python
"""Seed the initial 44-key permission catalogue (Task 3.04).

Snapshots the initial key list directly inside the migration so later phases
adding new keys do so in their own migrations without causing drift.
"""

from django.db import migrations

_NON_DELEGABLE = {"permissions.assign", "roles.assign", "billing.view", "billing.manage"}
_HIGH_RISK = {
    "members.remove",
    "roles.assign",
    "permissions.assign",
    "integrations.connect",
    "integrations.disconnect",
    "billing.manage",
}
_MEDIUM_RISK = {
    "members.invite",
    "members.suspend",
    "groups.archive",
    "roles.archive",
    "agents.publish",
    "knowledge.archive",
    "conversations.export",
    "integrations.update",
    "analytics.export",
    "billing.view",
    "audit.view",
}
_INITIAL_KEYS = [
    ("dashboard.view", "View the organisation dashboard."),
    ("members.view", "View organisation members."),
    ("members.invite", "Invite new members."),
    ("members.update", "Update a member's profile within the organisation."),
    ("members.suspend", "Suspend a member."),
    ("members.remove", "Remove (revoke) a member."),
    ("groups.view", "View authorization groups."),
    ("groups.create", "Create an authorization group."),
    ("groups.update", "Update an authorization group."),
    ("groups.archive", "Archive an authorization group."),
    ("roles.view", "View roles."),
    ("roles.create", "Create a role."),
    ("roles.update", "Update a role."),
    ("roles.archive", "Archive a role."),
    ("roles.assign", "Assign a role to a member or group."),
    ("permissions.view", "View the permission catalogue and grants."),
    ("permissions.assign", "Grant or revoke a permission on a role."),
    ("agents.view", "View agents."),
    ("agents.create", "Create an agent."),
    ("agents.configure", "Configure an agent."),
    ("agents.publish", "Publish or activate an agent version."),
    ("agents.pause", "Pause an agent."),
    ("knowledge.view", "View knowledge sources and documents."),
    ("knowledge.source_create", "Register a knowledge source."),
    ("knowledge.ingest", "Trigger knowledge ingestion."),
    ("knowledge.update", "Update a knowledge source."),
    ("knowledge.archive", "Archive a knowledge source."),
    ("conversations.view", "View conversations."),
    ("conversations.reply", "Reply in a conversation."),
    ("conversations.assign", "Assign a conversation."),
    ("conversations.close", "Close a conversation."),
    ("conversations.export", "Export conversations."),
    ("escalations.view", "View escalations."),
    ("escalations.assign", "Assign an escalation."),
    ("escalations.resolve", "Resolve an escalation."),
    ("integrations.view", "View integrations."),
    ("integrations.connect", "Connect an integration."),
    ("integrations.update", "Update an integration."),
    ("integrations.disconnect", "Disconnect an integration."),
    ("analytics.view", "View analytics."),
    ("analytics.export", "Export analytics."),
    ("audit.view", "View the authorization audit trail."),
    ("billing.view", "View billing information."),
    ("billing.manage", "Manage billing and subscription."),
]


def _build_entries():
    entries = []
    for key, description in _INITIAL_KEYS:
        resource, action = key.split(".", 1)
        risk = "high" if key in _HIGH_RISK else ("medium" if key in _MEDIUM_RISK else "low")
        entries.append(
            {
                "permission_key": key,
                "resource": resource,
                "action": action,
                "description": description,
                "risk_level": risk,
                "is_sensitive": risk != "low",
                "is_delegable": key not in _NON_DELEGABLE,
                "is_active": True,
            }
        )
    return entries


def seed(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    existing = set(
        PermissionDefinition.objects.using(db_alias).values_list("permission_key", flat=True)
    )
    to_create = [
        PermissionDefinition(**entry)
        for entry in _build_entries()
        if entry["permission_key"] not in existing
    ]
    PermissionDefinition.objects.using(db_alias).bulk_create(to_create)


def unseed(apps, schema_editor):
    PermissionDefinition = apps.get_model("permissions", "PermissionDefinition")
    db_alias = schema_editor.connection.alias
    keys = [key for key, _ in _INITIAL_KEYS]
    PermissionDefinition.objects.using(db_alias).filter(permission_key__in=keys).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("permissions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
```

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `permissions/tests/test_permission_definition.py` | app_label; pk + public_id; BaseModel; `permission_key` unique; risk CHECK; boolean defaults; `__str__`. | P1–P3 |
| `permissions/tests/test_permission_catalogue.py` | 44 keys; every key is `resource.action`; unique; `DELEGABLE_KEYS` excludes the 4 non-delegable keys; risk levels match. | P4–P7 |
| `permissions/tests/test_permission_seed.py` | migrated DB has all 44 keys matching `PERMISSION_CATALOGUE`. | P5–P7 |

---

## Task 3.05 — Roles

**Roadmap scope:** system roles, tenant-defined roles, role descriptions, role
status, role-permission relationships, role assignment restrictions.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| R1 | `TenantRole` (tenant-owned): `public_id`, `organisation` FK CASCADE, `name`, `role_key` (`SlugField(64)`), `description`, `status` (active/archived, CHECK), `is_system`, `version`; `BaseModel`. | ERD `TENANT_ROLE`. |
| R2 | Case-insensitive unique `(organisation, Lower("role_key"))`. | Consistent with `Organisation.slug` and `TenantGroup.name`. |
| R3 | `RolePermissionGrant`: `public_id`, `organisation` FK CASCADE, `role` FK CASCADE, `permission` FK PROTECT, `data_scope` (`Scope`, default `tenant`, CHECK); `clean()` validates `role.organisation_id == organisation_id`. | Tenant consistency (Rec #2). |
| R4 | Unique `(organisation, role, permission, data_scope)`. | Multiple scopes per permission allowed (PW6). |
| R5 | System role templates in `permissions/roles.py` (`owner`, `administrator`, `manager`, `support_agent`, `analyst`), instantiated per tenant by `instantiate_system_roles(organisation)`. | rbac-design §8. |
| R6 | `DELEGABLE_KEYS` is imported from `permissions.catalogue` (no duplication). `delegable_permission_keys(grantor_membership)` (3.06) returns held ∩ `DELEGABLE_KEYS`. | PW10. |
| R7 | `owner` template grants all 44 keys at `tenant` scope, but owner-only powers come from `OrganisationOwnership` (3.12), not the role. | rbac-design §3.4/§16. |

### Files

**`backend/app/permissions/roles.py`**

```python
"""System role templates (Task 3.05, rbac-design section 8)."""

from permissions.catalogue import PERMISSION_KEYS
from permissions.scopes import Scope

_SUPPORT_GRANTS = {
    "dashboard.view": Scope.TENANT,
    "conversations.view": Scope.ASSIGNED,
    "conversations.reply": Scope.ASSIGNED,
    "conversations.close": Scope.ASSIGNED,
    "escalations.view": Scope.ASSIGNED,
    "escalations.resolve": Scope.ASSIGNED,
    "knowledge.view": Scope.TENANT,
}

_MANAGER_GRANTS = {
    "dashboard.view": Scope.TENANT,
    "members.view": Scope.TENANT,
    "conversations.view": Scope.TENANT,
    "conversations.reply": Scope.TENANT,
    "conversations.assign": Scope.TENANT,
    "conversations.close": Scope.TENANT,
    "escalations.view": Scope.TENANT,
    "escalations.assign": Scope.TENANT,
    "escalations.resolve": Scope.TENANT,
    "knowledge.view": Scope.TENANT,
    "analytics.view": Scope.TENANT,
}

_ANALYST_GRANTS = {
    "dashboard.view": Scope.TENANT,
    "analytics.view": Scope.TENANT,
    "conversations.view": Scope.TENANT,
}

_ADMIN_GRANTS = {
    key: Scope.TENANT for key in PERMISSION_KEYS if not key.startswith("billing.")
}

_OWNER_GRANTS = {key: Scope.TENANT for key in PERMISSION_KEYS}

SYSTEM_ROLE_TEMPLATES = {
    "owner": {
        "name": "Owner",
        "description": "Full tenant administration and billing.",
        "grants": _OWNER_GRANTS,
    },
    "administrator": {
        "name": "Administrator",
        "description": "Delegated tenant administration, excluding billing and ownership.",
        "grants": _ADMIN_GRANTS,
    },
    "manager": {
        "name": "Manager",
        "description": "Team-level operations and reporting.",
        "grants": _MANAGER_GRANTS,
    },
    "support_agent": {
        "name": "Support Agent",
        "description": "Handle assigned conversations and escalations.",
        "grants": _SUPPORT_GRANTS,
    },
    "analyst": {
        "name": "Analyst",
        "description": "Read-only analytics and reporting.",
        "grants": _ANALYST_GRANTS,
    },
}

SYSTEM_ROLE_KEYS = frozenset(SYSTEM_ROLE_TEMPLATES)
```

**`backend/app/permissions/models.py`** — add imports (`ValidationError`,
`UniqueConstraint`, `Lower`, `Scope`) and append `TenantRole` and
`RolePermissionGrant`:

```python
class TenantRole(BaseModel):
    """A tenant-owned role. System roles are template instances (is_system=True)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="roles",
    )
    name = models.CharField(max_length=100)
    role_key = models.SlugField(max_length=64)
    description = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    is_system = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["role_key"]
        constraints = [
            UniqueConstraint(
                Lower("role_key"),
                "organisation",
                name="tenant_role_org_key_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "archived"]),
                name="tenant_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "status"], name="tenant_role_org_status_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.organisation_id})"


class RolePermissionGrant(BaseModel):
    """One (role, permission, scope) grant inside a tenant (allow-only, PW6)."""

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="role_grants",
    )
    role = models.ForeignKey(
        TenantRole,
        on_delete=models.CASCADE,
        related_name="grants",
    )
    permission = models.ForeignKey(
        PermissionDefinition,
        on_delete=models.PROTECT,
        related_name="grants",
    )
    data_scope = models.CharField(max_length=16, choices=Scope.choices, default=Scope.TENANT)

    class Meta:
        ordering = ["role", "permission"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "role", "permission", "data_scope"],
                name="role_permission_grant_unique",
            ),
            CheckConstraint(
                condition=Q(data_scope__in=["tenant", "team", "assigned", "own"]),
                name="role_permission_grant_scope_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "role"], name="role_grant_org_role_idx"),
        ]

    def clean(self):
        if self.role_id and self.organisation_id and self.role.organisation_id != self.organisation_id:
            raise ValidationError("Role must belong to the same organisation as the grant.")

    def __str__(self):
        return f"{self.role_id}:{self.permission_id}:{self.data_scope}"
```

**`backend/app/permissions/services.py`** — 3.05 slice.

```python
"""Authorization services (Tasks 3.05–3.11)."""

from django.db import transaction

from permissions.catalogue import DELEGABLE_KEYS  # noqa: F401
from permissions.models import (
    PermissionDefinition,
    RolePermissionGrant,
    TenantRole,
)
from permissions.roles import SYSTEM_ROLE_TEMPLATES


@transaction.atomic
def instantiate_system_roles(organisation):
    """Create this tenant's system roles from the templates (R5). Idempotent."""
    permissions_by_key = {p.permission_key: p for p in PermissionDefinition.objects.all()}
    existing_keys = set(
        TenantRole.objects.filter(organisation=organisation).values_list("role_key", flat=True)
    )
    roles = []
    for role_key, template in SYSTEM_ROLE_TEMPLATES.items():
        if role_key in existing_keys:
            roles.append(TenantRole.objects.get(organisation=organisation, role_key=role_key))
            continue
        role = TenantRole.objects.create(
            organisation=organisation,
            name=template["name"],
            role_key=role_key,
            description=template["description"],
            is_system=True,
        )
        RolePermissionGrant.objects.bulk_create(
            [
                RolePermissionGrant(
                    organisation=organisation,
                    role=role,
                    permission=permissions_by_key[key],
                    data_scope=scope,
                )
                for key, scope in template["grants"].items()
            ]
        )
        roles.append(role)
    return roles
```

**`backend/app/permissions/migrations/0003_tenantrole_rolepermissiongrant.py`**

```python
import uuid

import django.db.models.deletion
from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    dependencies = [
        ("organisations", "0001_initial"),
        ("permissions", "0002_seed_permission_catalogue"),
    ]

    operations = [
        migrations.CreateModel(
            name="TenantRole",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ("name", models.CharField(max_length=100)),
                ("role_key", models.SlugField(max_length=64)),
                ("description", models.CharField(blank=True, max_length=255)),
                (
                    "status",
                    models.CharField(
                        choices=[("active", "Active"), ("archived", "Archived")],
                        default="active",
                        max_length=16,
                    ),
                ),
                ("is_system", models.BooleanField(default=False)),
                ("version", models.PositiveIntegerField(default=1)),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="roles",
                        to="organisations.organisation",
                    ),
                ),
            ],
            options={"ordering": ["role_key"]},
        ),
        migrations.CreateModel(
            name="RolePermissionGrant",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("public_id", models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                (
                    "data_scope",
                    models.CharField(
                        choices=[
                            ("tenant", "Tenant"),
                            ("team", "Team"),
                            ("assigned", "Assigned"),
                            ("own", "Own"),
                        ],
                        default="tenant",
                        max_length=16,
                    ),
                ),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="role_grants",
                        to="organisations.organisation",
                    ),
                ),
                (
                    "permission",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="grants",
                        to="permissions.permissiondefinition",
                    ),
                ),
                (
                    "role",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="grants",
                        to="permissions.tenantrole",
                    ),
                ),
            ],
            options={"ordering": ["role", "permission"]},
        ),
        migrations.AddConstraint(
            model_name="tenantrole",
            constraint=models.UniqueConstraint(
                Lower("role_key"), "organisation", name="tenant_role_org_key_unique"
            ),
        ),
        migrations.AddConstraint(
            model_name="tenantrole",
            constraint=models.CheckConstraint(
                condition=models.Q(status__in=["active", "archived"]),
                name="tenant_role_status_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="tenantrole",
            index=models.Index(
                fields=["organisation", "status"], name="tenant_role_org_status_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="rolepermissiongrant",
            constraint=models.UniqueConstraint(
                fields=("organisation", "role", "permission", "data_scope"),
                name="role_permission_grant_unique",
            ),
        ),
        migrations.AddConstraint(
            model_name="rolepermissiongrant",
            constraint=models.CheckConstraint(
                condition=models.Q(data_scope__in=["tenant", "team", "assigned", "own"]),
                name="role_permission_grant_scope_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="rolepermissiongrant",
            index=models.Index(
                fields=["organisation", "role"], name="role_grant_org_role_idx"
            ),
        ),
    ]
```

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `permissions/tests/test_tenant_role.py` | fields, case-insensitive unique `(org, role_key)`, status CHECK, same key allowed in another org. | R1, R2 |
| `permissions/tests/test_role_permission_grant.py` | scope CHECK, unique constraint, `clean()` rejects cross-org role, permission PROTECTed. | R3, R4 |
| `permissions/tests/test_role_templates.py` | all template keys valid; owner covers all 44 keys; admin excludes `billing.*`; `DELEGABLE_KEYS` matches catalogue. | R5–R7 |
| `permissions/tests/test_role_services.py` | `instantiate_system_roles` creates 5 roles + grants, is idempotent. | R5 |

---

## Task 3.06 — Role assignments, groups & authorization audit

**Roadmap scope:** user, organisation, role, assignment status, assignment
history, assignment constraints, group inheritance, and `AuthorizationAuditEvent`.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| A1–A5 | `MembershipRole`, `TenantGroup`, `GroupMembership`, `GroupRole` with partial-unique active constraints, status CHECKs, and `clean()` cross-org validation (Rec #2). | ERD §9; tenant consistency. |
| A6 | `effective_grants(membership)` requires active membership, **active organisation**, active roles, active groups, and **active `PermissionDefinition` (`permission__is_active=True`)**. | PW6. |
| A7 | `assign_role(*, membership, role, granted_by, actor_is_owner=False)` enforces: same-org consistency, active `membership`, active `role`, active `granted_by`, and **PW10 delegation rules**: if `actor_is_owner=True`, any active role may be assigned; otherwise `granted_by` **must hold `roles.assign`** and `_role_permission_keys(role) <= delegable_permission_keys(granted_by)`. Catches `IntegrityError` for concurrent duplicate assignments (Rec #5). Bumps `authorization_version` and audits. | PW10; Rec #1, #2, #5. |
| A8 | `revoke_role(*, membership, role, actor, actor_is_owner=False)` enforces active `actor` in the same org who either has `actor_is_owner=True` or holds `roles.assign`. Sets `updated_at=now`, bumps `authorization_version`, audits. | PW10. |
| A9 | Thin group services (`add_member_to_group`, `remove_member_from_group`, `assign_group_role`, `revoke_group_role`) enforce same-org consistency, PW10 delegation on group roles, and bump `authorization_version` on affected memberships. | Rec #2; PW8. |
| A10 | `AuthorizationAuditEvent` in `audit` app + `core.audit.record_authorization_event` bridge. Also wire `invitation.created`, `invitation.accepted`, and `invitation.revoked` audit events in `organisations/services.py` (never logging raw tokens). | PW9. |

### Files

**`backend/app/audit/models.py`** — adds `AuthorizationAuditEvent` (`AuditEvent`
unchanged).

```python
"""Audit records (Tasks 2.09, 3.06). Identifiers and short codes only — never secrets."""

import uuid

from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    OUTCOME_SUCCESS = "success"
    OUTCOME_FAILURE = "failure"
    OUTCOME_CHOICES = [
        (OUTCOME_SUCCESS, "Success"),
        (OUTCOME_FAILURE, "Failure"),
    ]

    occurred_at = models.DateTimeField(auto_now_add=True)
    event_type = models.CharField(max_length=64)
    outcome = models.CharField(max_length=16, choices=OUTCOME_CHOICES)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    reason = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [models.Index(fields=["event_type", "occurred_at"])]
        ordering = ["-occurred_at"]

    def __str__(self):
        return f"{self.event_type}: {self.outcome}"


class AuthorizationAuditEvent(models.Model):
    """Append-only record of a tenant authorization change (rbac-design 7)."""

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    occurred_at = models.DateTimeField(auto_now_add=True)
    actor_type = models.CharField(max_length=16, default="member")
    event_type = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64, blank=True)
    target_ref = models.CharField(max_length=64, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    context = models.JSONField(default=dict, blank=True)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authorization_audit_events",
    )
    actor_membership = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="authorization_audit_events",
    )

    class Meta:
        ordering = ["-occurred_at"]
        indexes = [
            models.Index(fields=["organisation", "occurred_at"], name="authz_audit_org_time_idx"),
            models.Index(fields=["target_type", "target_ref"], name="authz_audit_target_idx"),
        ]

    def __str__(self):
        return f"{self.event_type} ({self.target_type}:{self.target_ref})"
```

**`backend/app/audit/services.py`**

```python
"""Audit writers (Tasks 2.09, 3.06). Callers pass ids and codes only."""

from audit.models import AuditEvent, AuthorizationAuditEvent


def record_event(*, event_type, outcome, user=None, reason=""):
    return AuditEvent.objects.create(
        event_type=event_type, outcome=outcome, user=user, reason=reason
    )


def record_authorization_event(
    *,
    event_type,
    organisation=None,
    actor_membership=None,
    actor_type="member",
    target_type="",
    target_ref="",
    correlation_id="",
    context=None,
):
    return AuthorizationAuditEvent.objects.create(
        event_type=event_type,
        organisation=organisation,
        actor_membership=actor_membership,
        actor_type=actor_type,
        target_type=target_type,
        target_ref=target_ref,
        correlation_id=correlation_id,
        context=context or {},
    )
```

**`backend/app/core/audit.py`**

```python
"""Audit bridge (Task 3.06). Lazy-imports audit so domain apps never import audit."""


def record_authorization_event(**kwargs):
    from audit.services import record_authorization_event as _record  # noqa: PLC0415

    return _record(**kwargs)
```

**`backend/app/permissions/models.py`** — append the four assignment models
(with `Lower` imported from `django.db.models.functions` and `ValidationError`
from `django.core.exceptions`):

```python
class _AssignmentStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    REVOKED = "revoked", "Revoked"


class MembershipRole(BaseModel):
    Status = _AssignmentStatus

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="membership_roles",
    )
    membership = models.ForeignKey(
        "organisations.OrganisationMembership",
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    role = models.ForeignKey(
        TenantRole,
        on_delete=models.CASCADE,
        related_name="membership_assignments",
    )
    granted_by = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="membership_roles_granted",
    )
    status = models.CharField(
        max_length=16, choices=_AssignmentStatus.choices, default=_AssignmentStatus.ACTIVE
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "membership", "role"],
                condition=Q(status="active"),
                name="membership_role_active_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "revoked"]),
                name="membership_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "membership"], name="membership_role_org_mem_idx"
            ),
        ]

    def clean(self):
        if self.membership_id and self.membership.organisation_id != self.organisation_id:
            raise ValidationError("Membership must belong to the same organisation.")
        if self.role_id and self.role.organisation_id != self.organisation_id:
            raise ValidationError("Role must belong to the same organisation.")

    def __str__(self):
        return f"{self.membership_id}:{self.role_id}"


class TenantGroup(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ARCHIVED = "archived", "Archived"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="groups",
    )
    name = models.CharField(max_length=100)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["name"]
        constraints = [
            UniqueConstraint(
                Lower("name"),
                "organisation",
                condition=Q(status="active"),
                name="tenant_group_active_name_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "archived"]),
                name="tenant_group_status_valid",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.organisation_id})"


class GroupMembership(BaseModel):
    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="group_memberships",
    )
    group = models.ForeignKey(
        TenantGroup,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    membership = models.ForeignKey(
        "organisations.OrganisationMembership",
        on_delete=models.CASCADE,
        related_name="group_memberships",
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "group", "membership"],
                name="group_membership_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["organisation", "membership"], name="group_membership_org_mem_idx"
            ),
        ]

    def clean(self):
        if self.group_id and self.group.organisation_id != self.organisation_id:
            raise ValidationError("Group must belong to the same organisation.")
        if self.membership_id and self.membership.organisation_id != self.organisation_id:
            raise ValidationError("Membership must belong to the same organisation.")

    def __str__(self):
        return f"{self.group_id}:{self.membership_id}"


class GroupRole(BaseModel):
    Status = _AssignmentStatus

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="group_roles",
    )
    group = models.ForeignKey(
        TenantGroup,
        on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    role = models.ForeignKey(
        TenantRole,
        on_delete=models.CASCADE,
        related_name="group_assignments",
    )
    granted_by = models.ForeignKey(
        "organisations.OrganisationMembership",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="group_roles_granted",
    )
    status = models.CharField(
        max_length=16, choices=_AssignmentStatus.choices, default=_AssignmentStatus.ACTIVE
    )

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "group", "role"],
                condition=Q(status="active"),
                name="group_role_active_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "revoked"]),
                name="group_role_status_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["organisation", "group"], name="group_role_org_group_idx"),
        ]

    def clean(self):
        if self.group_id and self.group.organisation_id != self.organisation_id:
            raise ValidationError("Group must belong to the same organisation.")
        if self.role_id and self.role.organisation_id != self.organisation_id:
            raise ValidationError("Role must belong to the same organisation.")

    def __str__(self):
        return f"{self.group_id}:{self.role_id}"
```

**`backend/app/permissions/services.py`** — updated imports and 3.06 functions:

```python
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from core.audit import record_authorization_event
from core.exceptions import (
    DomainConflictError,
    DomainPermissionError,
    DomainValidationError,
)
from permissions.catalogue import DELEGABLE_KEYS
from permissions.models import (
    GroupMembership,
    GroupRole,
    MembershipRole,
    PermissionDefinition,
    RolePermissionGrant,
    TenantGroup,
    TenantRole,
)
from permissions.roles import SYSTEM_ROLE_TEMPLATES
from permissions.scopes import Scope
```

```python
# --- 3.06: grant-reading engine + assignments + groups ----------------------


def _is_active_context(membership):
    """True only when both the membership and its organisation are active."""
    if membership is None or getattr(membership, "status", None) != "active":
        return False
    org = getattr(membership, "organisation", None)
    if org is not None and getattr(org, "status", None) != "active":
        return False
    return True


def _active_role_ids(membership):
    if not _is_active_context(membership):
        return set()
    org_id = membership.organisation_id
    direct = MembershipRole.objects.filter(
        organisation_id=org_id,
        membership=membership,
        status=MembershipRole.Status.ACTIVE,
        role__status=TenantRole.Status.ACTIVE,
    ).values_list("role_id", flat=True)
    group_ids = list(
        GroupMembership.objects.filter(
            organisation_id=org_id,
            membership=membership,
            group__status=TenantGroup.Status.ACTIVE,
        ).values_list("group_id", flat=True)
    )
    inherited = GroupRole.objects.filter(
        organisation_id=org_id,
        group_id__in=group_ids,
        status=GroupRole.Status.ACTIVE,
        role__status=TenantRole.Status.ACTIVE,
    ).values_list("role_id", flat=True)
    return set(direct) | set(inherited)


def effective_grants(membership):
    """Return active (permission_key, scope) pairs for an active membership/org (A6)."""
    role_ids = _active_role_ids(membership)
    if not role_ids:
        return set()
    pairs = RolePermissionGrant.objects.filter(
        role_id__in=role_ids,
        permission__is_active=True,
    ).values_list("permission__permission_key", "data_scope")
    return set(pairs)


def delegable_permission_keys(grantor_membership):
    """Keys a non-owner grantor may delegate: held keys ∩ DELEGABLE_KEYS (PW10)."""
    if not _is_active_context(grantor_membership):
        return frozenset()
    held = {key for key, _scope in effective_grants(grantor_membership)}
    return frozenset(held & DELEGABLE_KEYS)


def _bump_authorization_version(membership):
    type(membership).objects.filter(pk=membership.pk).update(
        authorization_version=F("authorization_version") + 1
    )


def _bump_group_members_version(group):
    member_ids = list(
        GroupMembership.objects.filter(
            organisation_id=group.organisation_id, group=group
        ).values_list("membership_id", flat=True)
    )
    if not member_ids:
        return
    # Avoid importing organisations.models directly (PW2).
    membership_model = GroupMembership._meta.get_field("membership").related_model
    membership_model.objects.filter(pk__in=member_ids).update(
        authorization_version=F("authorization_version") + 1
    )


def _role_permission_keys(role):
    return {
        key
        for key, _scope in RolePermissionGrant.objects.filter(
            role=role, permission__is_active=True
        ).values_list("permission__permission_key", "data_scope")
    }


def _assert_can_assign_role(*, granted_by, role, actor_is_owner):
    """Enforce PW10 delegation matrix."""
    if not _is_active_context(granted_by) or granted_by.organisation_id != role.organisation_id:
        raise DomainPermissionError("You cannot assign roles in this organisation.")
    if actor_is_owner:
        return
    held = {key for key, _scope in effective_grants(granted_by)}
    if "roles.assign" not in held:
        raise DomainPermissionError("You do not have permission to assign roles.")
    if not _role_permission_keys(role) <= delegable_permission_keys(granted_by):
        raise DomainPermissionError(
            "You cannot assign a role containing permissions you cannot delegate."
        )


@transaction.atomic
def assign_role(*, membership, role, granted_by, actor_is_owner=False):
    """Assign an active role directly to an active membership (A7, PW10)."""
    if role.organisation_id != membership.organisation_id:
        raise DomainValidationError("The role belongs to a different organisation.")
    if getattr(membership, "status", None) != "active":
        raise DomainValidationError("Roles can only be assigned to an active membership.")
    if role.status != TenantRole.Status.ACTIVE:
        raise DomainValidationError("An archived role cannot be assigned.")
    _assert_can_assign_role(granted_by=granted_by, role=role, actor_is_owner=actor_is_owner)

    try:
        assignment = MembershipRole.objects.create(
            organisation_id=membership.organisation_id,
            membership=membership,
            role=role,
            granted_by=granted_by,
        )
    except IntegrityError:
        raise DomainConflictError("That role is already assigned.") from None

    _bump_authorization_version(membership)
    record_authorization_event(
        event_type="role.assigned",
        organisation=membership.organisation,
        actor_membership=granted_by,
        target_type="membership",
        target_ref=str(membership.public_id),
        context={"role_key": role.role_key},
    )
    return assignment


@transaction.atomic
def revoke_role(*, membership, role, actor, actor_is_owner=False, now=None):
    """Revoke a direct role assignment, keeping history (A8, PW10)."""
    now = now or timezone.now()
    if role.organisation_id != membership.organisation_id:
        raise DomainValidationError("The role belongs to a different organisation.")
    if not _is_active_context(actor) or actor.organisation_id != role.organisation_id:
        raise DomainPermissionError("You cannot manage roles in this organisation.")
    if not actor_is_owner:
        held = {key for key, _scope in effective_grants(actor)}
        if "roles.assign" not in held:
            raise DomainPermissionError("You do not have permission to revoke roles.")

    updated = MembershipRole.objects.filter(
        organisation_id=membership.organisation_id,
        membership=membership,
        role=role,
        status=MembershipRole.Status.ACTIVE,
    ).update(status=MembershipRole.Status.REVOKED, updated_at=now)
    if not updated:
        raise DomainConflictError("That role is not assigned.")

    _bump_authorization_version(membership)
    record_authorization_event(
        event_type="role.revoked",
        organisation=membership.organisation,
        actor_membership=actor,
        target_type="membership",
        target_ref=str(membership.public_id),
        context={"role_key": role.role_key},
    )


@transaction.atomic
def add_member_to_group(*, group, membership, actor):
    """Add an active membership to an active group in the same organisation (A9)."""
    if group.organisation_id != membership.organisation_id:
        raise DomainValidationError("Group and membership belong to different organisations.")
    if group.status != TenantGroup.Status.ACTIVE:
        raise DomainValidationError("Cannot add members to an archived group.")
    if getattr(membership, "status", None) != "active":
        raise DomainValidationError("Only active memberships can be added to a group.")
    if not _is_active_context(actor) or actor.organisation_id != group.organisation_id:
        raise DomainPermissionError("You cannot manage groups in this organisation.")
    try:
        link = GroupMembership.objects.create(
            organisation_id=group.organisation_id, group=group, membership=membership
        )
    except IntegrityError:
        raise DomainConflictError("That member is already in the group.") from None
    _bump_authorization_version(membership)
    record_authorization_event(
        event_type="group.member_added",
        organisation=group.organisation,
        actor_membership=actor,
        target_type="group",
        target_ref=str(group.public_id),
        context={"membership": str(membership.public_id)},
    )
    return link


@transaction.atomic
def assign_group_role(*, group, role, granted_by, actor_is_owner=False):
    """Assign an active role to an active group, enforcing PW10 and bumping member versions."""
    if group.organisation_id != role.organisation_id:
        raise DomainValidationError("Group and role belong to different organisations.")
    if group.status != TenantGroup.Status.ACTIVE or role.status != TenantRole.Status.ACTIVE:
        raise DomainValidationError("Both group and role must be active.")
    _assert_can_assign_role(granted_by=granted_by, role=role, actor_is_owner=actor_is_owner)
    try:
        assignment = GroupRole.objects.create(
            organisation_id=group.organisation_id,
            group=group,
            role=role,
            granted_by=granted_by,
        )
    except IntegrityError:
        raise DomainConflictError("That role is already assigned to the group.") from None
    _bump_group_members_version(group)
    record_authorization_event(
        event_type="group.role_assigned",
        organisation=group.organisation,
        actor_membership=granted_by,
        target_type="group",
        target_ref=str(group.public_id),
        context={"role_key": role.role_key},
    )
    return assignment
```

**Invitation audit wiring (3.06):** Once `core.audit` exists, `create_invitation`,
`accept_invitation`, and `revoke_invitation` in `organisations/services.py` call
`record_authorization_event` with `event_type` `"invitation.created"`,
`"invitation.accepted"`, and `"invitation.revoked"` (passing `target_type="invitation"`,
`target_ref=str(invitation.public_id)`, never the raw token).

**Migrations:** `audit/migrations/0002_authorizationauditevent.py` and
`permissions/migrations/0004_assignments_groups.py` (exact schemas from the
models above).

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `permissions/tests/test_assignment_models.py` | config, partial-unique active constraints, `clean()` rejects cross-org FKs. | A1–A5 |
| `permissions/tests/test_effective_grants.py` | direct + group union; inactive membership / suspended org / archived group / archived role / `PermissionDefinition.is_active=False` all yield empty. | A6 |
| `permissions/tests/test_assignment_services.py` | PW10 matrix: owner (`actor_is_owner=True`) assigns `administrator`/`owner`; admin (`roles.assign`) assigns `manager`/`analyst` but is refused `administrator`/`owner`; member without `roles.assign` refused even for `analyst`; archived role/inactive target refused; duplicate active raises conflict; cross-org refused; group services enforce same-org and bump member versions; audit events written. | A7–A10 |
| `audit/tests/test_authorization_audit_event.py` | model config; `core.audit` bridge; `test_app_structure` stays green. | A10 |

---

## Task 3.07 — Permission scopes

**Roadmap scope:** own / assigned / team / organisation-wide resources; every
scope enforced server-side.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| SC1–SC2 | `Scope` (`tenant`, `team`, `assigned`, `own`) + `scopes_for(membership, permission_key)`. | PW6. |
| SC3 | `apply_scope(*, membership, permission_key, queryset)` returns the whole queryset for `tenant`, otherwise the `OR`-union of `own` and `assigned` filters, or `queryset.none()`. | Never widens to tenant. |
| SC4 | Models declare `SCOPE_OWN_FIELD` / `SCOPE_ASSIGNED_FIELD`. When `SCOPE_OWN_FIELD == "pk"` (e.g. `OrganisationMembership`), `apply_scope` filters `pk=membership.pk`; otherwise `{field: membership}`. Missing field fails closed. | Enables `own` scope on `MemberListView` (Rec #3). |
| SC5 | `team` scope resolver deferred until Phase 9 (`TenantTeam`). | PW1. |

### Files

**`backend/app/permissions/services.py`** — append scope resolver (`Q` already
imported):

```python
# --- 3.07: resource scope resolution ----------------------------------------


def scopes_for(membership, permission_key):
    """Return the set of scopes the membership holds for one permission key (SC2)."""
    return {scope for key, scope in effective_grants(membership) if key == permission_key}


def apply_scope(*, membership, permission_key, queryset):
    """Restrict an already tenant-filtered queryset to the membership's scope (SC3)."""
    scopes = scopes_for(membership, permission_key)
    if not scopes:
        return queryset.none()
    if Scope.TENANT in scopes:
        return queryset

    model = queryset.model
    condition = Q(pk__in=[])
    if Scope.OWN in scopes:
        own_field = getattr(model, "SCOPE_OWN_FIELD", None)
        if own_field == "pk":
            condition |= Q(pk=membership.pk)
        elif own_field:
            condition |= Q(**{own_field: membership})
    if Scope.ASSIGNED in scopes:
        assigned_field = getattr(model, "SCOPE_ASSIGNED_FIELD", None)
        if assigned_field:
            condition |= Q(**{assigned_field: membership})
    # Scope.TEAM deferred until Phase 9 (SC5).
    return queryset.filter(condition)
```

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `permissions/tests/test_scopes.py` | `scopes_for` union across roles; empty for unheld/suspended. | SC1, SC2 |
| `permissions/tests/test_apply_scope.py` | `tenant` returns all; `own` (both FK field and `"pk"` on `OrganisationMembership`); `assigned`; `own`+`assigned` union; missing field → empty; `team` → empty. | SC3–SC5 |

---

## Task 3.08 — Platform administration

**Roadmap scope:** platform-level administrative capabilities, separate from
tenant permissions.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| PA1–PA3 | Django-native (`is_staff`/`is_superuser`). Tenant engine never consults platform status. `platform.py` defines `platform.view`, `platform.manage_tenants`, `platform.emergency_access`. Emergency access is superuser-only, explicit, and audited when wired in a later phase. | rbac-design §2/§16. |

### Files

**`backend/app/permissions/platform.py`**

```python
"""Platform-level administrative capabilities (Task 3.08)."""

PLATFORM_VIEW = "platform.view"
PLATFORM_MANAGE_TENANTS = "platform.manage_tenants"
PLATFORM_EMERGENCY_ACCESS = "platform.emergency_access"

PLATFORM_CAPABILITIES = frozenset(
    {PLATFORM_VIEW, PLATFORM_MANAGE_TENANTS, PLATFORM_EMERGENCY_ACCESS}
)
_STAFF_CAPABILITIES = frozenset({PLATFORM_VIEW})


def is_platform_admin(user):
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "is_staff", False))


def has_platform_capability(user, capability):
    if capability not in PLATFORM_CAPABILITIES or not is_platform_admin(user):
        return False
    if getattr(user, "is_superuser", False):
        return True
    return capability in _STAFF_CAPABILITIES
```

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `permissions/tests/test_platform.py` | superuser → all 3; staff → `platform.view` only; ordinary/anonymous → none; unknown key → False. | PA1–PA3 |

---

## Task 3.09 — Tenant-aware querysets and managers

**Roadmap scope:** reusable tenant filtering; every tenant-owned query enforces
the correct organisation boundary.

### Files

**`backend/app/core/tenancy.py`**

```python
"""Reusable tenant scoping (Task 3.09)."""

from django.db import models

from core.exceptions import DomainNotFoundError
from core.models import BaseModel


class TenantQuerySet(models.QuerySet):
    def for_organisation(self, organisation):
        return self.filter(organisation=organisation)


class TenantManager(models.Manager.from_queryset(TenantQuerySet)):
    use_in_migrations = True


class TenantOwnedModel(BaseModel):
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
    )

    objects = TenantManager()

    class Meta:
        abstract = True


def get_tenant_object_or_404(queryset, organisation, **filters):
    """Return one organisation-scoped row or raise DomainNotFoundError (404-not-403)."""
    obj = queryset.filter(organisation=organisation, **filters).first()
    if obj is None:
        raise DomainNotFoundError("Not found.")
    return obj
```

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `core/tests/test_tenancy.py` | `TenantManager`, `for_organisation`, `get_tenant_object_or_404` returns same-org row and raises `DomainNotFoundError` for foreign-org/missing id. | Q1–Q3 |

---

## Task 3.10 — Tenant resolution

**Roadmap scope:** resolve active organisation per authenticated request; never
trust a client-supplied tenant id without server-side validation.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| TR1–TR3 | `TenantResolutionMiddleware` runs after `SessionAbsoluteLifetimeMiddleware`. Resolves `X-Organisation-ID` (header) else `active_organisation_id` (session) in a **single** `OrganisationMembership.objects.select_related("organisation")` query requiring **both** `status=ACTIVE` and `organisation__status=ACTIVE`. Fails closed to `(None, None)`. | Single query; blocks suspended/closed organisations. |

### Files

**`backend/app/organisations/middleware.py`**

```python
"""Tenant resolution middleware (Task 3.10)."""

import uuid

from organisations.models import Organisation, OrganisationMembership

ORG_HEADER_META = "HTTP_X_ORGANISATION_ID"
ACTIVE_ORG_SESSION_KEY = "active_organisation_id"


class TenantResolutionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.organisation = None
        request.membership = None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            membership = self._resolve_membership(request, user)
            if membership is not None:
                request.organisation = membership.organisation
                request.membership = membership
        return self.get_response(request)

    def _resolve_membership(self, request, user):
        base_qs = OrganisationMembership.objects.select_related("organisation").filter(
            user=user,
            status=OrganisationMembership.Status.ACTIVE,
            organisation__status=Organisation.Status.ACTIVE,
        )
        public_id = request.META.get(ORG_HEADER_META)
        if public_id:
            try:
                uuid.UUID(str(public_id))
            except (ValueError, TypeError):
                return None
            return base_qs.filter(organisation__public_id=public_id).first()

        session = getattr(request, "session", None)
        session_org_id = session.get(ACTIVE_ORG_SESSION_KEY) if session is not None else None
        if session_org_id:
            return base_qs.filter(organisation_id=session_org_id).first()
        return None
```

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `organisations/tests/test_tenant_resolution.py` | anonymous, no selector, active header, foreign org, suspended/revoked membership, **suspended/closed organisation → None**, malformed header, unknown UUID, session fallback, header precedence. | TR1–TR3 |

---

## Task 3.11 — Permission enforcement

**Roadmap scope:** API-level, object-level, and service-level permission checks;
scope enforcement.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| E1–E2 | `has_tenant_permission`, `get_effective_permissions`, `get_capability_document` in `permissions/services.py`. Fails closed if membership **or organisation** is not active. | PW6. |
| E3 | `core/authorization.py` is the single lazy-import facade (including `has_platform_capability` and `validate_permission_key`). `core/permissions.py` has zero top-level domain imports. `require_permission(key)` validates `key in PERMISSION_KEYS` at class-definition time. | PW2; fail-fast on typos. |
| E4 | Three enforcement points: (a) **every** tenant-owned list endpoint calls `filter_queryset_by_scope` (Rec #3); (b) object endpoints use `HasTenantPermission` + `get_tenant_object_or_404`; (c) sensitive services (`create_invitation`, `revoke_invitation`, `suspend_membership`, `revoke_membership`) enforce their permission keys via `core.authorization.has_tenant_permission` (Rec #4). | Defence in depth. |
| E5 | No administrative bypass: superusers without active membership are denied tenant permissions. | PA1. |

### Files

**`backend/app/permissions/services.py`** — append engine:

```python
# --- 3.11: the authorization engine -----------------------------------------


def get_effective_permissions(membership):
    return frozenset(key for key, _scope in effective_grants(membership))


def _object_in_scope(membership, obj, scopes):
    """True if obj belongs to the membership's org and satisfies a held scope.

    `obj` must be a tenant-owned child carrying `organisation_id`.
    """
    if getattr(obj, "organisation_id", None) != membership.organisation_id:
        return False
    if Scope.TENANT in scopes:
        return True
    model = type(obj)
    if Scope.OWN in scopes:
        own_field = getattr(model, "SCOPE_OWN_FIELD", None)
        if own_field == "pk" and getattr(obj, "pk", None) == membership.pk:
            return True
        if own_field and getattr(obj, f"{own_field}_id", None) == membership.id:
            return True
    if Scope.ASSIGNED in scopes:
        assigned_field = getattr(model, "SCOPE_ASSIGNED_FIELD", None)
        if assigned_field and getattr(obj, f"{assigned_field}_id", None) == membership.id:
            return True
    return False


def has_tenant_permission(*, membership, permission_key, obj=None):
    """Single tenant authorization check (E1). Never consults platform/staff status."""
    if not _is_active_context(membership):
        return False
    scopes = scopes_for(membership, permission_key)
    if not scopes:
        return False
    if obj is None:
        return True
    return _object_in_scope(membership, obj, scopes)


def get_capability_document(membership):
    if not _is_active_context(membership):
        return {"organisation_id": None, "membership_id": None, "permissions": [], "version": None}
    return {
        "organisation_id": str(membership.organisation.public_id),
        "membership_id": str(membership.public_id),
        "permissions": sorted(get_effective_permissions(membership)),
        "version": membership.authorization_version,
    }
```

**`backend/app/core/authorization.py`**

```python
"""Authorization facade (Task 3.11). All domain imports are lazy (PW2)."""


def validate_permission_key(permission_key):
    from permissions.catalogue import PERMISSION_KEYS  # noqa: PLC0415

    if permission_key not in PERMISSION_KEYS:
        raise ValueError(f"Unknown permission key: {permission_key!r}")


def has_tenant_permission(*, membership, permission_key, obj=None):
    from permissions.services import has_tenant_permission as _f  # noqa: PLC0415

    return _f(membership=membership, permission_key=permission_key, obj=obj)


def filter_queryset_by_scope(*, membership, permission_key, queryset):
    from permissions.services import apply_scope as _f  # noqa: PLC0415

    return _f(membership=membership, permission_key=permission_key, queryset=queryset)


def get_effective_permissions(membership):
    from permissions.services import get_effective_permissions as _f  # noqa: PLC0415

    return _f(membership)


def get_capability_document(membership):
    from permissions.services import get_capability_document as _f  # noqa: PLC0415

    return _f(membership)


def has_platform_capability(user, capability):
    from permissions.platform import has_platform_capability as _f  # noqa: PLC0415

    return _f(user, capability)
```

**`backend/app/core/permissions.py`**

```python
"""Reusable DRF permission classes (Task 3.11)."""

from rest_framework.permissions import BasePermission

from core import authorization


class IsActiveMember(BasePermission):
    message = "You are not an active member of this organisation."

    def has_permission(self, request, view):
        return getattr(request, "membership", None) is not None


class HasTenantPermission(IsActiveMember):
    permission_key = None
    message = "You do not have permission to perform this action."

    def _key(self, view):
        return getattr(view, "permission_key", None) or self.permission_key

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return authorization.has_tenant_permission(
            membership=request.membership, permission_key=self._key(view)
        )

    def has_object_permission(self, request, view, obj):
        return authorization.has_tenant_permission(
            membership=request.membership, permission_key=self._key(view), obj=obj
        )


def require_permission(permission_key):
    """Return a HasTenantPermission subclass bound to a validated catalogue key."""
    authorization.validate_permission_key(permission_key)
    name = "HasTenantPermission_" + permission_key.replace(".", "_")
    return type(name, (HasTenantPermission,), {"permission_key": permission_key})


class HasPlatformCapability(BasePermission):
    capability = None
    message = "You do not have the required platform capability."

    def has_permission(self, request, view):
        capability = getattr(view, "platform_capability", None) or self.capability
        return authorization.has_platform_capability(getattr(request, "user", None), capability)
```

**Service-level invitation permission wiring (3.11):** In `organisations/services.py`,
`create_invitation` and `revoke_invitation` add:
```python
if not authorization.has_tenant_permission(
    membership=actor_membership, permission_key="members.invite"
):
    raise DomainPermissionError("You do not have permission to manage invitations.")
```

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `permissions/tests/test_authorization_engine.py` | active holder, unheld key, suspended membership, **suspended org → False**, superuser without membership → False, foreign-org obj → False, `tenant`/`own`/`assigned` obj checks, capability doc. | E1, E2, E5 |
| `core/tests/test_permission_classes.py` | `IsActiveMember`, `require_permission` raises `ValueError` on unknown key, `HasTenantPermission` + `has_object_permission`, `HasPlatformCapability`. | E3, E4 |

---

## Task 3.12 — Owner protection

**Roadmap scope:** last active owner, owner transfer, owner removal, owner
suspension, organisation closure.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| OW1–OW3 | `OrganisationOwnership` in `organisations` (`membership` PROTECT, partial-unique active, `clean()` cross-org check). Ownership is separate from roles. | rbac-design §16. |
| OW4 | **Lock the parent `Organisation` row** (`Organisation.objects.select_for_update().get(pk=organisation.pk)`) at the start of `grant_ownership`, `transfer_ownership`, `revoke_membership`, and `suspend_membership` so even an organisation with zero ownership rows is serialized against races (Rec #5). | Closes the zero-row lock gap. |
| OW5 | `transfer_ownership(*, organisation, from_membership, to_membership, actor, now=None)` validates that `actor` is an active protected owner (`actor_membership = _active_membership(organisation, actor)`), creates successor ownership before ending the previous one, sets `updated_at=now`, bumps both versions, and audits. | Fixes actor validation & `updated_at`. |
| OW6 | `revoke_membership` (`members.remove`) and `suspend_membership` (`members.suspend`) resolve `actor_membership` (fixing the `User` vs `OrganisationMembership` audit FK bug), verify the required permission via `core.authorization`, lock `Organisation`, enforce `ensure_can_release_owner`, end ownership with `updated_at=now`, bump version, and audit. | Fixes crash + Rec #4/#5. |

### Files

**`backend/app/organisations/models.py`** — append `OrganisationOwnership`
(imports `ValidationError` and `timezone`):

```python
class OrganisationOwnership(BaseModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.CASCADE,
        related_name="ownerships",
    )
    membership = models.ForeignKey(
        OrganisationMembership,
        on_delete=models.PROTECT,
        related_name="ownerships",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            UniqueConstraint(
                fields=["organisation", "membership"],
                condition=Q(status="active"),
                name="organisation_ownership_active_unique",
            ),
            CheckConstraint(
                condition=Q(status__in=["active", "ended"]),
                name="organisation_ownership_status_valid",
            ),
        ]

    def clean(self):
        if self.membership_id and self.membership.organisation_id != self.organisation_id:
            raise ValidationError("Ownership membership must belong to the same organisation.")

    def __str__(self):
        return f"owner {self.membership_id} of {self.organisation_id}"
```

**`backend/app/organisations/services.py`** — append ownership & offboarding:

```python
# --- 3.12: ownership and offboarding ----------------------------------------


def _lock_organisation(organisation):
    """Lock the stable Organisation row to serialise ownership-changing transactions."""
    return Organisation.objects.select_for_update().get(pk=organisation.pk)


def _bump_membership_version(membership):
    OrganisationMembership.objects.filter(pk=membership.pk).update(
        authorization_version=F("authorization_version") + 1
    )


def _active_ownership_count(organisation):
    return OrganisationOwnership.objects.filter(
        organisation=organisation, status=OrganisationOwnership.Status.ACTIVE
    ).count()


def is_protected_owner(organisation, membership):
    return OrganisationOwnership.objects.filter(
        organisation=organisation,
        membership=membership,
        status=OrganisationOwnership.Status.ACTIVE,
    ).exists()


@transaction.atomic
def grant_ownership(*, organisation, membership, now=None):
    """Make an active membership an active owner (idempotent, serialized on org)."""
    now = now or timezone.now()
    _lock_organisation(organisation)
    if membership.organisation_id != organisation.id:
        raise DomainValidationError("The membership belongs to a different organisation.")
    if membership.status != OrganisationMembership.Status.ACTIVE:
        raise DomainValidationError("Only an active membership can hold ownership.")
    ownership, _created = OrganisationOwnership.objects.get_or_create(
        organisation=organisation,
        membership=membership,
        status=OrganisationOwnership.Status.ACTIVE,
        defaults={"started_at": now},
    )
    return ownership


def ensure_can_release_owner(organisation, membership):
    """Refuse to release the last active owner (OW4). Call inside _lock_organisation."""
    if is_protected_owner(organisation, membership) and _active_ownership_count(organisation) <= 1:
        raise DomainConflictError(
            "The last active owner cannot be removed; transfer ownership first."
        )


@transaction.atomic
def transfer_ownership(*, organisation, from_membership, to_membership, actor, now=None):
    """Transfer ownership to another active member, never dropping below one owner (OW5).

    `actor` is the User initiating the transfer and must hold active ownership.
    """
    now = now or timezone.now()
    _lock_organisation(organisation)

    actor_membership = _active_membership(organisation, actor)
    if actor_membership is None or not is_protected_owner(organisation, actor_membership):
        raise DomainPermissionError("Only an active owner can transfer ownership.")
    if not is_protected_owner(organisation, from_membership):
        raise DomainValidationError("The current owner is not an owner of this organisation.")
    if from_membership.id == to_membership.id:
        raise DomainValidationError("Choose a different successor.")
    if (
        to_membership.organisation_id != organisation.id
        or to_membership.status != OrganisationMembership.Status.ACTIVE
    ):
        raise DomainValidationError("The successor must be an active member of this organisation.")

    OrganisationOwnership.objects.get_or_create(
        organisation=organisation,
        membership=to_membership,
        status=OrganisationOwnership.Status.ACTIVE,
        defaults={"started_at": now},
    )
    OrganisationOwnership.objects.filter(
        organisation=organisation,
        membership=from_membership,
        status=OrganisationOwnership.Status.ACTIVE,
    ).update(status=OrganisationOwnership.Status.ENDED, ended_at=now, updated_at=now)

    _bump_membership_version(from_membership)
    _bump_membership_version(to_membership)
    record_authorization_event(
        event_type="ownership.transferred",
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="membership",
        target_ref=str(to_membership.public_id),
        context={"from": str(from_membership.public_id)},
    )


def _change_membership_status(
    *, organisation, membership, actor, required_permission, new_status, event_type, now
):
    actor_membership = _active_membership(organisation, actor)
    if actor_membership is None or not authorization.has_tenant_permission(
        membership=actor_membership, permission_key=required_permission
    ):
        raise DomainPermissionError("You cannot manage members of this organisation.")
    if membership.organisation_id != organisation.id:
        raise DomainValidationError("The membership belongs to a different organisation.")
    if membership.status != OrganisationMembership.Status.ACTIVE:
        raise DomainConflictError("That membership is not active.")

    _lock_organisation(organisation)
    ensure_can_release_owner(organisation, membership)

    membership.status = new_status
    membership.save(update_fields=["status", "updated_at"])
    _bump_membership_version(membership)
    OrganisationOwnership.objects.filter(
        organisation=organisation,
        membership=membership,
        status=OrganisationOwnership.Status.ACTIVE,
    ).update(status=OrganisationOwnership.Status.ENDED, ended_at=now, updated_at=now)
    record_authorization_event(
        event_type=event_type,
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="membership",
        target_ref=str(membership.public_id),
    )


@transaction.atomic
def revoke_membership(*, organisation, membership, actor, now=None):
    _change_membership_status(
        organisation=organisation,
        membership=membership,
        actor=actor,
        required_permission="members.remove",
        new_status=OrganisationMembership.Status.REVOKED,
        event_type="membership.revoked",
        now=now or timezone.now(),
    )


@transaction.atomic
def suspend_membership(*, organisation, membership, actor, now=None):
    _change_membership_status(
        organisation=organisation,
        membership=membership,
        actor=actor,
        required_permission="members.suspend",
        new_status=OrganisationMembership.Status.SUSPENDED,
        event_type="membership.suspended",
        now=now or timezone.now(),
    )
```

**Migration:** `backend/app/organisations/migrations/0004_organisationownership.py`
(creates `OrganisationOwnership` with its partial-unique active constraint and
status CHECK).

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `organisations/tests/test_ownership_model.py` | config, partial-unique active, `clean()` rejects cross-org, PROTECT on membership. | OW1, OW2 |
| `organisations/tests/test_ownership_services.py` | `grant_ownership`, `transfer_ownership` (requires owner actor, keeps ≥1 owner, bumps versions, audits), `revoke_membership`/`suspend_membership` (require `members.remove`/`members.suspend`, protect last owner, end ownership with `updated_at`, audit with `actor_membership`), concurrent last-owner & transfer tests. | OW3–OW6 |

---

## Task 3.13 — Tenant isolation tests

Tests-only integration suite proving the phase's guards compose:
- Cross-tenant `X-Organisation-ID`, malformed header, suspended/revoked
  membership, **suspended/closed organisation**.
- `get_tenant_object_or_404` 404-not-403.
- Last-owner protection & immediate access loss on `revoke_membership`.
- Cross-org role/group/ownership mismatch rejection.
- Custom roles with `own` and `assigned` scopes on list and object checks.
- Superuser without membership denied tenant permissions.
- Immediate permission loss on `revoke_role` / archived group / `PermissionDefinition.is_active=False`.

---

## Task 3.14 — Tenant-aware authentication APIs

**Roadmap scope:** organisation selection and membership-aware API behaviour.

### Decisions

| ID | Decision | Rationale |
|---|---|---|
| API1 | Routes under `/api/v1/organisations/`. Explicit `SessionAuthentication`, explicit `permission_classes`, `@csrf_protect` on mutations. | PW7. |
| API2 | `GET /organisations/` lists the caller's memberships. | Selection discovery. |
| API3 | `POST /organisations/select/` requires an **active** membership in an **active** organisation; returns identical 404 for unknown/non-member/inactive. | No existence leak. |
| API4 | `GET /organisations/capabilities/` (`[IsAuthenticated, IsActiveMember]`). | Consistent auth classes. |
| API5 | `GET /organisations/members/` (`members.view`) applies **both** tenant filtering **and** `authorization.filter_queryset_by_scope` (mandatory for every tenant-owned list endpoint, Rec #3). | Scope enforcement on lists. |
| API6 | `POST /organisations/invitations/` (`members.invite`) returns raw token once with `Cache-Control: no-store` and `Pragma: no-cache` (Rec #6; HTTPS required in production; log redaction for `token`). `accept/` and `{public_id}/revoke/` wired to 3.03 services. | Token safety. |
| API7 | Plain DRF JSON success bodies; `{"detail", "code"}` errors (PW7). Note: `SessionAuthentication` returns `403` for unauthenticated requests by default unless remapped by the custom exception handler — tests assert the project's actual unauthenticated status code. | Accurate test expectations. |

### Files

**`backend/app/organisations/serializers.py`**

```python
"""Serializers for the organisations API (Task 3.14)."""

from rest_framework import serializers


class OrganisationMembershipSummarySerializer(serializers.Serializer):
    organisation_id = serializers.UUIDField(source="organisation.public_id", read_only=True)
    name = serializers.CharField(source="organisation.name", read_only=True)
    slug = serializers.CharField(source="organisation.slug", read_only=True)
    organisation_status = serializers.CharField(source="organisation.status", read_only=True)
    membership_status = serializers.CharField(source="status", read_only=True)
    joined_at = serializers.DateTimeField(read_only=True)


class MemberSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField(source="public_id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    status = serializers.CharField(read_only=True)
    joined_at = serializers.DateTimeField(read_only=True)


class SelectOrganisationSerializer(serializers.Serializer):
    organisation_id = serializers.UUIDField()


class InvitationCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()


class InvitationSerializer(serializers.Serializer):
    invitation_id = serializers.UUIDField(source="public_id", read_only=True)
    invited_email = serializers.EmailField(read_only=True)
    status = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField()
```

**`backend/app/organisations/views.py`**

```python
"""Views for the organisations API (Task 3.14)."""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import authorization
from core.permissions import IsActiveMember, require_permission
from core.tenancy import get_tenant_object_or_404
from organisations.middleware import ACTIVE_ORG_SESSION_KEY
from organisations.models import Organisation, OrganisationInvitation, OrganisationMembership
from organisations.serializers import (
    AcceptInvitationSerializer,
    InvitationCreateSerializer,
    InvitationSerializer,
    MemberSerializer,
    OrganisationMembershipSummarySerializer,
    SelectOrganisationSerializer,
)
from organisations.services import accept_invitation, create_invitation, revoke_invitation


class OrganisationListView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        memberships = (
            OrganisationMembership.objects.select_related("organisation")
            .filter(user=request.user)
            .order_by("organisation__name")
        )
        return Response(OrganisationMembershipSummarySerializer(memberships, many=True).data)


class SelectOrganisationView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = SelectOrganisationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = (
            OrganisationMembership.objects.select_related("organisation")
            .filter(
                organisation__public_id=serializer.validated_data["organisation_id"],
                organisation__status=Organisation.Status.ACTIVE,
                user=request.user,
                status=OrganisationMembership.Status.ACTIVE,
            )
            .first()
        )
        if membership is None:
            return Response(
                {"detail": "Organisation not found.", "code": "not_found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        request.session[ACTIVE_ORG_SESSION_KEY] = membership.organisation_id
        return Response(authorization.get_capability_document(membership))


class CapabilitiesView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveMember]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        return Response(authorization.get_capability_document(request.membership))


class MemberListView(APIView):
    """List members of the active organisation, tenant-filtered AND scope-filtered."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.view")]
    http_method_names = ["get", "head", "options"]

    def get(self, request):
        members = (
            OrganisationMembership.objects.select_related("user")
            .filter(organisation=request.organisation)
            .order_by("-created_at")
        )
        members = authorization.filter_queryset_by_scope(
            membership=request.membership,
            permission_key="members.view",
            queryset=members,
        )
        return Response(MemberSerializer(members, many=True).data)


class InvitationCreateView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = InvitationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation, raw_token = create_invitation(
            organisation=request.organisation,
            inviter=request.user,
            email=serializer.validated_data["email"],
        )
        body = InvitationSerializer(invitation).data
        body["token"] = raw_token  # returned once; never stored or logged
        response = Response(body, status=status.HTTP_201_CREATED)
        response["Cache-Control"] = "no-store"
        response["Pragma"] = "no-cache"
        return response


class InvitationAcceptView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request):
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = accept_invitation(
            raw_token=serializer.validated_data["token"], user=request.user
        )
        return Response(
            OrganisationMembershipSummarySerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )


class InvitationRevokeView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    http_method_names = ["post", "head", "options"]

    @method_decorator(csrf_protect)
    def post(self, request, public_id):
        invitation = get_tenant_object_or_404(
            OrganisationInvitation.objects.all(), request.organisation, public_id=public_id
        )
        revoke_invitation(invitation=invitation, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
```

**`backend/app/organisations/urls.py`** & **`backend/app/app_settings/urls.py`**
— unchanged from original routing layout.

### Tests (RED before incorporation)

| File | Cases | Maps to |
|---|---|---|
| `organisations/tests/test_organisation_api.py` | unauthenticated denied; `GET /organisations/`; `select/` active → 200 + session, non-member/unknown/suspended org → 404; `capabilities/`; CSRF enforced. | API1–API4, API7 |
| `organisations/tests/test_member_and_invitation_api.py` | `members/` requires `members.view`, enforces `tenant` vs `own` scope (custom role with `own` sees only self); `invitations/` returns `Cache-Control: no-store` + token once; `accept/`; `revoke/` 404 for foreign-tenant id. | API5, API6 |

---

## Section D — Sources consulted (§8a, whole phase)

Same sources as the initial proposal: AmosDrf packs (`rbac-org-scoping`,
`service-pattern`, `auth-permissions`, `model-patterns`, `never`, `workflow-tdd`),
Context7 Django 5.2 & DRF, `rbac-design.md`, `database-erd-logical.md`,
`api-boundaries.md`, and `PHASE-01.md` §1.06.

---

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.