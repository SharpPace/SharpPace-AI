"""Tests for Task 2.09: Google sign-in (ID-token verification, account linking, audit).

Lives in the `user` test package: the flow crosses `accounts` (the link and the
Google service) and `audit`, and the structure test lets only `user` import both.
The Google library call is mocked at `google.oauth2.id_token.verify_oauth2_token`,
so the service's own error mapping (G2, G3, the transport branch) is exercised.
No network is used.
"""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from google.auth.exceptions import TransportError

from accounts.models import SocialAccount
from accounts.services import _create_linked_user
from audit.models import AuditEvent
from user.tests.helpers import PASSWORD, login

GOOGLE_URL = "/api/v1/auth/google/"
CLIENT_ID = "test-client-id.apps.googleusercontent.com"
GOOGLE_SUB = "1234567890"
GOOGLE_EMAIL = "gina@example.com"
LIBRARY_VERIFIER = "google.oauth2.id_token.verify_oauth2_token"
FAKE_TOKEN = "header.payload.signature"  # noqa: S105 - test fixture


def _claims(**overrides):
    """Claims as the library returns them for a valid Google ID token (G1, G2)."""
    claims = {
        "iss": "https://accounts.google.com",
        "aud": CLIENT_ID,
        "sub": GOOGLE_SUB,
        "email": GOOGLE_EMAIL,
        "email_verified": True,
    }
    claims.update(overrides)
    return claims


def _sign_in(client, token=FAKE_TOKEN):
    return client.post(GOOGLE_URL, {"id_token": token}, format="json")


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_valid_token_for_a_new_address_creates_a_verified_account(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        res = _sign_in(api)

    assert res.status_code == 200
    assert res.json()["email"] == GOOGLE_EMAIL
    user = get_user_model().objects.get(email=GOOGLE_EMAIL)
    assert user.is_verified is True  # Google confirmed the address (G3)
    assert user.has_usable_password() is False  # no password is set for a Google-only account


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_valid_token_creates_a_session_cookie(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        res = _sign_in(api)

    assert res.status_code == 200
    assert "sessionid" in res.cookies
    assert res.cookies["sessionid"]["httponly"]


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_valid_token_for_a_linked_account_signs_that_account_in(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        first = _sign_in(api)
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        second = _sign_in(api)

    assert first.json()["public_id"] == second.json()["public_id"]
    assert get_user_model().objects.filter(email=GOOGLE_EMAIL).count() == 1


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_the_library_is_called_with_the_token_and_the_configured_client_id(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims()) as verifier:
        _sign_in(api, token="the-token")  # noqa: S106 - test fixture

    args, kwargs = verifier.call_args
    assert args[0] == "the-token"
    assert kwargs["audience"] == CLIENT_ID


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_wrong_audience_is_refused(api, db):
    with patch(LIBRARY_VERIFIER, side_effect=ValueError("Wrong recipient")):
        res = _sign_in(api)

    assert res.status_code == 400
    assert res.json()["code"] == "invalid_google_token"
    assert not get_user_model().objects.filter(email=GOOGLE_EMAIL).exists()


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_wrong_issuer_is_refused(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims(iss="https://evil.example.com")):
        res = _sign_in(api)

    assert res.status_code == 400
    assert res.json()["code"] == "invalid_google_token"


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_expired_token_is_refused(api, db):
    with patch(LIBRARY_VERIFIER, side_effect=ValueError("Token expired")):
        res = _sign_in(api)

    assert res.status_code == 400
    assert res.json()["code"] == "invalid_google_token"


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_unverified_google_email_is_refused(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims(email_verified=False)):
        res = _sign_in(api)

    assert res.status_code == 400
    assert res.json()["code"] == "google_email_not_verified"
    assert not get_user_model().objects.filter(email=GOOGLE_EMAIL).exists()


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_forged_or_altered_token_is_refused(api, db):
    # The library raises ValueError when the signature does not match (G2).
    with patch(LIBRARY_VERIFIER, side_effect=ValueError("Invalid token signature")):
        res = _sign_in(api, token="aaa.bbb.forged")  # noqa: S106 - test fixture

    assert res.status_code == 400
    assert res.json()["code"] == "invalid_google_token"


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_claims_without_a_subject_are_refused(api, db):
    claims = _claims()
    del claims["sub"]

    with patch(LIBRARY_VERIFIER, return_value=claims):
        res = _sign_in(api)

    assert res.status_code == 400
    assert res.json()["code"] == "invalid_google_token"


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_claims_with_an_empty_email_are_refused(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims(email="")):
        res = _sign_in(api)

    assert res.status_code == 400
    assert res.json()["code"] == "invalid_google_token"


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_transport_failure_is_unavailable_not_invalid_and_never_logs_the_token(api, db, caplog):
    token = "header.payload.transport-check"  # noqa: S105 - test fixture
    with patch(LIBRARY_VERIFIER, side_effect=TransportError("connection reset")):
        res = _sign_in(api, token=token)

    assert res.status_code == 503
    assert res.json()["code"] == "google_sign_in_unavailable"
    assert token not in caplog.text


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_concurrent_first_sign_in_returns_the_account_the_other_request_linked(db):
    other = get_user_model().objects.create_user(email="other@example.com", password=None)
    SocialAccount.objects.create(provider="google", uid=GOOGLE_SUB, user=other)

    # The unique (provider, uid) constraint rejects the insert, as a racing request would.
    user = _create_linked_user(GOOGLE_EMAIL, GOOGLE_SUB)

    assert user.pk == other.pk
    assert not get_user_model().objects.filter(email=GOOGLE_EMAIL).exists()


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_existing_password_account_is_not_linked_by_email(api, db):
    get_user_model().objects.create_user(email=GOOGLE_EMAIL, password=PASSWORD)

    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        res = _sign_in(api)

    assert res.status_code == 400
    assert res.json()["code"] == "google_account_not_linked"
    user = get_user_model().objects.get(email=GOOGLE_EMAIL)
    assert user.has_usable_password() is True  # the password account is untouched
    assert login(api, email=GOOGLE_EMAIL).status_code == 200  # and its password still works


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_deactivated_linked_account_is_refused(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        _sign_in(api)
    get_user_model().objects.filter(email=GOOGLE_EMAIL).update(is_active=False)

    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        res = _sign_in(api)

    assert res.status_code == 403
    assert res.json()["code"] == "account_inactive"


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_a_google_subject_links_to_one_account_only(api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        _sign_in(api)
        _sign_in(api)

    assert SocialAccount.objects.filter(provider="google", uid=GOOGLE_SUB).count() == 1


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_sign_in_records_an_audit_event_without_the_token(api, db):
    token = "header.payload.secret-token-value"  # noqa: S105 - test fixture
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        _sign_in(api, token=token)

    event = AuditEvent.objects.get(event_type="auth.google_sign_in")
    assert event.outcome == "success"
    assert token not in str(event.__dict__)


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_failed_sign_in_records_an_audit_event(api, db):
    with patch(LIBRARY_VERIFIER, side_effect=ValueError("Invalid token signature")):
        _sign_in(api)

    event = AuditEvent.objects.get(event_type="auth.google_sign_in")
    assert event.outcome == "failure"
    assert event.reason == "invalid_google_token"
    assert event.user is None


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_google_sign_in_does_not_send_a_verification_email(api, db):
    mail.outbox.clear()
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        _sign_in(api)

    assert mail.outbox == []


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_sign_in_is_refused_without_a_csrf_token(csrf_api, db):
    with patch(LIBRARY_VERIFIER, return_value=_claims()):
        res = csrf_api.post(GOOGLE_URL, {"id_token": FAKE_TOKEN}, format="json")

    assert res.status_code == 403


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_sign_in_is_throttled_per_ip(api, db):
    with patch(LIBRARY_VERIFIER, side_effect=ValueError("Invalid token signature")):
        for _ in range(5):
            _sign_in(api)
        res = _sign_in(api)

    assert res.status_code == 429


@override_settings(GOOGLE_CLIENT_ID=CLIENT_ID)
def test_get_is_not_allowed(api, db):
    res = api.get(GOOGLE_URL)

    assert res.status_code == 405


@override_settings(GOOGLE_CLIENT_ID="")
def test_sign_in_is_unavailable_when_the_client_id_is_not_configured(api, db):
    res = _sign_in(api)

    assert res.status_code == 503
    assert res.json()["code"] == "google_sign_in_unavailable"
