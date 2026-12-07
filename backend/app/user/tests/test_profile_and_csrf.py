"""Tests for Task 2.08: CSRF cookie route, profile retrieval and profile update.

Written red before the code. Routes not yet built return 404, so the tests fail
on the missing route. Registration, login, logout and password endpoints are
covered by their own test files and are not repeated here.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.utils import timezone

from user.services import SESSION_LOGIN_AT_KEY
from user.tests.helpers import (
    CSRF_URL,
    EMAIL,
    LOGIN_URL,
    ME_URL,
    NEW_PASSWORD,
    PASSWORD,
    authenticated_session,
)

PROFILE_KEYS = {"email", "public_id", "is_verified"}
NEW_EMAIL = "bob@example.com"
WRONG_PASSWORD = "Wrong-Password-99"  # noqa: S105 - test fixture


def _patch_profile(client, **data):
    return client.patch(ME_URL, data, format="json")


# --- CSRF cookie route (decisions D2, L6, P9, V6, K5) --------------------------------


def test_csrf_route_sets_the_csrf_cookie_and_returns_204(api, db):
    res = api.get(CSRF_URL)

    assert res.status_code == 204
    assert "csrftoken" in res.cookies
    assert res.cookies["csrftoken"].value


def test_csrf_route_accepts_only_get(api, db):
    res = api.post(CSRF_URL, {}, format="json")

    assert res.status_code == 405


def test_token_from_csrf_route_lets_an_anonymous_login_past_csrf(csrf_api, db):
    csrf_api.get(CSRF_URL)
    token = csrf_api.cookies["csrftoken"].value

    res = csrf_api.post(
        LOGIN_URL,
        {"email": "nobody@example.com", "password": PASSWORD},
        format="json",
        HTTP_X_CSRFTOKEN=token,
    )

    # Past CSRF, the unknown account gets the generic credentials error (L1, L2).
    assert res.status_code == 400
    assert res.json()["code"] == "invalid_credentials"


def test_anonymous_login_without_csrf_token_is_still_refused(csrf_api, db):
    res = csrf_api.post(
        LOGIN_URL,
        {"email": EMAIL, "password": PASSWORD},
        format="json",
    )

    assert res.status_code == 403


# --- Profile retrieval (roadmap 2.08, profile retrieval) -----------------------------


def test_profile_requires_a_session(api, db):
    res = api.get(ME_URL)

    assert res.status_code == 403


def test_profile_returns_email_public_id_and_verified_flag(api, user):
    authenticated_session(api, user)

    res = api.get(ME_URL)

    assert res.status_code == 200
    assert res.json() == {
        "email": user.email,
        "public_id": str(user.public_id),
        "is_verified": False,
    }


def test_profile_exposes_no_privilege_or_secret_fields(api, user):
    authenticated_session(api, user)

    res = api.get(ME_URL)

    assert set(res.json()) == PROFILE_KEYS
    assert "password" not in res.json()


def test_profile_of_a_deactivated_account_is_refused(api, user):
    authenticated_session(api, user)
    get_user_model().objects.filter(pk=user.pk).update(is_active=False)

    res = api.get(ME_URL)

    assert res.status_code == 403


def test_profile_refused_when_the_session_passed_its_absolute_lifetime(api, user):
    authenticated_session(api, user)
    session = api.session
    session[SESSION_LOGIN_AT_KEY] = (
        int(timezone.now().timestamp()) - settings.SESSION_ABSOLUTE_AGE - 1
    )
    session.save()

    res = api.get(ME_URL)

    assert res.status_code == 403


# --- Profile update (roadmap 2.08, profile update; service update_profile, A5, A7) --


def test_profile_update_requires_a_session(api, db):
    res = _patch_profile(api, email=NEW_EMAIL, current_password=PASSWORD)

    assert res.status_code == 403


def test_profile_update_changes_the_email_and_returns_the_profile(api, user):
    authenticated_session(api, user)

    res = _patch_profile(api, email=NEW_EMAIL, current_password=PASSWORD)

    assert res.status_code == 200
    assert res.json() == {
        "email": NEW_EMAIL,
        "public_id": str(user.public_id),
        "is_verified": False,
    }
    user.refresh_from_db()
    assert user.email == NEW_EMAIL
    assert user.is_verified is False


def test_profile_update_sends_verification_to_the_new_address_only(api, user):
    authenticated_session(api, user)
    mail.outbox.clear()

    _patch_profile(api, email=NEW_EMAIL, current_password=PASSWORD)

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [NEW_EMAIL]


def test_profile_update_with_the_same_address_sends_nothing(api, user):
    authenticated_session(api, user)
    mail.outbox.clear()

    res = _patch_profile(api, email=EMAIL, current_password=PASSWORD)

    assert res.status_code == 200
    assert mail.outbox == []


def test_profile_update_keeps_the_current_session_valid(api, user):
    authenticated_session(api, user)

    _patch_profile(api, email=NEW_EMAIL, current_password=PASSWORD)

    assert api.get(ME_URL).status_code == 200


def test_profile_update_with_a_wrong_password_changes_nothing(api, user):
    authenticated_session(api, user)

    res = _patch_profile(api, email=NEW_EMAIL, current_password=WRONG_PASSWORD)

    assert res.status_code == 400
    assert res.json()["code"] == "invalid_current_password"
    user.refresh_from_db()
    assert user.email == EMAIL


def test_profile_update_to_an_address_in_use_in_any_case_is_refused(api, user):
    get_user_model().objects.create_user(email="taken@example.com", password=PASSWORD)
    authenticated_session(api, user)

    res = _patch_profile(api, email="TAKEN@Example.com", current_password=PASSWORD)

    assert res.status_code == 400
    assert res.json()["code"] == "email_in_use"
    user.refresh_from_db()
    assert user.email == EMAIL


def test_profile_update_rejects_an_invalid_address_with_a_field_error(api, user):
    authenticated_session(api, user)

    res = _patch_profile(api, email="not-an-email", current_password=PASSWORD)

    assert res.status_code == 400
    assert "email" in res.json()


def test_profile_update_requires_the_current_password_field(api, user):
    authenticated_session(api, user)

    res = _patch_profile(api, email=NEW_EMAIL)

    assert res.status_code == 400
    assert "current_password" in res.json()


def test_profile_update_ignores_privilege_and_identity_fields(api, user):
    authenticated_session(api, user)
    original_public_id = user.public_id

    res = _patch_profile(
        api,
        email=NEW_EMAIL,
        current_password=PASSWORD,
        is_staff=True,
        is_superuser=True,
        is_verified=True,
        public_id="00000000-0000-0000-0000-000000000001",
    )

    assert res.status_code == 200
    user.refresh_from_db()
    assert user.is_staff is False
    assert user.is_superuser is False
    assert user.public_id == original_public_id
    # A real address change clears verification, whatever the client sent (A7).
    assert user.is_verified is False


def test_profile_update_does_not_accept_put(api, user):
    authenticated_session(api, user)

    res = api.put(ME_URL, {"email": NEW_EMAIL, "current_password": PASSWORD}, format="json")

    assert res.status_code == 405


def test_profile_update_is_throttled_per_account(api, user):
    authenticated_session(api, user)

    for _ in range(5):
        _patch_profile(api, email=NEW_EMAIL, current_password=WRONG_PASSWORD)
    res = _patch_profile(api, email=NEW_EMAIL, current_password=WRONG_PASSWORD)

    assert res.status_code == 429


def test_profile_update_with_a_new_password_is_not_a_password_change(api, user):
    """The profile route changes the email only. A password field is ignored, not applied."""
    authenticated_session(api, user)

    res = _patch_profile(api, email=NEW_EMAIL, current_password=PASSWORD, password=NEW_PASSWORD)

    assert res.status_code == 200
    user.refresh_from_db()
    assert user.check_password(PASSWORD)
