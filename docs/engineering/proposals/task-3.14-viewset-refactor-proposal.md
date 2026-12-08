# Task 3.14 — Organisation API: hybrid shape (proposal)

**Status:** owner direction recorded: the hybrid shape in section 3 is approved in principle. Application code waits for owner incorporation (CLAUDE.md section 4, step 7). No application code is changed by this document.
**Phase:** 3 (Multi-tenancy and RBAC). **Task:** 3.14 (Tenant-aware authentication APIs), refactor of the shipped API shape.
**Branch base:** `phase-3` (PR #26 targets `dev`).

---

## 1. What changes and what does not

The shipped 3.14 API (PR #26) uses seven `APIView` classes. This proposal changes only the resource lists, and only the way some schema annotations are written:

- The two list endpoints become viewsets on a router: `OrganisationMembershipViewSet` (`GET /organisations/`) and `MemberViewSet` (`GET /organisations/members/`). Tenant and scope filtering moves into `get_queryset()`.
- The five one-purpose endpoints stay `APIView` classes with explicit authentication, permissions and an `extend_schema` annotation. The `serializer_class` attributes on those views are replaced by `extend_schema`.
- Paths, status codes, response bodies, headers and error codes do not change. The 26 existing 3.14 API tests must pass unchanged.

The reasons come from Amos DRF (`amos-drf-view-viewset.md`, "Pick the class"): resource CRUD and resource lists use a viewset; one endpoint with one purpose uses an `APIView` or generic view. The `select`, `capabilities`, `accept`, `create` and `revoke` endpoints each have one purpose, and they are not resources, so they stay as `APIView`s.

---

## 2. Source check (CLAUDE.md section 8a)

| Source | What it says | Outcome |
|---|---|---|
| Amos DRF `amos-drf-view-viewset.md` | Resource list: `ModelViewSet` or a mixin-based `GenericViewSet`. One endpoint, one purpose: `APIView` or generic view. Scope in `get_queryset`. | **Adopted.** Lists are viewsets; one-purpose endpoints are `APIView`s. |
| Amos DRF `amos-drf-urls-routing.md` | Viewsets go through a router with an explicit `basename`. Plain views sit beside the router with an explicit `name=`. Mount under `api/v1/`. | **Adopted**, with D1 (`SimpleRouter`, not `DefaultRouter`). |
| Amos DRF `amos-drf-rbac-org-scoping.md` | Tenant filter in `get_queryset`. A foreign object is a 404, never a 403. Scope checked at request time. | **Adopted.** Scope filtering for member lists moves into `get_queryset`. The 404 behaviour is kept. |
| Amos DRF `amos-drf-recommendations.md` | Proposals only. Raises the envelope-vs-schema question. | **Kept** the approved plain DRF bodies (API7, PW7). The envelope question stays open. |
| Context7, DRF 3.18.3, routers | `register(prefix, viewset, basename=...)`. `basename` is required when there is no `queryset`. | **Adopted.** Both list viewsets set `queryset` and `basename`. |
| Context7, DRF 3.18.3, generic views | Override `get_queryset()`. Do not reference `self.queryset` directly. | **Adopted.** |
| Context7, DRF 3.18.3, generic views (`pagination_class`) | `pagination_class = None` disables pagination on a view. | **Adopted** on both list viewsets (D3). |
| drf-spectacular 0.30.0, `extend_schema` | Annotates request and response for an `APIView` method. | **Adopted** on the one-purpose endpoints. |
| Project `REST_FRAMEWORK` settings (`base.py`) | `DEFAULT_PAGINATION_CLASS = core.pagination.StandardPagination`. | **Kept** the plain-list contract (D3). |
| Other project `AI-Powered-Task-and-Project-Management-API-Platform/backend/app/organization/views.py` (read-only, not this repo) | `GenericViewSet` with mixins; action branching; JWT; `ok` envelope. | **Idea source only.** Adopted the viewset pattern for resource lists. **Not adopted:** JWT (project decision: session auth, API1) and the `ok` envelope (API7). No code was copied. |

Sources not consulted for this proposal: `amos-drf-workflow-tdd.md`, `amos-drf-testing.md`, `amos-drf-never.md`.

---

## 3. Decisions

| ID | Decision | Rationale |
|---|---|---|
| D1 | `SimpleRouter`, not `DefaultRouter`. | `DefaultRouter` adds an API root view and format-suffix routes under `/api/v1/`, which are not in the approved routes. Amos's default differs here; owner decision. |
| D2 | One route name changes: `organisation-members` becomes `organisation-member-list` (router pattern). Every other name is unchanged. Paths do not change. | No test calls route names: the 3.14 tests use literal paths. |
| D3 | `pagination_class = None` on both list viewsets. | The shipped responses are plain JSON lists. The global `StandardPagination` would change the response shape. Adding pagination is a contract change and needs its own approval. |
| D4 | Session authentication and `csrf_protect` on every mutation, unchanged. | API1, API6 and PW7 are approved. |
| D5 | Plain DRF error and success bodies, unchanged. | API7 and PW7 are approved. |
| D6 | The revoke view keeps `get_tenant_object_or_404`, unchanged. | DRF's `Http404` has no `code` field. The domain helper keeps `{"detail", "code": "not_found"}`, identical for foreign and missing ids (API6). |
| D7 | `serializer_class` attributes on the one-purpose `APIView`s are replaced by `extend_schema(request=..., responses=...)`. | `serializer_class` on an `APIView` only satisfies the schema by accident. `extend_schema` states the request and response types directly. |
| D8 | Each one-purpose `APIView` keeps its explicit `authentication_classes`, `permission_classes` and `http_method_names`. | Permissions stay visible in one class per endpoint. This is the main audit advantage over per-action overrides. |

---

## 4. Endpoint mapping

| Path (unchanged) | Method | Shipped class | New class | Name | Permission |
|---|---|---|---|---|---|
| `/api/v1/organisations/` | GET | `OrganisationListView` (APIView) | `OrganisationMembershipViewSet` (list, router) | `organisation-list` (same) | IsAuthenticated |
| `/api/v1/organisations/select/` | POST | `SelectOrganisationView` (APIView) | `SelectOrganisationView` (APIView, `extend_schema`) | `organisation-select` (same) | IsAuthenticated, CSRF |
| `/api/v1/organisations/capabilities/` | GET | `CapabilitiesView` (APIView) | `CapabilitiesView` (APIView, `extend_schema`) | `organisation-capabilities` (same) | IsAuthenticated, IsActiveMember |
| `/api/v1/organisations/members/` | GET | `MemberListView` (APIView) | `MemberViewSet` (list, router) | `organisation-member-list` (was `organisation-members`, D2) | IsAuthenticated, members.view |
| `/api/v1/organisations/invitations/` | POST | `InvitationCreateView` (APIView) | `InvitationCreateView` (APIView, `extend_schema`) | `invitation-create` (same) | IsAuthenticated, members.invite, CSRF |
| `/api/v1/organisations/invitations/accept/` | POST | `InvitationAcceptView` (APIView) | `InvitationAcceptView` (APIView, `extend_schema`) | `invitation-accept` (same) | IsAuthenticated, CSRF |
| `/api/v1/organisations/invitations/{public_id}/revoke/` | POST | `InvitationRevokeView` (APIView) | `InvitationRevokeView` (APIView, `extend_schema`) | `invitation-revoke` (same) | IsAuthenticated, members.invite, CSRF |

---

## 5. Files

### 5.1 `backend/app/organisations/views.py` (changed, full new content)

```python
"""Views for the organisations API (Task 3.14, hybrid shape).

Resource lists are viewsets (organisation list and member list). One-purpose endpoints
are APIViews, each with explicit authentication, permissions and an extend_schema
annotation. Views only wire request, permission, serializer and service together.
Business rules live in organisations/services.py and permissions/services.py
(CLAUDE.md section 5a).
"""

from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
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


class OrganisationMembershipViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """The caller's organisation memberships (API2).

    A plain JSON list, not a paginated envelope (D3).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]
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


class MemberViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Members of the active organisation, tenant-filtered and then scope-filtered (API5).

    A plain JSON list, not a paginated envelope (D3).
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated, require_permission("members.view")]
    pagination_class = None
    serializer_class = MemberSerializer
    queryset = OrganisationMembership.objects.none()

    def get_queryset(self):
        """Return the members of the active organisation that the caller's scope allows."""
        members = (
            OrganisationMembership.objects.select_related("user")
            .filter(organisation=self.request.organisation)
            .order_by("-created_at")
        )
        return authorization.filter_queryset_by_scope(
            membership=self.request.membership,
            permission_key="members.view",
            queryset=members,
        )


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

### 5.2 `backend/app/organisations/urls.py` (changed, full new content)

```python
"""URL routes for the organisations API (Task 3.14, hybrid shape).

Resource lists are viewsets registered on a SimpleRouter (D1). One-purpose endpoints are
plain paths with explicit names, placed beside the router (Amos DRF urls-routing).
"""

from django.urls import path
from rest_framework.routers import SimpleRouter

from organisations.views import (
    CapabilitiesView,
    InvitationAcceptView,
    InvitationCreateView,
    InvitationRevokeView,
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
]
```

### 5.3 `backend/app/organisations/tests/test_viewset_contract.py` (new, full content)

Guard tests for this change. Each passes on the shipped code and must still pass after it.

```python
"""Guard tests for the Task 3.14 hybrid refactor (task-3.14-viewset-refactor-proposal.md).

They pin three behaviours the change must keep: plain JSON list responses (no pagination
envelope) on both list endpoints, and a malformed invitation id resolving to a 404 at the
URL layer.
"""

import pytest

from organisations.tests.api_helpers import (
    MEMBERS_URL,
    ORGANISATIONS_URL,
    acting_as,
    revoke_url,
    signed_in_client,
)
from organisations.tests.helpers import (
    grant_members_invite,
    grant_permission,
    make_member,
    make_org,
)


@pytest.mark.django_db
def test_organisation_list_is_a_plain_json_list_not_a_paginated_envelope():
    org = make_org()
    member = make_member(org, "member@example.com")

    response = signed_in_client(member.user).get(ORGANISATIONS_URL)

    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.django_db
def test_member_list_is_a_plain_json_list_not_a_paginated_envelope():
    org = make_org()
    viewer = make_member(org, "viewer@example.com")
    grant_permission(org, viewer, "members.view")
    client = acting_as(signed_in_client(viewer.user), org)

    response = client.get(MEMBERS_URL)

    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.django_db
def test_revoke_with_a_malformed_invitation_id_is_a_url_level_404():
    org = make_org()
    inviter = make_member(org, "inviter@example.com")
    grant_members_invite(org, inviter)
    client = acting_as(signed_in_client(inviter.user), org)

    response = client.post(revoke_url("not-a-uuid"), {}, format="json")

    assert response.status_code == 404
```

### 5.4 Unchanged files

| File | Status | Reason |
|---|---|---|
| `backend/app/organisations/serializers.py` | unchanged | Every serializer is reused as it is. |
| `backend/app/organisations/services.py` | unchanged | Business rules are not moved. |
| `backend/app/organisations/middleware.py` | unchanged | Tenant resolution is not touched. |
| `backend/app/organisations/tests/api_helpers.py` | unchanged | Tests use literal paths. |
| `backend/app/organisations/tests/test_organisation_api.py` | unchanged | Must pass unchanged (regression harness). |
| `backend/app/organisations/tests/test_member_and_invitation_api.py` | unchanged | Must pass unchanged (regression harness). |
| `backend/app/app_settings/urls.py` | unchanged | Still includes `organisations.urls` under `api/v1/`. |

### 5.5 Process note: edits applied earlier, not covered by this proposal

These were applied at the owner's request in this session, without a proposal. They are uncommitted on `phase-3` and need owner review:

- `backend/app/user/views.py`: `@extend_schema(...)` on 9 `APIView` methods (`CsrfView.get`, `RegisterView.post`, `LoginView.post`, `LogoutView.post`, `PasswordChangeView.post`, `PasswordResetRequestView.post`, `PasswordResetConfirmView.post`, `VerifyEmailView.post`, `ResendVerificationView.post`), plus the import.
- `backend/app/accounts/views.py`: `@extend_schema` on `GoogleSignInView.post`, plus the import.

They remain `APIView`s, which fits the one-purpose rule. Only the schema annotation is added.

### 5.6 Current uncommitted organisations edits to replace

The current `organisations/views.py` on `phase-3` contains `serializer_class` attributes on `SelectOrganisationView`, `MemberListView`, `InvitationCreateView`, `InvitationAcceptView` and `OrganisationListView`, plus `extend_schema` on `CapabilitiesView` and `InvitationRevokeView`. Section 5.1 replaces the whole file, so those edits are superseded. Section 5.2 replaces the current `urls.py`.

---

## 6. Dependencies

No new packages. `drf-spectacular==0.30.0` and `djangorestframework==3.18.3` are already pinned in `requirements/base.txt`.

---

## 7. Database impact

None. No model, field, index or migration changes.

---

## 8. Security impact

| Control | Shipped | Proposed |
|---|---|---|
| Authentication | `SessionAuthentication` on every view | Same, on every view and viewset (API1) |
| Tenant scoping on member list | Filter in `get` | Same filter, in `get_queryset` |
| Scope on member list | `filter_queryset_by_scope` in `get` | Same call, in `get_queryset` |
| Tenant scoping on organisation list | Filter in `get_queryset` | Same |
| Cross-tenant revoke | `get_tenant_object_or_404`, 404 with `code` | Unchanged (D6) |
| CSRF on mutations | `csrf_protect` on each POST | Unchanged (D4) |
| Permission per endpoint | Set on each view | Unchanged. Each one-purpose view keeps its own permission classes (D8). |
| Token response | `Cache-Control: no-store`, `Pragma: no-cache` | Unchanged |

The viewsets only serve GET (list). No mutating action is added to a viewset, so no permission override can be missed.

---

## 9. Test mapping

| Test | File | Maps to | Expected after change |
|---|---|---|---|
| 26 cases (API1–API7) | `test_organisation_api.py`, `test_member_and_invitation_api.py` | D1–D8 | Pass unchanged |
| `test_organisation_list_is_a_plain_json_list_not_a_paginated_envelope` | `test_viewset_contract.py` | D3 | Pass |
| `test_member_list_is_a_plain_json_list_not_a_paginated_envelope` | `test_viewset_contract.py` | D3 | Pass |
| `test_revoke_with_a_malformed_invitation_id_is_a_url_level_404` | `test_viewset_contract.py` | D6 | Pass |

Expected totals: 935 to 938 passed, 0 failed, coverage 100%.

Verification: `.\scripts\run-backend-tests.ps1`; `ruff check .`; `ruff format --check .`; `manage.py spectacular --file <path>` with zero serializer errors for the organisation views.

---

## 10. Open decisions for the project owner

1. **D1:** `SimpleRouter` (proposed) or Amos's `DefaultRouter`.
2. **D2:** accept the one route-name change, `organisation-members` to `organisation-member-list`.
3. **D3:** keep plain JSON lists (proposed). Adding pagination needs its own approval.
4. **Section 5.5:** review or revert the `user` and `accounts` `extend_schema` edits applied earlier without a proposal.

---

## Sources consulted

See section 2.

---

AWAITING PROJECT-OWNER APPROVAL — DO NOT IMPLEMENT DIRECTLY IN IDE.
