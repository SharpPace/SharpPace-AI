# Phase 5 — Core REST API: consolidated proposal (Part 2 of 2)

**Status:** APPROVED FOR MANUAL INCORPORATION (Part 2 approved by the project owner on 2026-12-10, with corrections C-1 to C-8 and the Context7 fallback in section 2.1). Scope and O-1 to O-6 approved 2026-12-10. RED tests written and run (section 5). Full application code below (section 6).
**Source:** `docs/engineering/Master-Development-Roadmap.md` (Phase 5), `docs/engineering/phases/phase-05-core-rest-api/PHASE-05.md`, `CLAUDE.md` §4, §5a, §6, §8a.
**Granularity:** one consolidated proposal for the phase (owner decision, 2026-12-10).
**Part 1:** scope, sources and per-task analysis are in the earlier version of this file, superseded here where section 2 lists a correction.

---

## 1. Owner decisions

| Ref | Decision | Status |
|---|---|---|
| P5-S1 | Tasks 5.06 to 5.10 deferred to their owning phases (7, 9, 9, 9, 8). | Approved 2026-12-10 |
| P5-E1 | Project response shape kept: errors `{"detail", "code"}` for domain errors (R1); DRF's own errors carry `detail` only; success bodies are serializer data; lists use `core.pagination.StandardPagination`. | Approved 2026-12-10 |
| P5-G1 | One consolidated proposal for Phase 5. | Approved 2026-12-10 |
| O-1 | Organisation settings deferred (needs a migration and its own proposal). | Approved as recommended |
| O-2 | Membership PATCH accepts `{"status": "active"}` only (reinstate). | Approved as recommended |
| O-3 | Resume agent added (permission `agents.pause`). | Approved as recommended |
| O-4 | Domain audit events visible only with the view permission for their entity type. | Approved as recommended |
| O-5 | Tenant write throttle `60/min` per user per tenant (scope `tenant_write`). | Approved as recommended |
| O-6 | Context7 not connected in this session. Verification fallback in section 2. | Approved as recommended |

## 2. Sources consulted and corrections

### 2.1 Sources (CLAUDE.md §8a)

| Source | What it says | Result |
|---|---|---|
| `amos-remote` `list_doc_sources` | Lists AmosDrf, AmosFastapi, AmosFrontend, AmosLanggraph, AmosMobile, AmosMui, AmosProduction, AmosTerraform. | Reachable. |
| AmosDrf `amos-drf-response-envelope.md` | OneUp `{ok, message, results}`. Rule: match a sibling view first. | **Not adopted** (P5-E1). Recorded as a rejected recommendation. |
| AmosDrf `amos-drf-new-endpoint-checklist.md` | Order: read, plan, wait, red tests, model, serializers, service, view, routes, cache, green, verify. | Followed. No model changes are needed; all models exist (4.01 to 4.03, 3.01 to 3.12). |
| AmosDrf `amos-drf-filtering-pagination.md` | One FilterSet per resource; filter backends and pagination stated per view. | Pagination adopted on list views. **No FilterSet added in Phase 5**: no list in scope needs filters yet. Stated in `api-conventions.md`. |
| AmosDrf `amos-drf-rbac-org-scoping.md` | Tenant filter in `get_queryset`; cross-tenant object is 404 not 403; related PKs and organisation taken from request context. | Adopted. Implemented through existing `get_tenant_object_or_404` (3.09) and `HasTenantPermission` (3.11). The OneUp `Member` and `ROLE_PERMISSIONS` model is **not** adopted: the project uses `TenantRole` and `RolePermissionGrant` (Phase 3 approved design). |
| Project code | `organisations/views.py`, `organisations/services.py`, `permissions/services.py`, `permissions/catalogue.py`, `agents/services.py`, `audit/services.py`, `core/exceptions.py`, `core/pagination.py`, `core/tenancy.py`, `core/permissions.py`, `core/authorization.py`, `app_settings/settings/base.py`. | Read in full where edited. Signatures quoted below were checked against these files. |
| Context7 (Django 5.2, DRF) | **Not queried.** Context7 requires authentication and is not connected in this session. | **Fallback applied (O-6):** versions pinned in `backend/app/requirements/base.txt` (Django 5.2.20, djangorestframework 3.18.3, drf-spectacular 0.30.0). API use is limited to constructs already used in the approved Phase 3 code (`SimpleRateThrottle`, `GenericViewSet`, `@action`, `SimpleRouter`, `ListAPIView`). **Before incorporation the owner should run a Context7 check of `SimpleRateThrottle.get_cache_key` and `@action(url_name=...)` at 5.2.20 / 3.18.3, or accept the fallback.** |

### 2.2 Corrections to Part 1

| # | Part 1 said | Part 2 says | Reason |
|---|---|---|---|
| C-1 | Organisation update gated on `members.update`. | Gated on **active ownership** (`is_protected_owner`). Non-owners get 403. | The catalogue has no organisation-profile key, and `members.update` is about members. Adding a catalogue key is a seed migration, out of scope. |
| C-2 | Invalid agent transitions return 409. | Return **400** `validation_error`. 409 is reserved for uniqueness and ownership clashes. | The approved 4.03 services raise `DomainValidationError` (400). Their behaviour is kept, not changed. |
| C-3 | Throttle is a `ScopedRateThrottle` subclass. | Throttle is a **`SimpleRateThrottle`** subclass. | `ScopedRateThrottle` reads its scope from the view attribute `throttle_scope`, so a class attribute would be ignored. `SimpleRateThrottle` takes the scope from the class and returns no cache key for safe methods. |
| C-4 | Role permission replacement checked only the grantor's delegable keys. | Non-delegable keys (`permissions.assign`, `roles.assign`, `billing.*`) are refused **for every caller, owners included**. Other keys must be held and delegable. | Owners were able to grant `billing.manage` through the API. |
| C-5 | Domain audit visibility not defined per entity. | Map `{"agent": "agents.view"}`. Any entity type not in the map is hidden. | O-4. Default-deny for unknown entity types. |
| C-6 | `make_owner` gave ownership with no permissions. | `make_owner` (test helper only) gives every catalogue permission through one role, as the owner system role does. | Without it, owner tests failed on 403 before reaching the rule under test. |
| C-7 | Duplicate role key checked case-insensitively; test sent `DUPLICATE`. | Key format rule is lowercase only, so `DUPLICATE` is 400. The duplicate test now sends the exact existing key. The database constraint `Lower(role_key)` still guards case-insensitive duplicates. | The format rule and the duplicate check are separate; the test had mixed them. |
| C-8 | Role and member changes did not refresh cached permissions. | Role grant replacement bumps `authorization_version` on each active assignee. | Cached capability documents must not outlive a grant change. |

## 3. Per-task scope (approved)

| Task | In Phase 5 | Routes (all under `/api/v1/`) | Reuses |
|---|---|---|---|
| 5.01 | Conventions document; shared throttle. | — | `StandardPagination`, `custom_exception_handler`, `SessionAuthentication` |
| 5.02 | Create, retrieve, update organisation. List exists (3.14). Settings deferred (O-1). | `POST organisations/`, `GET organisations/current/`, `PATCH organisations/current/` | `grant_ownership`, `instantiate_system_roles`, `assign_role` |
| 5.03 | Retrieve, suspend, remove, reinstate (O-2). Invite and accept exist (3.14). | `GET/PATCH organisations/members/{id}/`, `POST .../suspend/`, `POST .../remove/`, `POST .../roles/`, `POST .../roles/{role}/revoke/` | `suspend_membership`, `revoke_membership`, `assign_role`, `revoke_role` |
| 5.04 | List, create custom, update, set permissions. Assign and revoke are on member routes. | `GET/POST roles/`, `PATCH roles/{id}/`, `PUT roles/{id}/permissions/` | `delegable_permission_keys`, `DELEGABLE_KEYS` |
| 5.05 | Create, retrieve, update, list, versions (list, create, publish), pause, resume (O-3), archive. | `GET/POST agents/`, `GET/PATCH agents/{id}/`, `GET/POST agents/{id}/versions/`, `POST agents/{id}/versions/{v}/publish/`, `POST agents/{id}/pause|resume|archive/` | `pause`, `resume`, `archive`, `publish_version`, `create_draft_version` |
| 5.11 | Read-only audit lists (O-4). | `GET audit/authorization-events/`, `GET audit/domain-events/` | `AuthorizationAuditEvent`, `DomainAuditEvent` |
| 5.12 | Security tests (test plan in section 5); rate limit (O-5). | — | `TenantWriteThrottle` |

Deferred: 5.06 (Phase 7), 5.07 to 5.09 (Phase 9), 5.10 (Phase 8). Organisation settings (O-1).

## 4. Files

### 4.1 New files

| Path | Task | Why new (CLAUDE.md §5a) |
|---|---|---|
| `docs/engineering/architecture/api-conventions.md` | 5.01 | Documentation. Section 6.19. |
| `core/throttles.py` | 5.12 | Shared; `user/throttles.py` is user-specific and must not be imported by core. |
| `organisations/organisation_services.py` | 5.02 | `organisations/services.py` (364 lines) holds invitation and ownership rules. Organisation lifecycle is a separate concern. Existing callers unchanged. |
| `organisations/membership_services.py` | 5.03 | Reinstatement is new. Suspend and remove already exist in `services.py` and are called from there. |
| `permissions/role_services.py` | 5.04 | `permissions/services.py` (371 lines) is the authorization engine. Role CRUD and grant replacement are separate. |
| `permissions/serializers.py`, `permissions/views.py`, `permissions/urls.py` | 5.04 | The permissions app has no API layer. |
| `agents/management_services.py` | 5.05 | Create and update are not lifecycle transitions. `agents/services.py` holds the audited state machine. |
| `agents/serializers.py`, `agents/views.py`, `agents/urls.py` | 5.05 | No API layer exists for `agents`. |
| `audit/serializers.py`, `audit/views.py`, `audit/urls.py` | 5.11 | No API layer exists for `audit`. |

### 4.2 Modified files

| Path | Change |
|---|---|
| `core/authorization.py` | Adds lazy facade functions for the permissions and role services. Existing functions unchanged. |
| `organisations/serializers.py` | Adds serializers. Existing ones unchanged. |
| `organisations/views.py` | Adds create, current organisation, member retrieve, reinstate, suspend, remove, role assign and revoke. `MemberViewSet` moves from class-level `permission_classes` to `get_permissions` (same permission keys, same list behaviour). |
| `organisations/urls.py` | Adds routes. |
| `app_settings/urls.py` | Mounts `permissions`, `agents`, `audit`. |
| `app_settings/settings/base.py` | One key added to `DEFAULT_THROTTLE_RATES` (section 6.21). |

### 4.3 Boundary check

No domain app imports another domain app's models. Cross-app calls go through `core/authorization.py` (lazy imports, the Phase 3 pattern) or `core/permissions.py`. `core/tests/test_app_structure.py` scans for model imports and must still pass.

## 5. Test results (RED, CLAUDE.md §4 steps 4 and 5)

Tests are in the repo. Application code is not yet written, so the RED state is expected.

| Test module | Tests |
|---|---|
| `organisations/tests/test_phase5_organisation_api.py` | 31 |
| `permissions/tests/test_phase5_role_api.py` | 23 |
| `agents/tests/test_phase5_agent_api.py` | 23 |
| `audit/tests/test_phase5_audit_api.py` | 10 |
| `core/tests/test_phase5_api_conventions.py` | 22 (18 parametrised route-name checks, 4 convention checks) |
| **Total** | **109** |

Shared helpers: `core/tests/api_test_helpers.py` (new). `organisations/tests/api_helpers.py` now imports `signed_in_client` and `acting_as` from it, with its URL constants unchanged.

**Command:** `python -m pytest <five modules> -q --no-cov` from `backend/app/`, with the host environment from `scripts/run-backend-tests.ps1` (Compose Postgres on 127.0.0.1:5433). The run used the venv Python directly because the script's `-File` form rejected the test paths.

**Result: 106 failed, 3 passed, 0 errors. Database: Compose Postgres, healthy.**

| Failure reason (count) | Meaning |
|---|---|
| Status 404 or 405 from an unwired route (68) | Expected. No route exists yet. |
| Response body is HTML, so `response.json()` raises `ValueError` (14) | Expected. Same cause as above: the 404 page is HTML. |
| `NoReverseMatch` (18) | Expected. Route names are not defined yet. |
| `ImportError` (1): `core.throttles` | Expected. Module not written. |
| `FileNotFoundError` (1): `docs/engineering/architecture/api-conventions.md` | Expected. Document not written. |
| `KeyError` / `DoesNotExist` (4) | Secondary. Each follows a 404 or 405 response, with no body to read. |

**Passing (3), kept deliberately as guards on existing behaviour:**
- `test_create_organisation_requires_authentication`: anonymous POST gets 403 today, and must keep doing so.
- `test_members_list_is_unchanged_for_a_viewer`: 3.14 list behaviour must not change.
- Route-name check for `organisation-list`: the 3.14 route exists.

Vacuous passes found in the first run (missing route returns 404, and the test only checked for 404 or "nothing changed") were tightened to assert the status code and the `code` field. They now fail for the right reason.

## 6. Full code

Every application file that the owner would incorporate is written out in full below. Files marked "full" replace the existing file. Files marked "new" are created.

### 6.1 `core/throttles.py` (new)

```python
"""Shared throttle classes (Task 5.12).

`TenantWriteThrottle` limits unsafe requests per user per tenant. Safe methods are never
throttled. The rate comes from REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["tenant_write"].
"""

from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import SimpleRateThrottle


class TenantWriteThrottle(SimpleRateThrottle):
    scope = "tenant_write"

    def get_cache_key(self, request, view):
        if request.method in SAFE_METHODS:
            return None
        membership = getattr(request, "membership", None)
        ident = membership.public_id if membership is not None else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


TENANT_WRITE_THROTTLES = [TenantWriteThrottle]
```

### 6.2 `core/authorization.py` (full, modified)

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


# --- Phase 5 (Tasks 5.02 to 5.04): role and membership facades -----------------------


def tenant_roles_queryset():
    from permissions.models import TenantRole  # noqa: PLC0415

    return TenantRole.objects.all()


def instantiate_system_roles(organisation):
    from permissions.services import instantiate_system_roles as _f  # noqa: PLC0415

    return _f(organisation)


def assign_role(**kwargs):
    from permissions.services import assign_role as _f  # noqa: PLC0415

    return _f(**kwargs)


def revoke_role(**kwargs):
    from permissions.services import revoke_role as _f  # noqa: PLC0415

    return _f(**kwargs)


def delegable_permission_keys(grantor_membership):
    from permissions.services import delegable_permission_keys as _f  # noqa: PLC0415

    return _f(grantor_membership)


def create_custom_role(**kwargs):
    from permissions.role_services import create_custom_role as _f  # noqa: PLC0415

    return _f(**kwargs)


def update_custom_role(**kwargs):
    from permissions.role_services import update_custom_role as _f  # noqa: PLC0415

    return _f(**kwargs)


def replace_role_permissions(**kwargs):
    from permissions.role_services import replace_role_permissions as _f  # noqa: PLC0415

    return _f(**kwargs)
```

### 6.3 `organisations/organisation_services.py` (new)

```python
"""Organisation lifecycle services (Task 5.02).

Create and rename an organisation. Invitations, membership changes and ownership
transfer stay in organisations/services.py (3.02 to 3.12).
"""

from django.db import IntegrityError, transaction
from django.utils import timezone

from core import authorization
from core.audit import record_domain_event
from core.exceptions import DomainConflictError, DomainPermissionError
from organisations.models import Organisation, OrganisationMembership
from organisations.services import grant_ownership, is_protected_owner

SLUG_IN_USE_MESSAGE = "That organisation slug is already in use."


@transaction.atomic
def create_organisation(*, name, slug, creator):
    """Create the organisation, make the creator an active owner, and instantiate system roles."""
    if Organisation.objects.filter(slug__iexact=slug).exists():
        raise DomainConflictError(SLUG_IN_USE_MESSAGE)
    try:
        with transaction.atomic():
            organisation = Organisation.objects.create(name=name, slug=slug, created_by=creator)
    except IntegrityError:
        raise DomainConflictError(SLUG_IN_USE_MESSAGE) from None

    membership = OrganisationMembership.objects.create(
        organisation=organisation,
        user=creator,
        status=OrganisationMembership.Status.ACTIVE,
        joined_at=timezone.now(),
    )
    authorization.instantiate_system_roles(organisation)
    owner_role = authorization.tenant_roles_queryset().get(
        organisation=organisation, role_key="owner", is_system=True
    )
    authorization.assign_role(
        membership=membership,
        role=owner_role,
        granted_by=membership,
        actor_is_owner=True,
    )
    grant_ownership(organisation=organisation, membership=membership)
    record_domain_event(
        event_type="organisation.created",
        entity_type="organisation",
        entity_ref=str(organisation.public_id),
        organisation_id=organisation.id,
        actor_user_id=creator.pk,
        actor_membership_id=membership.pk,
        redacted_payload={"status": organisation.status},
    )
    return organisation, membership


@transaction.atomic
def update_organisation(*, organisation, actor_membership, name):
    """Rename the organisation. Only an active owner may do this (C-1)."""
    if not is_protected_owner(organisation, actor_membership):
        raise DomainPermissionError("Only an owner can change the organisation profile.")
    organisation.name = name
    organisation.save(update_fields=["name", "updated_at"])
    record_domain_event(
        event_type="organisation.updated",
        entity_type="organisation",
        entity_ref=str(organisation.public_id),
        organisation_id=organisation.id,
        actor_membership_id=actor_membership.pk,
        redacted_payload={"name_changed": True},
    )
    return organisation
```

### 6.4 `organisations/membership_services.py` (new)

```python
"""Membership reinstatement (Task 5.03, O-2).

Suspend and remove are in organisations/services.py (3.12). Reinstatement is the only
membership update the API exposes.
"""

from django.db import transaction

from core import authorization
from core.audit import record_authorization_event
from core.exceptions import DomainConflictError, DomainPermissionError
from organisations.models import OrganisationMembership
from organisations.services import _active_membership, _bump_membership_version


@transaction.atomic
def reinstate_membership(*, organisation, membership, actor):
    """Return a suspended membership to active. Needs members.update (C-1, O-2)."""
    actor_membership = _active_membership(organisation, actor)
    if actor_membership is None or not authorization.has_tenant_permission(
        membership=actor_membership, permission_key="members.update"
    ):
        raise DomainPermissionError("You cannot manage members of this organisation.")
    if membership.status != OrganisationMembership.Status.SUSPENDED:
        raise DomainConflictError("Only a suspended membership can be reinstated.")

    membership.status = OrganisationMembership.Status.ACTIVE
    membership.save(update_fields=["status", "updated_at"])
    _bump_membership_version(membership)
    record_authorization_event(
        event_type="membership.reinstated",
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="membership",
        target_ref=str(membership.public_id),
    )
    return membership
```

### 6.5 `organisations/serializers.py` (full, modified)

```python
"""Serializers for the organisations API (Tasks 3.14 and 5.02 to 5.03).

Serializers validate input and shape output only (CLAUDE.md section 5a).
"""

from rest_framework import serializers


class OrganisationMembershipSummarySerializer(serializers.Serializer):
    organisation_id = serializers.UUIDField(source="organisation.public_id", read_only=True)
    name = serializers.CharField(source="organisation.name", read_only=True)
    slug = serializers.CharField(source="organisation.slug", read_only=True)
    organisation_status = serializers.CharField(source="organisation.status", read_only=True)
    membership_status = serializers.CharField(source="status", read_only=True)
    joined_at = serializers.DateTimeField(read_only=True)


class OrganisationDetailSerializer(serializers.Serializer):
    organisation_id = serializers.UUIDField(source="public_id", read_only=True)
    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)


class OrganisationCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    slug = serializers.SlugField(max_length=64)


class OrganisationUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)


class MemberSerializer(serializers.Serializer):
    membership_id = serializers.UUIDField(source="public_id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    status = serializers.CharField(read_only=True)
    joined_at = serializers.DateTimeField(read_only=True)


class MemberStatusSerializer(serializers.Serializer):
    """Reinstatement only (O-2). Any other status is a 400."""

    status = serializers.ChoiceField(choices=["active"])


class MemberRoleAssignSerializer(serializers.Serializer):
    role_id = serializers.UUIDField()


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

### 6.6 `organisations/views.py` (full, modified)

```python
"""Views for the organisations API (Tasks 3.14 and 5.02 to 5.03).

Resource lists are viewsets. One-purpose endpoints are APIViews, each with explicit
authentication, permissions and an extend_schema annotation. Views only wire request,
permission, serializer and service together (CLAUDE.md section 5a). Business rules
live in organisations/services.py, organisation_services.py, membership_services.py,
and permissions/services.py.
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core import authorization
from core.permissions import IsActiveMember, require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from organisations.membership_services import reinstate_membership
from organisations.middleware import ACTIVE_ORG_SESSION_KEY
from organisations.models import Organisation, OrganisationInvitation, OrganisationMembership
from organisations.organisation_services import create_organisation, update_organisation
from organisations.serializers import (
    AcceptInvitationSerializer,
    InvitationCreateSerializer,
    InvitationSerializer,
    MemberRoleAssignSerializer,
    MemberSerializer,
    MemberStatusSerializer,
    OrganisationCreateSerializer,
    OrganisationDetailSerializer,
    OrganisationMembershipSummarySerializer,
    OrganisationUpdateSerializer,
    SelectOrganisationSerializer,
)
from organisations.services import (
    accept_invitation,
    create_invitation,
    is_protected_owner,
    revoke_invitation,
    revoke_membership,
    suspend_membership,
)

# Permission key per member action. Used for both the permission class and the scope filter.
MEMBER_ACTION_KEYS = {
    "list": "members.view",
    "retrieve": "members.view",
    "partial_update": "members.update",
    "suspend": "members.suspend",
    "remove": "members.remove",
}
MEMBER_ACTION_PERMISSIONS = {
    action_name: require_permission(key) for action_name, key in MEMBER_ACTION_KEYS.items()
}


class OrganisationMembershipViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """The caller's organisation memberships (API2), and organisation creation (5.02).

    A plain JSON list, not a paginated envelope (D3).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = TENANT_WRITE_THROTTLES
    pagination_class = None
    serializer_class = OrganisationMembershipSummarySerializer
    queryset = OrganisationMembership.objects.none()

    def get_queryset(self):
        """Return only the caller's memberships, with their organisations loaded."""
        return (
            OrganisationMembership.objects.select_related("organisation")
            .filter(user=self.request.user)
            .order_by("organisation__name")
        )

    @extend_schema(request=OrganisationCreateSerializer, responses={201: OrganisationDetailSerializer})
    def create(self, request):
        """Create an organisation with the caller as its active owner (5.02)."""
        serializer = OrganisationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        organisation, _membership = create_organisation(
            creator=request.user, **serializer.validated_data
        )
        return Response(OrganisationDetailSerializer(organisation).data, status=status.HTTP_201_CREATED)


class CurrentOrganisationView(APIView):
    """Retrieve or rename the active organisation (5.02). Rename needs active ownership (C-1)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveMember]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(request=None, responses={200: OrganisationDetailSerializer})
    def get(self, request):
        return Response(OrganisationDetailSerializer(request.organisation).data)

    @extend_schema(request=OrganisationUpdateSerializer, responses={200: OrganisationDetailSerializer})
    def patch(self, request):
        serializer = OrganisationUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        organisation = update_organisation(
            organisation=request.organisation,
            actor_membership=request.membership,
            name=serializer.validated_data.get("name", request.organisation.name),
        )
        return Response(OrganisationDetailSerializer(organisation).data)


class MemberViewSet(viewsets.GenericViewSet):
    """Members of the active organisation (5.03). Tenant-filtered, then scope-filtered (API5).

    `list` returns a plain JSON array (D3). Other actions return one member or 204.
    """

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    pagination_class = None
    serializer_class = MemberSerializer
    lookup_field = "public_id"
    queryset = OrganisationMembership.objects.none()

    def get_permissions(self):
        permission = MEMBER_ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def get_queryset(self):
        members = (
            OrganisationMembership.objects.select_related("user")
            .filter(organisation=self.request.organisation)
            .order_by("-created_at")
        )
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=MEMBER_ACTION_KEYS.get(self.action, "members.view"),
            queryset=members,
        )

    def _get_member(self, public_id):
        member = get_tenant_object_or_404(
            self.get_queryset(), self.request.organisation, public_id=public_id
        )
        self.check_object_permissions(self.request, member)
        return member

    def list(self, request):
        return Response(MemberSerializer(self.get_queryset(), many=True).data)

    def retrieve(self, request, public_id=None):
        return Response(MemberSerializer(self._get_member(public_id)).data)

    def partial_update(self, request, public_id=None):
        """Reinstate a suspended member (O-2). The only accepted status is `active`."""
        member = self._get_member(public_id)
        serializer = MemberStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = reinstate_membership(
            organisation=request.organisation, membership=member, actor=request.user
        )
        return Response(MemberSerializer(member).data)

    @action(detail=True, methods=["post"])
    def suspend(self, request, public_id=None):
        member = self._get_member(public_id)
        suspend_membership(organisation=request.organisation, membership=member, actor=request.user)
        member.refresh_from_db()
        return Response(MemberSerializer(member).data)

    @action(detail=True, methods=["post"])
    def remove(self, request, public_id=None):
        member = self._get_member(public_id)
        revoke_membership(organisation=request.organisation, membership=member, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MemberRoleAssignView(APIView):
    """Assign a tenant role to a member (5.04). Needs roles.assign."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("roles.assign")]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=MemberRoleAssignSerializer, responses={201: OpenApiTypes.OBJECT})
    @method_decorator(csrf_protect)
    def post(self, request, public_id):
        member = get_tenant_object_or_404(
            OrganisationMembership.objects.select_related("user"),
            request.organisation,
            public_id=public_id,
        )
        serializer = MemberRoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = get_tenant_object_or_404(
            authorization.tenant_roles_queryset(),
            request.organisation,
            public_id=serializer.validated_data["role_id"],
        )
        authorization.assign_role(
            membership=member,
            role=role,
            granted_by=request.membership,
            actor_is_owner=is_protected_owner(request.organisation, request.membership),
        )
        body = {"role_id": str(role.public_id), "role_key": role.role_key, "role_name": role.name}
        return Response(body, status=status.HTTP_201_CREATED)


class MemberRoleRevokeView(APIView):
    """Revoke a direct role assignment from a member (5.04). Needs roles.assign."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("roles.assign")]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=None, responses={204: None})
    @method_decorator(csrf_protect)
    def post(self, request, public_id, role_public_id):
        member = get_tenant_object_or_404(
            OrganisationMembership.objects.select_related("user"),
            request.organisation,
            public_id=public_id,
        )
        role = get_tenant_object_or_404(
            authorization.tenant_roles_queryset(),
            request.organisation,
            public_id=role_public_id,
        )
        authorization.revoke_role(
            membership=member,
            role=role,
            actor=request.membership,
            actor_is_owner=is_protected_owner(request.organisation, request.membership),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class SelectOrganisationView(APIView):
    """Set the active organisation in the session when the caller is an active member (API3)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=SelectOrganisationSerializer, responses={200: OpenApiTypes.OBJECT})
    @method_decorator(csrf_protect)
    def post(self, request):
        """Return 200 with the capability document, or 404 for any ineligible target."""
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
    """Return the caller's permission document for the active organisation (API4)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, IsActiveMember]
    http_method_names = ["get", "head", "options"]

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        """Return the capability document for the request's active membership."""
        return Response(authorization.get_capability_document(request.membership))


class InvitationCreateView(APIView):
    """Create an invitation and return its raw token once (API6)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=InvitationCreateSerializer, responses={201: InvitationSerializer})
    @method_decorator(csrf_protect)
    def post(self, request):
        """Return 201 with the invitation and the raw token, with no-store headers."""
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
    """Accept an invitation with its token. Needs only a signed-in account (API6, S5)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["post", "head", "options"]

    @extend_schema(
        request=AcceptInvitationSerializer,
        responses={201: OrganisationMembershipSummarySerializer},
    )
    @method_decorator(csrf_protect)
    def post(self, request):
        """Return 201 with the new active membership."""
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = accept_invitation(
            raw_token=serializer.validated_data["token"],
            user=request.user,
        )
        return Response(
            OrganisationMembershipSummarySerializer(membership).data,
            status=status.HTTP_201_CREATED,
        )


class InvitationRevokeView(APIView):
    """Revoke a pending invitation in the active organisation (API6, S6)."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.invite")]
    throttle_classes = TENANT_WRITE_THROTTLES
    http_method_names = ["post", "head", "options"]

    @extend_schema(request=None, responses={204: None})
    @method_decorator(csrf_protect)
    def post(self, request, public_id):
        """Return 204. A foreign-tenant id and a missing id both return the same 404 (D6)."""
        invitation = get_tenant_object_or_404(
            OrganisationInvitation.objects.all(),
            request.organisation,
            public_id=public_id,
        )
        revoke_invitation(invitation=invitation, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)
```

### 6.7 `organisations/urls.py` (full, modified)

```python
"""URL routes for the organisations API (Tasks 3.14 and 5.02 to 5.04).

Resource lists are viewsets registered on a SimpleRouter (D1). One-purpose endpoints are
plain paths with explicit names, placed beside the router (Amos DRF urls-routing).
"""

from django.urls import path
from rest_framework.routers import SimpleRouter

from organisations.views import (
    CapabilitiesView,
    CurrentOrganisationView,
    InvitationAcceptView,
    InvitationCreateView,
    InvitationRevokeView,
    MemberRoleAssignView,
    MemberRoleRevokeView,
    MemberViewSet,
    OrganisationMembershipViewSet,
    SelectOrganisationView,
)

router = SimpleRouter()
router.register("organisations", OrganisationMembershipViewSet, basename="organisation")
router.register("organisations/members", MemberViewSet, basename="organisation-member")

urlpatterns = router.urls + [
    path("organisations/select/", SelectOrganisationView.as_view(), name="organisation-select"),
    path(
        "organisations/capabilities/",
        CapabilitiesView.as_view(),
        name="organisation-capabilities",
    ),
    path("organisations/current/", CurrentOrganisationView.as_view(), name="organisation-current"),
    path(
        "organisations/invitations/",
        InvitationCreateView.as_view(),
        name="invitation-create",
    ),
    path(
        "organisations/invitations/accept/",
        InvitationAcceptView.as_view(),
        name="invitation-accept",
    ),
    path(
        "organisations/invitations/<uuid:public_id>/revoke/",
        InvitationRevokeView.as_view(),
        name="invitation-revoke",
    ),
    path(
        "organisations/members/<uuid:public_id>/roles/",
        MemberRoleAssignView.as_view(),
        name="member-role-assign",
    ),
    path(
        "organisations/members/<uuid:public_id>/roles/<uuid:role_public_id>/revoke/",
        MemberRoleRevokeView.as_view(),
        name="member-role-revoke",
    ),
]
```

### 6.8 `permissions/role_services.py` (new)

```python
"""Role management services (Task 5.04).

Custom role creation, update and grant replacement. Assignment and revocation are in
permissions/services.py (3.06). Views reach these through core/authorization.py.
"""

from django.db import IntegrityError, transaction

from core.audit import record_authorization_event
from core.exceptions import DomainConflictError, DomainPermissionError, DomainValidationError
from permissions.catalogue import DELEGABLE_KEYS
from permissions.models import MembershipRole, PermissionDefinition, RolePermissionGrant, TenantRole
from permissions.scopes import Scope
from permissions.services import _bump_authorization_version, delegable_permission_keys

DUPLICATE_KEY_MESSAGE = "A role with that key already exists."
SYSTEM_ROLE_MESSAGE = "System roles cannot be edited."


@transaction.atomic
def create_custom_role(*, organisation, name, role_key, description="", actor_membership):
    """Create a non-system role. The key is unique per tenant, case-insensitively."""
    if TenantRole.objects.filter(organisation=organisation, role_key__iexact=role_key).exists():
        raise DomainConflictError(DUPLICATE_KEY_MESSAGE)
    try:
        with transaction.atomic():
            role = TenantRole.objects.create(
                organisation=organisation,
                name=name,
                role_key=role_key,
                description=description,
                is_system=False,
            )
    except IntegrityError:
        raise DomainConflictError(DUPLICATE_KEY_MESSAGE) from None
    record_authorization_event(
        event_type="role.created",
        organisation=organisation,
        actor_membership=actor_membership,
        target_type="role",
        target_ref=str(role.public_id),
        context={"role_key": role.role_key},
    )
    return role


@transaction.atomic
def update_custom_role(*, role, actor_membership, name=None, description=None):
    """Rename or redescribe a custom role. System roles are not editable (409)."""
    if role.is_system:
        raise DomainConflictError(SYSTEM_ROLE_MESSAGE)
    if name is not None:
        role.name = name
    if description is not None:
        role.description = description
    role.version += 1
    role.save(update_fields=["name", "description", "version", "updated_at"])
    record_authorization_event(
        event_type="role.updated",
        organisation=role.organisation,
        actor_membership=actor_membership,
        target_type="role",
        target_ref=str(role.public_id),
        context={"role_key": role.role_key},
    )
    return role


@transaction.atomic
def replace_role_permissions(*, role, permission_keys, actor_membership):
    """Replace the role's grant set with `permission_keys` (C-4).

    Order of checks: system role, unknown key (400), non-delegable key (403, for every
    caller), key the grantor does not hold or may not delegate (403).
    """
    if role.is_system:
        raise DomainConflictError(SYSTEM_ROLE_MESSAGE)

    requested = set(permission_keys)
    definitions = {
        definition.permission_key: definition
        for definition in PermissionDefinition.objects.filter(
            permission_key__in=requested, is_active=True
        )
    }
    unknown = requested - definitions.keys()
    if unknown:
        raise DomainValidationError(f"Unknown permission key: {sorted(unknown)[0]}.")
    if not requested <= DELEGABLE_KEYS:
        raise DomainPermissionError("A permission in this list cannot be delegated.")
    if not requested <= delegable_permission_keys(actor_membership):
        raise DomainPermissionError("You cannot grant permissions you do not hold.")

    RolePermissionGrant.objects.filter(role=role).delete()
    RolePermissionGrant.objects.bulk_create(
        [
            RolePermissionGrant(
                organisation=role.organisation,
                role=role,
                permission=definitions[key],
                data_scope=Scope.TENANT,
            )
            for key in sorted(requested)
        ]
    )
    role.version += 1
    role.save(update_fields=["version", "updated_at"])

    # C-8: effective grants changed, so cached capability documents must be invalidated.
    for assignment in MembershipRole.objects.filter(
        role=role, status=MembershipRole.Status.ACTIVE
    ).select_related("membership"):
        _bump_authorization_version(assignment.membership)

    record_authorization_event(
        event_type="role.permissions_replaced",
        organisation=role.organisation,
        actor_membership=actor_membership,
        target_type="role",
        target_ref=str(role.public_id),
        context={"role_key": role.role_key, "permission_count": len(requested)},
    )
    return role
```

### 6.9 `permissions/serializers.py` (new)

```python
"""Serializers for the role API (Task 5.04)."""

from rest_framework import serializers

ROLE_KEY_PATTERN = r"^[a-z][a-z0-9-]{1,63}$"


class RoleSerializer(serializers.Serializer):
    role_id = serializers.UUIDField(source="public_id", read_only=True)
    role_key = serializers.CharField(read_only=True)
    name = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    is_system = serializers.BooleanField(read_only=True)
    status = serializers.CharField(read_only=True)


class RoleCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    role_key = serializers.RegexField(ROLE_KEY_PATTERN, max_length=64)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class RoleUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    description = serializers.CharField(max_length=255, required=False, allow_blank=True)


class RolePermissionsSerializer(serializers.Serializer):
    permission_keys = serializers.ListField(
        child=serializers.CharField(max_length=100),
        allow_empty=True,
        max_length=200,
    )
```

### 6.10 `permissions/views.py` (new)

```python
"""Role API views (Task 5.04). Views wire request, permission, serializer and service together."""

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from core import authorization
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES
from permissions.models import TenantRole
from permissions.role_services import (
    create_custom_role,
    replace_role_permissions,
    update_custom_role,
)
from permissions.serializers import (
    RoleCreateSerializer,
    RolePermissionsSerializer,
    RoleSerializer,
    RoleUpdateSerializer,
)

ACTION_KEYS = {
    "list": "roles.view",
    "create": "roles.create",
    "partial_update": "roles.update",
    "set_permissions": "permissions.assign",
}
ACTION_PERMISSIONS = {name: require_permission(key) for name, key in ACTION_KEYS.items()}


class RoleViewSet(viewsets.GenericViewSet):
    """Tenant roles: list, create custom, update custom, set permissions (5.04)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = RoleSerializer
    lookup_field = "public_id"
    queryset = TenantRole.objects.none()

    def get_permissions(self):
        permission = ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def get_queryset(self):
        roles = TenantRole.objects.filter(organisation=self.request.organisation).order_by("role_key")
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=ACTION_KEYS.get(self.action, "roles.view"),
            queryset=roles,
        )

    def _get_role(self, public_id):
        role = get_tenant_object_or_404(self.get_queryset(), self.request.organisation, public_id=public_id)
        self.check_object_permissions(self.request, role)
        return role

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(RoleSerializer(page, many=True).data)

    def create(self, request):
        serializer = RoleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = create_custom_role(
            organisation=request.organisation,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(RoleSerializer(role).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, public_id=None):
        role = self._get_role(public_id)
        serializer = RoleUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        role = update_custom_role(role=role, actor_membership=request.membership, **serializer.validated_data)
        return Response(RoleSerializer(role).data)

    @action(detail=True, methods=["put"], url_path="permissions", url_name="permissions")
    def set_permissions(self, request, public_id=None):
        role = self._get_role(public_id)
        serializer = RolePermissionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = replace_role_permissions(
            role=role,
            permission_keys=serializer.validated_data["permission_keys"],
            actor_membership=request.membership,
        )
        return Response(RoleSerializer(role).data)
```

### 6.11 `permissions/urls.py` (new)

```python
"""URL routes for the role API (Task 5.04). Mounted under api/v1/ in app_settings/urls.py."""

from rest_framework.routers import SimpleRouter

from permissions.views import RoleViewSet

router = SimpleRouter()
router.register("roles", RoleViewSet, basename="role")

urlpatterns = router.urls
```

### 6.12 `agents/management_services.py` (new)

```python
"""Agent create and update services (Task 5.05).

Lifecycle transitions (publish, pause, resume, archive) and versions are in
agents/services.py (4.02, 4.03) and are called from the views, not reimplemented here.
"""

from django.db import IntegrityError, transaction

from agents.models import Agent
from agents.services import _audit, _lock_agent
from core.exceptions import DomainConflictError, DomainValidationError

NAME_IN_USE_MESSAGE = "An agent with that name already exists."


@transaction.atomic
def create_agent(*, organisation, name, actor, actor_membership, description="", agent_type=Agent.AgentType.SUPPORT):
    """Create a draft agent. Name is unique per tenant."""
    if Agent.objects.filter(organisation=organisation, name=name).exists():
        raise DomainConflictError(NAME_IN_USE_MESSAGE)
    try:
        with transaction.atomic():
            agent = Agent.objects.create(
                organisation=organisation,
                name=name,
                description=description,
                agent_type=agent_type,
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError:
        raise DomainConflictError(NAME_IN_USE_MESSAGE) from None
    _audit(agent, "agent.created", actor, actor_membership)
    return agent


@transaction.atomic
def update_agent(agent, *, actor, actor_membership, name=None, description=None):
    """Change name or description. Configuration goes through versions (4.02), not here."""
    agent = _lock_agent(agent)
    if agent.status == Agent.Status.ARCHIVED:
        raise DomainValidationError("An archived agent cannot be changed.")
    if name is not None:
        if Agent.objects.filter(organisation_id=agent.organisation_id, name=name).exclude(pk=agent.pk).exists():
            raise DomainConflictError(NAME_IN_USE_MESSAGE)
        agent.name = name
    if description is not None:
        agent.description = description
    agent.updated_by = actor
    agent.save(update_fields=["name", "description", "updated_by", "updated_at"])
    _audit(agent, "agent.updated", actor, actor_membership)
    return agent
```

### 6.13 `agents/serializers.py` (new)

```python
"""Serializers for the agent API (Task 5.05)."""

from rest_framework import serializers

from agents.models import Agent


class AgentSerializer(serializers.Serializer):
    agent_id = serializers.UUIDField(source="public_id", read_only=True)
    name = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    agent_type = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    config_version = serializers.IntegerField(read_only=True)


class AgentCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    agent_type = serializers.ChoiceField(choices=Agent.AgentType.choices, default=Agent.AgentType.SUPPORT)


class AgentUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(required=False, allow_blank=True)


class AgentVersionSerializer(serializers.Serializer):
    version_id = serializers.UUIDField(source="public_id", read_only=True)
    version_number = serializers.IntegerField(read_only=True)
    publication_status = serializers.CharField(read_only=True)
    configuration = serializers.JSONField(read_only=True)
    published_at = serializers.DateTimeField(read_only=True)


class AgentVersionCreateSerializer(serializers.Serializer):
    configuration = serializers.JSONField()
```

### 6.14 `agents/views.py` (new)

```python
"""Agent API views (Task 5.05). Views wire request, permission, serializer and service together.

Lifecycle and version rules are in agents/services.py (4.02, 4.03). Tenant scope is
applied in get_queryset (Phase 3 scoping, CLAUDE.md section 6).
"""

from rest_framework import status, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from agents import services as agent_services
from agents.management_services import create_agent, update_agent
from agents.models import Agent, AgentVersion
from agents.serializers import (
    AgentCreateSerializer,
    AgentSerializer,
    AgentUpdateSerializer,
    AgentVersionCreateSerializer,
    AgentVersionSerializer,
)
from core import authorization
from core.permissions import require_permission
from core.tenancy import get_tenant_object_or_404
from core.throttles import TENANT_WRITE_THROTTLES

ACTION_KEYS = {
    "list": "agents.view",
    "retrieve": "agents.view",
    "create": "agents.create",
    "partial_update": "agents.configure",
    "pause": "agents.pause",
    "resume": "agents.pause",
    "archive": "agents.configure",
}
ACTION_PERMISSIONS = {name: require_permission(key) for name, key in ACTION_KEYS.items()}

VERSION_READ = require_permission("agents.view")
VERSION_WRITE = require_permission("agents.configure")
VERSION_PUBLISH = require_permission("agents.publish")


class AgentViewSet(viewsets.GenericViewSet):
    """Agents of the active organisation (5.05)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = AgentSerializer
    lookup_field = "public_id"
    queryset = Agent.objects.none()

    def get_permissions(self):
        permission = ACTION_PERMISSIONS.get(self.action)
        return [IsAuthenticated(), permission()] if permission else [IsAuthenticated()]

    def get_queryset(self):
        agents = Agent.objects.filter(organisation=self.request.organisation).order_by("name")
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key=ACTION_KEYS.get(self.action, "agents.view"),
            queryset=agents,
        )

    def _get_agent(self, public_id):
        agent = get_tenant_object_or_404(self.get_queryset(), self.request.organisation, public_id=public_id)
        self.check_object_permissions(self.request, agent)
        return agent

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(AgentSerializer(page, many=True).data)

    def create(self, request):
        serializer = AgentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        agent = create_agent(
            organisation=request.organisation,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(AgentSerializer(agent).data, status=status.HTTP_201_CREATED)

    def retrieve(self, request, public_id=None):
        return Response(AgentSerializer(self._get_agent(public_id)).data)

    def partial_update(self, request, public_id=None):
        agent = self._get_agent(public_id)
        serializer = AgentUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        agent = update_agent(
            agent,
            actor=request.user,
            actor_membership=request.membership,
            **serializer.validated_data,
        )
        return Response(AgentSerializer(agent).data)

    @action(detail=True, methods=["post"])
    def pause(self, request, public_id=None):
        agent = agent_services.pause(
            self._get_agent(public_id), actor=request.user, actor_membership=request.membership
        )
        return Response(AgentSerializer(agent).data)

    @action(detail=True, methods=["post"])
    def resume(self, request, public_id=None):
        agent = agent_services.resume(
            self._get_agent(public_id), actor=request.user, actor_membership=request.membership
        )
        return Response(AgentSerializer(agent).data)

    @action(detail=True, methods=["post"])
    def archive(self, request, public_id=None):
        agent = agent_services.archive(
            self._get_agent(public_id), actor=request.user, actor_membership=request.membership
        )
        return Response(AgentSerializer(agent).data)


def _tenant_agent(request, public_id):
    """Tenant-scoped agent lookup for the version routes. Missing or foreign is 404."""
    return get_tenant_object_or_404(Agent.objects.all(), request.organisation, public_id=public_id)


class AgentVersionListCreateView(GenericAPIView):
    """List (agents.view) or create a draft version (agents.configure) for one agent (4.02)."""

    authentication_classes = [SessionAuthentication]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = AgentVersionSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        permission = VERSION_READ if self.request.method == "GET" else VERSION_WRITE
        return [IsAuthenticated(), permission()]

    def get(self, request, public_id):
        agent = _tenant_agent(request, public_id)
        page = self.paginate_queryset(AgentVersion.objects.filter(agent=agent).order_by("-version_number"))
        return self.get_paginated_response(AgentVersionSerializer(page, many=True).data)

    def post(self, request, public_id):
        agent = _tenant_agent(request, public_id)
        serializer = AgentVersionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = agent_services.create_draft_version(
            agent,
            configuration=serializer.validated_data["configuration"],
            created_by=request.user,
        )
        return Response(AgentVersionSerializer(version).data, status=status.HTTP_201_CREATED)


class AgentVersionPublishView(GenericAPIView):
    """Publish one version of one agent (4.03). Needs agents.publish."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, VERSION_PUBLISH]
    throttle_classes = TENANT_WRITE_THROTTLES
    serializer_class = AgentSerializer
    http_method_names = ["post", "head", "options"]

    def post(self, request, public_id, version_public_id):
        agent = _tenant_agent(request, public_id)
        version = get_tenant_object_or_404(
            AgentVersion.objects.filter(agent=agent),
            request.organisation,
            public_id=version_public_id,
        )
        agent_services.publish_version(
            agent, version, actor=request.user, actor_membership=request.membership
        )
        agent.refresh_from_db()
        return Response(AgentSerializer(agent).data)
```

### 6.15 `agents/urls.py` (new)

```python
"""URL routes for the agent API (Task 5.05). Mounted under api/v1/ in app_settings/urls.py."""

from django.urls import path
from rest_framework.routers import SimpleRouter

from agents.views import AgentVersionListCreateView, AgentVersionPublishView, AgentViewSet

router = SimpleRouter()
router.register("agents", AgentViewSet, basename="agent")

urlpatterns = router.urls + [
    path(
        "agents/<uuid:public_id>/versions/",
        AgentVersionListCreateView.as_view(),
        name="agent-version-list",
    ),
    path(
        "agents/<uuid:public_id>/versions/<uuid:version_public_id>/publish/",
        AgentVersionPublishView.as_view(),
        name="agent-version-publish",
    ),
]
```

### 6.16 `audit/serializers.py` (new)

```python
"""Read-only serializers for the audit API (Task 5.11). Output is an allowlist.

Never returns: raw user ids, the authorization `context`, or any field not listed here.
"""

from rest_framework import serializers


class AuthorizationEventSerializer(serializers.Serializer):
    event_id = serializers.UUIDField(source="public_id", read_only=True)
    occurred_at = serializers.DateTimeField(read_only=True)
    event_type = serializers.CharField(read_only=True)
    target_type = serializers.CharField(read_only=True)
    target_ref = serializers.CharField(read_only=True)
    actor_membership_id = serializers.SerializerMethodField()

    def get_actor_membership_id(self, obj):
        membership = obj.actor_membership
        return str(membership.public_id) if membership is not None else None


class DomainEventSerializer(serializers.Serializer):
    event_id = serializers.UUIDField(source="public_id", read_only=True)
    occurred_at = serializers.DateTimeField(read_only=True)
    event_type = serializers.CharField(read_only=True)
    entity_type = serializers.CharField(read_only=True)
    entity_ref = serializers.CharField(read_only=True)
    actor_type = serializers.CharField(read_only=True)
    correlation_id = serializers.CharField(read_only=True)
    redacted_payload = serializers.JSONField(read_only=True)
```

### 6.17 `audit/views.py` (new)

```python
"""Read-only audit views (Task 5.11, O-4).

Authorization events need audit.view. Domain events need audit.view and, per entity type,
the view permission for that entity (C-5). An entity type not in the map is hidden.
"""

from rest_framework import generics
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated

from audit.models import AuthorizationAuditEvent, DomainAuditEvent
from audit.serializers import AuthorizationEventSerializer, DomainEventSerializer
from core import authorization
from core.permissions import require_permission

ENTITY_VIEW_PERMISSIONS = {"agent": "agents.view"}


class AuthorizationAuditEventListView(generics.ListAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("audit.view")]
    serializer_class = AuthorizationEventSerializer

    def get_queryset(self):
        return (
            AuthorizationAuditEvent.objects.select_related("actor_membership")
            .filter(organisation=self.request.organisation)
            .order_by("-occurred_at")
        )


class DomainAuditEventListView(generics.ListAPIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("audit.view")]
    serializer_class = DomainEventSerializer

    def get_queryset(self):
        visible_entities = [
            entity
            for entity, permission_key in ENTITY_VIEW_PERMISSIONS.items()
            if authorization.has_tenant_permission(
                membership=self.request.membership, permission_key=permission_key
            )
        ]
        return (
            DomainAuditEvent.objects.filter(
                organisation_id=self.request.organisation.id,
                entity_type__in=visible_entities,
            )
            .order_by("-occurred_at")
        )
```

### 6.18 `audit/urls.py` (new)

```python
"""URL routes for the audit API (Task 5.11). Mounted under api/v1/ in app_settings/urls.py."""

from django.urls import path

from audit.views import AuthorizationAuditEventListView, DomainAuditEventListView

urlpatterns = [
    path(
        "audit/authorization-events/",
        AuthorizationAuditEventListView.as_view(),
        name="audit-authorization-events",
    ),
    path(
        "audit/domain-events/",
        DomainAuditEventListView.as_view(),
        name="audit-domain-events",
    ),
]
```

### 6.19 `docs/engineering/architecture/api-conventions.md` (new)

```markdown
# API conventions

Status: Phase 5 (Task 5.01). Approved in docs/engineering/phases/phase-05-core-rest-api/phase-05-consolidated-proposal.md.

## URLs
- Every API route is under `/api/v1/`. Health probes stay unversioned.
- Resource names are plural and lower-case with hyphens in route names (`organisation-member-detail`).
- Actions on one resource are `POST` sub-paths (`.../suspend/`, `.../revoke/`). Non-CRUD state changes use `POST`.

## Success responses
- Plain serializer data. No `ok` or `message` wrapper (P5-E1).
- Create returns `201` with the new object. Update returns `200` with the object. Remove, revoke and detach return `204`.
- Lists are paginated with `StandardPagination`: `count`, `next`, `previous`, `results`. The member list is an exception: a plain array (3.14, D3).

## Error responses
- Domain errors (`core/exceptions.py`) return `{"detail": "<safe message>", "code": "<code>"}`.
  - `400` `validation_error`: business validation, or an invalid state transition (approved 4.03 behaviour).
  - `403` `permission_denied`: caller is in the tenant but the rule refuses.
  - `404` `not_found`: missing, or belongs to another tenant. Same response for both (no existence leak).
  - `409` `conflict`: uniqueness clash, or a state that blocks the action (last owner, system role edit, duplicate key).
- DRF's own errors return `{"detail": "..."}` only. Permission denial by the permission classes is one of these.
- Field validation errors return DRF's default field-to-messages object with `400`.
- Unauthenticated requests return `403` (R1).
- Throttled requests return `429`.

## Status codes
| Situation | Code |
|---|---|
| Created | 201 |
| Updated | 200 |
| Removed, revoked, detached | 204 |
| Invalid input | 400 |
| Not signed in | 403 |
| Signed in, no permission | 403 |
| Other tenant, or missing | 404 |
| Conflict or blocked state | 409 |
| Throttled | 429 |
| Write to a read-only resource | 405 |

## Tenant scoping
- The active organisation comes from the request (`X-Organisation-ID` or session), never from the body.
- Querysets filter by organisation first, then by the caller's scope (`TENANT`, `OWN`, `ASSIGNED`).
- Related objects in a request are looked up inside the same tenant.

## Filtering and sorting
- Phase 5 lists have a fixed default order per endpoint. No query-string filters or sorting are offered yet.
- When a list needs filters, add a `FilterSet` on the view and list the allowlisted fields in the endpoint's section here.

## Permissions
- Each action names one permission key from the catalogue (`permissions/catalogue.py`).
- Object checks run after the queryset is scoped, so a foreign object is 404 before the permission rule runs.
- Sensitive permissions (`permissions.assign`, `roles.assign`, `billing.*`) are not delegable (C-4).

## Rate limiting
- Unsafe methods on Phase 5 endpoints use `TenantWriteThrottle` (`core/throttles.py`), scope `tenant_write`, rate `60/min` per user per tenant (O-5).
- Login, password and verification endpoints keep their own scopes (2.03 to 2.06).

## Audit
- Writes record a domain or authorization audit event. Payloads contain no secrets and no message content.
- Audit reads are read-only and filtered as described in Task 5.11.
```

### 6.20 `app_settings/urls.py` (full, modified)

```python
"""Root URL configuration.

Holds no route definitions. Each app owns its routes in its own urls.py.
API routes are mounted under `api/v1/` (Phase 0 spec, Part A).
"""

from django.urls import include, path

urlpatterns = [
    path("", include("core.urls")),
    path("api/v1/", include("user.urls")),
    path("api/v1/", include("accounts.urls")),
    path("api/v1/", include("organisations.urls")),
    path("api/v1/", include("permissions.urls")),
    path("api/v1/", include("agents.urls")),
    path("api/v1/", include("audit.urls")),
]
```

### 6.21 `app_settings/settings/base.py` (one change)

Add one key to `DEFAULT_THROTTLE_RATES`. Nothing else in the file changes.

```python
    "DEFAULT_THROTTLE_RATES": {
        "login": "5/min",  # Task 2.03; per IP, per process (see decision L4)
        "password_change": "5/min",  # Task 2.05 (P3); per user
        "password_reset": "5/min",  # Task 2.05 (P3); per IP, per process
        "password_reset_confirm": "5/min",  # Task 2.05 (P3); per IP, per process
        "email_verify": "5/min",  # Task 2.06 (V6); per IP, per process
        "email_verification_resend": "3/min",  # Task 2.06 (V5); per user
        "tenant_write": "60/min",  # Task 5.12 (O-5); per user per tenant
    },
```

Note: the full `base.py` is not reproduced here; the edit is one line inside the existing dict. Owner to apply.

## 7. Known limits and risks

| # | Item | Mitigation |
|---|---|---|
| R-1 | `Agent` has no `SCOPE_OWN_FIELD`, so an "own" scope on `agents.view` returns no agents. | Tenant-scope owners work. Own-scope agent access is not in the approved Phase 5 scope. Add the field in Phase 9 if needed. |
| R-2 | Agent version `configuration` accepts any JSON value. `validate_agent_configuration` is assumed to reject non-object input with `DomainValidationError`. | Add a test with a list payload in the RED set before incorporation (owner to confirm). |
| R-3 | `_bump_authorization_version`, `_lock_agent`, `_audit`, `_active_membership`, `_bump_membership_version` are underscore-prefixed. They are imported across modules inside one app. | Acceptable inside a single app. Renaming them is a follow-up, not a Phase 5 change. |
| R-4 | Context7 not verified (O-6). | See section 2.1. |
| R-5 | Owners hold all permissions only through the owner role. Test fixtures emulate this (C-6). | Real owners get the system owner role at organisation creation (`create_organisation`). |
| R-6 | `list` for roles and agents runs the scope filter on every request. | Fine at pilot size. Revisit with indexes if list sizes grow. |

## 8. Process checks (CLAUDE.md §4)

- Step 1 (identify phase and task): Phase 5, scope approved 2026-12-10.
- Step 2 (inspect repo, PRD and architecture docs): done for the files in section 4. The PRD and `architecture/api-boundaries.md`, `rbac-design.md` were not re-read in this pass; owner to confirm no conflict.
- Step 3 (test plan): section 5 and Part 1.
- Step 4 (tests in IDE): done. Five test modules and one shared helper.
- Step 5 (run and report): section 5. 106 failed, 3 passed, all failures expected.
- Step 6 (proposal with full files, sources, test mapping): this file. Test mapping per task is in section 9.
- Step 7 (await approval): see end of file.
- Step 9 (bookkeeping): `docs/engineering/task-status.md` will be updated when owner approves.

## 9. Test mapping (task → tests)

| Task | Test module | Tests |
|---|---|---|
| 5.01 | `core/tests/test_phase5_api_conventions.py` (route names, doc) | 22 (shared with 5.12) |
| 5.02 and 5.03 | `organisations/tests/test_phase5_organisation_api.py` (create, current, rename, members, suspend, remove, reinstate) | 31 (one module; not split by task) |
| 5.04 | `permissions/tests/test_phase5_role_api.py` | 23 |
| 5.05 | `agents/tests/test_phase5_agent_api.py` | 23 |
| 5.11 | `audit/tests/test_phase5_audit_api.py` | 10 |
| 5.12 | throttle and rate checks in `core/tests/test_phase5_api_conventions.py`; tenant, permission and forged-field cases in every module above | cross-cutting |

## 10. Owner decisions needed to incorporate

None outstanding. The approvals of 2026-12-10 cover O-1 to O-6. The Context7 verification in section 2.1 is advisory and does not block incorporation if the owner accepts the fallback.

---

APPROVED FOR MANUAL INCORPORATION on 2026-12-10. Owner incorporates the code in section 6 (including the convention doc in §6.19 and the one-line settings change in §6.21); then the tests are rerun and reported.
