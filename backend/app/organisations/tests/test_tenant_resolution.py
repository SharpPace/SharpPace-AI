"""Task 3.10 — tenant resolution middleware tests (TR1–TR3).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`organisations/middleware.py` exists, the import below fails with ImportError. That
is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- TR1: `TenantResolutionMiddleware` runs immediately after
  `user.middleware.SessionAbsoluteLifetimeMiddleware`.
- TR2: the active organisation is chosen from the `X-Organisation-ID` header (an
  organisation public UUID), otherwise from the session key
  `active_organisation_id`. The header wins over the session when both are present.
- TR3: one `OrganisationMembership` query, selecting only memberships with
  status active AND organisation status active. Anything else resolves to
  `(None, None)`. A malformed header fails closed. It does not fall back to the
  session, and it makes no database query. The tenant is never taken from a
  client-supplied internal integer id.
"""

import uuid

import pytest
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory

from organisations.middleware import TenantResolutionMiddleware

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _make_org(name, slug, status="active"):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug, status=status)


def _make_user(email):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


def _make_membership(organisation, user, status="active"):
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    return membership_model.objects.create(organisation=organisation, user=user, status=status)


def _request(user=None, header=None, session=None):
    extra = {"HTTP_X_ORGANISATION_ID": header} if header is not None else {}
    request = RequestFactory().get("/", **extra)
    request.user = user if user is not None else AnonymousUser()
    request.session = session if session is not None else {}
    return request


def _resolve(request):
    middleware = TenantResolutionMiddleware(lambda req: req)
    return middleware(request)


# --- TR1: ordering ---------------------------------------------------------------


@pytest.mark.unit
def test_middleware_runs_after_session_absolute_lifetime():
    stack = list(settings.MIDDLEWARE)
    assert "organisations.middleware.TenantResolutionMiddleware" in stack
    assert stack.index("organisations.middleware.TenantResolutionMiddleware") == (
        stack.index("user.middleware.SessionAbsoluteLifetimeMiddleware") + 1
    )


# --- TR2/TR3: resolution ---------------------------------------------------------


@pytest.mark.django_db
def test_anonymous_request_resolves_to_nothing_even_with_a_valid_header():
    org = _make_org("Acme Retail", "acme-retail")
    request = _resolve(_request(header=str(org.public_id)))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_request_without_a_selector_resolves_to_nothing():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user)
    request = _resolve(_request(user=user))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_active_header_resolves_organisation_and_membership():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    membership = _make_membership(org, user)
    request = _resolve(_request(user=user, header=str(org.public_id)))
    assert request.organisation == org
    assert request.membership == membership


@pytest.mark.django_db
def test_header_for_an_organisation_the_user_does_not_belong_to_resolves_nothing():
    user = _make_user("member@example.com")
    other_user = _make_user("other@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, other_user)
    request = _resolve(_request(user=user, header=str(org.public_id)))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
@pytest.mark.parametrize("bad_status", ["suspended", "revoked", "expired"])
def test_inactive_membership_resolves_nothing(bad_status):
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user, status=bad_status)
    request = _resolve(_request(user=user, header=str(org.public_id)))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
@pytest.mark.parametrize("bad_status", ["suspended", "closed"])
def test_inactive_organisation_resolves_nothing_even_with_an_active_membership(bad_status):
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail", status=bad_status)
    _make_membership(org, user)
    request = _resolve(_request(user=user, header=str(org.public_id)))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_malformed_header_fails_closed_without_a_database_query(django_assert_num_queries):
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user)
    with django_assert_num_queries(0):
        request = _resolve(_request(user=user, header="not-a-uuid"))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_internal_integer_id_in_header_is_refused():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user)
    request = _resolve(_request(user=user, header=str(org.pk)))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_unknown_uuid_in_header_resolves_nothing():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user)
    request = _resolve(_request(user=user, header=str(uuid.uuid4())))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_session_selector_resolves_when_no_header_is_sent():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    membership = _make_membership(org, user)
    request = _resolve(_request(user=user, session={"active_organisation_id": org.pk}))
    assert request.organisation == org
    assert request.membership == membership


@pytest.mark.django_db
def test_header_takes_precedence_over_session():
    user = _make_user("member@example.com")
    acme = _make_org("Acme Retail", "acme-retail")
    globex = _make_org("Globex", "globex")
    _make_membership(acme, user)
    _make_membership(globex, user)
    request = _resolve(
        _request(
            user=user,
            header=str(acme.public_id),
            session={"active_organisation_id": globex.pk},
        )
    )
    assert request.organisation == acme


@pytest.mark.django_db
def test_malformed_header_does_not_fall_back_to_session():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user)
    request = _resolve(
        _request(user=user, header="garbage", session={"active_organisation_id": org.pk})
    )
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_session_for_a_suspended_membership_resolves_nothing():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user, status="suspended")
    request = _resolve(_request(user=user, session={"active_organisation_id": org.pk}))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_session_for_an_organisation_the_user_is_not_in_resolves_nothing():
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    request = _resolve(_request(user=user, session={"active_organisation_id": org.pk}))
    assert request.organisation is None
    assert request.membership is None


@pytest.mark.django_db
def test_resolution_uses_exactly_one_membership_query(django_assert_num_queries):
    user = _make_user("member@example.com")
    org = _make_org("Acme Retail", "acme-retail")
    _make_membership(org, user)
    with django_assert_num_queries(1):
        request = _resolve(_request(user=user, header=str(org.public_id)))
    assert request.organisation == org


@pytest.mark.django_db
def test_request_without_a_user_attribute_resolves_to_nothing():
    request = RequestFactory().get("/")
    request.session = {}
    resolved = TenantResolutionMiddleware(lambda req: req)(request)
    assert resolved.organisation is None
    assert resolved.membership is None
