"""Task 2.02 — Registration tests for `POST /api/auth/register/`.

History: written first (red), per CLAUDE.md section 4. The owner has since
incorporated the implementation, and all 33 tests pass. Keep these tests as the
regression guard for registration.

Behaviour these tests protect:

- Public endpoint. Authentication is session-based (Task 2.01). Anonymous access
  is allowed; refusals for authenticated users are `403`, not `401`.
- The request reads only `email` and `password`. Anything else in the body
  (for example `is_staff`) is ignored.
- Success returns `201` with `email` and `public_id`. The password and its hash
  are never returned.
- A new account is active, not staff, and not superuser.
- Registration does not start a session. Signing in is Task 2.03.
- Emails are trimmed and lowercased before they are stored or compared.
- A duplicate email (case-insensitive, after trimming) returns `400` with a field
  error on `email`. Owner decision D1: this reveals that an address is registered.
- Passwords are checked against AUTH_PASSWORD_VALIDATORS. The similarity check
  uses the email address.
- Validation errors use DRF's shape, `{"field": ["message"]}`. Domain errors use
  `{"detail", "code"}` (decision R1 in Task 2.01).
- A POST without a CSRF token is refused. The authenticated case is carried from
  Task 2.01. The anonymous case is decision D2 in the 2.02 proposal.

Unit tests need no database. Tests marked `django_db` need the Compose PostgreSQL
service on the port set in .env.

Run from the repo root:  scripts/run-backend-tests.ps1 user/tests/test_registration.py
Or from backend/app/:    python -m pytest user/tests/test_registration.py
"""

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

REGISTER_URL = "/api/auth/register/"
PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture
EMAIL = "alice@example.com"


def _post(client, payload):
    """POST a JSON registration payload to the endpoint under test."""
    return client.post(REGISTER_URL, payload, format="json")


@pytest.fixture
def api():
    """Plain client. Anonymous requests skip CSRF checks, as in production DRF."""
    return APIClient()


@pytest.fixture
def csrf_api():
    """Client that enforces CSRF checks, as a browser would send requests."""
    return APIClient(enforce_csrf_checks=True)


# --- Service (unit) -----------------------------------------------------------


@pytest.mark.unit
def test_register_service_is_importable():
    # The business logic lives in user/services.py, not in the view (CLAUDE.md 5a).
    from user.services import register_user  # noqa: F401


# --- Valid registration -------------------------------------------------------


@pytest.mark.django_db
def test_valid_registration_returns_201_and_creates_user(api):
    res = _post(api, {"email": EMAIL, "password": PASSWORD})

    assert res.status_code == status.HTTP_201_CREATED
    assert get_user_model().objects.filter(email=EMAIL).exists()


@pytest.mark.django_db
def test_registration_response_has_email_and_public_id_only(api):
    # `public_id` is the external identifier. The internal integer id is never exposed.
    res = _post(api, {"email": EMAIL, "password": PASSWORD})

    assert res.status_code == status.HTTP_201_CREATED
    assert res.data["email"] == EMAIL
    assert "public_id" in res.data
    assert "password" not in res.data


@pytest.mark.django_db
def test_password_is_stored_hashed(api):
    # A plain-text password in the database would expose every account if it leaked.
    _post(api, {"email": EMAIL, "password": PASSWORD})

    user = get_user_model().objects.get(email=EMAIL)
    assert user.password != PASSWORD
    assert user.check_password(PASSWORD)


@pytest.mark.django_db
def test_email_is_trimmed_and_lowercased_before_storage(api):
    # Lookups at login use the same normalisation, so storage must match it.
    res = _post(api, {"email": "  Alice@Example.COM  ", "password": PASSWORD})

    assert res.status_code == status.HTTP_201_CREATED
    assert get_user_model().objects.filter(email=EMAIL).exists()


# --- Account status -----------------------------------------------------------


@pytest.mark.django_db
def test_new_account_is_active_and_not_privileged(api):
    _post(api, {"email": EMAIL, "password": PASSWORD})

    user = get_user_model().objects.get(email=EMAIL)
    assert user.is_active is True
    assert user.is_staff is False
    assert user.is_superuser is False


@pytest.mark.security
@pytest.mark.django_db
@pytest.mark.parametrize(
    "extra",
    [
        {"is_staff": True},
        {"is_superuser": True},
        {"is_active": False},
    ],
)
def test_client_cannot_set_privilege_or_status_fields(api, extra):
    # Privilege must never come from the client. An attacker could otherwise
    # register themselves as an admin by adding `is_superuser` to the request.
    res = _post(api, {"email": EMAIL, "password": PASSWORD, **extra})

    assert res.status_code == status.HTTP_201_CREATED
    user = get_user_model().objects.get(email=EMAIL)
    assert user.is_staff is False
    assert user.is_superuser is False
    assert user.is_active is True


@pytest.mark.django_db
def test_registration_does_not_start_a_session(api):
    # Sign-in and session creation are Task 2.03. Registration must not log the user in.
    res = _post(api, {"email": EMAIL, "password": PASSWORD})

    assert res.status_code == status.HTTP_201_CREATED
    assert "sessionid" not in res.cookies


# --- Invalid registration and required fields ---------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {"password": PASSWORD},  # missing
        {"email": "", "password": PASSWORD},  # blank
        {"email": "   ", "password": PASSWORD},  # whitespace only, which becomes blank
        {"email": None, "password": PASSWORD},  # null
        {"email": "not-an-email", "password": PASSWORD},  # no @
        {"email": "alice@", "password": PASSWORD},  # no domain
    ],
)
def test_invalid_or_missing_email_returns_400_on_email(api, payload):
    res = _post(api, payload)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert "email" in res.data
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {"email": EMAIL},  # missing
        {"email": EMAIL, "password": ""},  # blank
        {"email": EMAIL, "password": None},  # null
    ],
)
def test_missing_or_blank_password_returns_400_on_password(api, payload):
    res = _post(api, payload)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert "password" in res.data
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_non_object_body_returns_400(api):
    # A JSON list or string is valid JSON but not a registration payload.
    res = api.post(REGISTER_URL, ["not", "an", "object"], format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_get_is_not_allowed(api):
    # Registration is a create action only. Reading the endpoint must not list anything.
    res = api.get(REGISTER_URL)

    assert res.status_code == status.HTTP_405_METHOD_NOT_ALLOWED


# --- Duplicate identifiers ----------------------------------------------------


@pytest.mark.django_db
def test_duplicate_email_returns_400_on_email_and_creates_no_second_user(api):
    # Owner decision D1: the error reveals that the address is registered.
    get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)

    res = _post(api, {"email": EMAIL, "password": PASSWORD})

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert "email" in res.data
    assert get_user_model().objects.filter(email=EMAIL).count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("variant", ["ALICE@example.com", "  alice@example.com "])
def test_duplicate_check_ignores_case_and_surrounding_whitespace(api, variant):
    # Without normalisation, "Alice@..." could create a second account for the same person.
    get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)

    res = _post(api, {"email": variant, "password": PASSWORD})

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert get_user_model().objects.count() == 1


@pytest.mark.django_db
def test_duplicate_of_inactive_account_is_refused(api):
    # An inactive account still holds the address. Re-registering it would hand
    # that identity to someone else.
    user = get_user_model().objects.create_user(email=EMAIL, password=PASSWORD)
    user.is_active = False
    user.save()

    res = _post(api, {"email": EMAIL, "password": PASSWORD})

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert get_user_model().objects.count() == 1


# --- Password validation ------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    "weak_password",
    [
        "Sh0rt",  # below the minimum length (MinimumLengthValidator)
        "password123",  # on the common-password list (CommonPasswordValidator)
        "12345678901234",  # all digits (NumericPasswordValidator)
    ],
)
def test_weak_password_returns_400_on_password(api, weak_password):
    res = _post(api, {"email": EMAIL, "password": weak_password})

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert "password" in res.data
    assert not get_user_model().objects.exists()


@pytest.mark.django_db
def test_password_similar_to_email_is_refused(api):
    # The password is the whole email address. UserAttributeSimilarityValidator
    # compares it with the email and rejects it (similarity 1.0).
    res = _post(api, {"email": "alice.smith@example.com", "password": "alice.smith@example.com"})

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert "password" in res.data
    assert not get_user_model().objects.exists()


@pytest.mark.security
@pytest.mark.django_db
def test_password_error_does_not_echo_the_password(api):
    # Validation messages go back to the client. They must never repeat the password.
    weak = "password123"
    res = _post(api, {"email": EMAIL, "password": weak})

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert weak not in str(res.content)


# --- Validation response shape ------------------------------------------------


@pytest.mark.django_db
def test_validation_error_body_is_field_keyed_and_has_no_internal_text(api):
    # Clients map errors to form fields by key. Stack traces or internal wording must not leak.
    res = _post(api, {"email": "", "password": ""})

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert isinstance(res.data, dict)
    assert {"email", "password"} <= set(res.data)
    body = str(res.content).lower()
    assert "traceback" not in body
    assert "exception" not in body


# --- CSRF ---------------------------------------------------------------------


@pytest.mark.security
@pytest.mark.django_db
def test_authenticated_post_without_csrf_token_is_refused(csrf_api):
    # Carried from the Task 2.01 test table. A logged-in browser session must
    # send a CSRF token, or a malicious site could act on the user's behalf.
    user = get_user_model().objects.create_user(email="bob@example.com", password=PASSWORD)
    csrf_api.force_login(user)

    res = _post(csrf_api, {"email": EMAIL, "password": PASSWORD})

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert not get_user_model().objects.filter(email=EMAIL).exists()


@pytest.mark.security
@pytest.mark.django_db
def test_anonymous_post_without_csrf_token_is_refused(csrf_api):
    # DRF skips CSRF checks for anonymous requests by default, so a cross-site
    # form could create accounts. The view adds csrf_protect to close that gap.
    # This is owner decision D2 in the 2.02 proposal.
    res = _post(csrf_api, {"email": EMAIL, "password": PASSWORD})

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert not get_user_model().objects.filter(email=EMAIL).exists()
