"""Task 2.07 — Account lifecycle tests.

Status: red. Written first, per CLAUDE.md section 4. The activation, deactivation,
profile-update and admin-action services do not exist yet. Each test imports its
new name inside the test, so each failure names the missing behaviour and no
module-level import breaks the whole file.

Behaviour these tests protect (decisions from the 2.07 proposal, A1 to A6):

- Suspension is deactivation. There is no second status field (A1).
- Deactivation ends every session of the account and refuses its use (A2, A3).
- Activation restores sign-in. It is a service call, used by a Django admin
  action, with no public route (A4).
- Profile update in 2.07 is a service. It changes the email only after the
  current password is checked, normalizes the address, clears `is_verified` and
  sends the verification link to the new address (A5). The HTTP endpoint is
  Task 2.08.
- Every authentication path refuses an inactive account with the existing
  answer (A6). Tests that pass on the current code are marked "guard".

Unit tests need the database. Run from backend/app/:
    python -m pytest user/tests/test_account_lifecycle.py
"""

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.models import Session
from django.core import mail
from django.test import RequestFactory
from rest_framework import status
from rest_framework.test import APIClient

from user.tests.helpers import (
    EMAIL,
    PASSWORD,
    PASSWORD_CHANGE_URL,
    RESEND_VERIFICATION_URL,
    VERIFY_EMAIL_URL,
    authenticated_session,
    login,
    probe,
    reset_link_params,
    session_key,
)

NEW_EMAIL = "carol@example.com"
OTHER_EMAIL = "bob@example.com"


def _set_inactive(user):
    """Deactivate without the service. Used by guard tests, which need no new code."""
    user.is_active = False
    user.save(update_fields=["is_active"])


def _sessions_of(user):
    """Session rows whose decoded data names `user` as the logged-in account."""
    found = []
    for row in Session.objects.all():
        if str(row.get_decoded().get("_auth_user_id")) == str(user.pk):
            found.append(row.session_key)
    return found


# --- Deactivation (A2, A3) ----------------------------------------------------


@pytest.mark.unit
def test_deactivate_account_sets_is_active_false(user):
    from user.services import deactivate_account

    deactivate_account(user)

    user.refresh_from_db()
    assert user.is_active is False


@pytest.mark.unit
def test_deactivate_account_deletes_that_accounts_sessions(api, user):
    from user.services import deactivate_account

    authenticated_session(api, user)
    key = session_key(api)

    deactivate_account(user)

    assert not Session.objects.filter(session_key=key).exists()
    assert _sessions_of(user) == []


@pytest.mark.unit
def test_deactivate_account_keeps_other_accounts_sessions(api, user):
    from user.services import deactivate_account

    other = get_user_model().objects.create_user(email=OTHER_EMAIL, password=PASSWORD)
    other_api = APIClient()
    authenticated_session(other_api, other)
    other_key = session_key(other_api)

    deactivate_account(user)

    assert Session.objects.filter(session_key=other_key).exists()


@pytest.mark.unit
def test_deactivate_account_is_idempotent(user):
    from user.services import deactivate_account

    deactivate_account(user)
    deactivate_account(user)

    user.refresh_from_db()
    assert user.is_active is False


# --- Existing sessions of a deactivated account (A3, guard) ------------------


def test_deactivated_user_existing_session_is_refused_on_protected_endpoint(api, user):
    # Guard: ModelBackend.get_user returns None for is_active=False (Django 5.2),
    # so the old session resolves to AnonymousUser and the probe answers 403.
    authenticated_session(api, user)
    assert probe(api).status_code == status.HTTP_200_OK

    _set_inactive(user)

    assert probe(api).status_code == status.HTTP_403_FORBIDDEN


def test_deactivated_user_existing_session_cannot_change_password(api, user):
    # Guard: the same refusal applies to every session-authenticated endpoint.
    authenticated_session(api, user)
    _set_inactive(user)

    res = api.post(
        PASSWORD_CHANGE_URL,
        {"current_password": PASSWORD, "new_password": "Another-Strong-Pass-42"},
        format="json",
    )

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert get_user_model().objects.get(pk=user.pk).check_password(PASSWORD)


def test_deactivated_user_existing_session_cannot_resend_verification(api, user):
    # Guard: resend requires an active authenticated session (V5).
    authenticated_session(api, user)
    _set_inactive(user)

    res = api.post(RESEND_VERIFICATION_URL, format="json")

    assert res.status_code == status.HTTP_403_FORBIDDEN
    assert mail.outbox == []


def test_deactivated_user_login_is_refused_with_the_generic_answer(api, user):
    # Guard: the same body as a wrong password (L2).
    _set_inactive(user)

    res = login(api)

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_credentials"


# --- Activation (A4) ----------------------------------------------------------


@pytest.mark.unit
def test_activate_account_sets_is_active_true(user):
    from user.services import activate_account

    _set_inactive(user)

    activate_account(user)

    user.refresh_from_db()
    assert user.is_active is True


@pytest.mark.unit
def test_reactivated_account_can_log_in_again(api, user):
    from user.services import activate_account, deactivate_account

    deactivate_account(user)
    activate_account(user)

    res = login(api)

    assert res.status_code == status.HTTP_200_OK


@pytest.mark.unit
def test_session_ended_by_deactivation_stays_ended_after_reactivation(api, user):
    from user.services import activate_account, deactivate_account

    authenticated_session(api, user)
    deactivate_account(user)
    activate_account(user)

    # The old cookie points at a deleted row. Reactivation does not revive it.
    assert probe(api).status_code == status.HTTP_403_FORBIDDEN


# --- Profile update: email change (A5) ----------------------------------------


@pytest.mark.unit
def test_update_email_requires_the_current_password(user):
    from user.services import InvalidCurrentPasswordError, update_profile

    with pytest.raises(InvalidCurrentPasswordError):
        update_profile(user, email=NEW_EMAIL, current_password="wrong-password-123")  # noqa: S106 - test fixture

    user.refresh_from_db()
    assert user.email == EMAIL


@pytest.mark.unit
def test_update_email_normalizes_the_address(user):
    from user.services import update_profile

    update_profile(user, email="  Carol@EXAMPLE.com ", current_password=PASSWORD)

    user.refresh_from_db()
    assert user.email == NEW_EMAIL


@pytest.mark.unit
def test_update_email_clears_verified_status(user):
    from user.services import update_profile

    user.is_verified = True
    user.save(update_fields=["is_verified"])

    update_profile(user, email=NEW_EMAIL, current_password=PASSWORD)

    user.refresh_from_db()
    assert user.is_verified is False


@pytest.mark.unit
def test_update_email_sends_verification_to_the_new_address_only(user):
    from user.services import update_profile

    update_profile(user, email=NEW_EMAIL, current_password=PASSWORD)

    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == [NEW_EMAIL]
    assert EMAIL not in mail.outbox[0].to


@pytest.mark.unit
def test_update_email_keeps_the_current_session_valid(api, user):
    from user.services import update_profile

    authenticated_session(api, user)
    update_profile(user, email=NEW_EMAIL, current_password=PASSWORD)

    assert probe(api).status_code == status.HTTP_200_OK


@pytest.mark.unit
def test_update_email_rejects_an_address_in_use_in_any_case(user):
    from user.services import EmailInUseError, update_profile

    get_user_model().objects.create_user(email=OTHER_EMAIL, password=PASSWORD)

    with pytest.raises(EmailInUseError):
        update_profile(user, email="BOB@example.COM", current_password=PASSWORD)

    user.refresh_from_db()
    assert user.email == EMAIL
    assert mail.outbox == []


@pytest.mark.unit
def test_case_only_change_keeps_verified_status_and_sends_nothing(user):
    from user.services import update_profile

    user.is_verified = True
    user.save(update_fields=["is_verified"])

    update_profile(user, email="ALICE@example.com", current_password=PASSWORD)

    user.refresh_from_db()
    assert user.email == EMAIL
    assert user.is_verified is True
    assert mail.outbox == []


@pytest.mark.unit
def test_link_sent_before_an_email_change_is_refused(api, db):
    # A7: the verification token must name the address it was sent to. A link
    # from the old address must not verify the new address.
    from user.services import register_user, update_profile

    user = register_user(email=EMAIL, password=PASSWORD)
    uid, token = reset_link_params(outbox_index=0)  # the link sent to the old address
    update_profile(user, email=NEW_EMAIL, current_password=PASSWORD)

    res = api.post(VERIFY_EMAIL_URL, {"uid": uid, "token": token}, format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"
    user.refresh_from_db()
    assert user.is_verified is False


@pytest.mark.unit
def test_inactive_account_cannot_update_its_profile(user):
    from user.services import AccountInactiveError, update_profile

    _set_inactive(user)

    with pytest.raises(AccountInactiveError):
        update_profile(user, email=NEW_EMAIL, current_password=PASSWORD)

    user.refresh_from_db()
    assert user.email == EMAIL


# --- Account status validation (A6, guard) -----------------------------------


def test_verify_link_is_refused_after_the_account_is_deactivated(api, db):
    # Guard: verify_email filters on is_active (V6). The link is sent first, the
    # account is deactivated, then the link is used.
    from user.services import register_user

    user = register_user(email="dave@example.com", password=PASSWORD)
    uid, token = reset_link_params()  # reads the link as the user receives it
    _set_inactive(user)

    res = api.post(VERIFY_EMAIL_URL, {"uid": uid, "token": token}, format="json")

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_verification_link"


def test_reset_confirm_is_refused_after_the_account_is_deactivated(api, user):
    # Guard: user_for_reset_link filters on is_active (P8).
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    from user.tests.helpers import RESET_CONFIRM_URL

    uid = urlsafe_base64_encode(force_bytes(user.public_id))
    token = default_token_generator.make_token(user)
    _set_inactive(user)

    res = api.post(
        RESET_CONFIRM_URL,
        {"uid": uid, "token": token, "new_password": "Another-Strong-Pass-42"},
        format="json",
    )

    assert res.status_code == status.HTTP_400_BAD_REQUEST
    assert res.json()["code"] == "invalid_reset_link"


# --- Django admin actions (A4) -----------------------------------------------


def _admin_request(acting_user):
    """A POST as `acting_user`, with a messages store, for calling an admin action."""
    request = RequestFactory().post("/admin/user/user/")
    request.user = acting_user
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


def _staff_actor():
    """A separate staff account that performs the admin action."""
    return get_user_model().objects.create_superuser(email="admin@example.com", password=PASSWORD)


@pytest.mark.unit
def test_user_admin_offers_activate_and_deactivate_actions():
    from user.admin import UserAdmin

    model_admin = UserAdmin(get_user_model(), admin.site)

    assert "activate_accounts" in model_admin.actions
    assert "deactivate_accounts" in model_admin.actions


@pytest.mark.unit
def test_admin_deactivate_action_deactivates_selected_accounts(user):
    from user.admin import UserAdmin

    actor = _staff_actor()
    model_admin = UserAdmin(get_user_model(), admin.site)

    model_admin.deactivate_accounts(
        _admin_request(actor), get_user_model().objects.filter(pk=user.pk)
    )

    user.refresh_from_db()
    assert user.is_active is False


@pytest.mark.unit
def test_admin_deactivate_action_skips_the_acting_admin_with_a_warning(db):
    # Q5: an admin cannot deactivate their own account from the admin action.
    from django.contrib.messages import get_messages

    from user.admin import UserAdmin

    actor = _staff_actor()
    other = get_user_model().objects.create_user(email=OTHER_EMAIL, password=PASSWORD)
    model_admin = UserAdmin(get_user_model(), admin.site)
    request = _admin_request(actor)

    model_admin.deactivate_accounts(
        request, get_user_model().objects.filter(pk__in=[actor.pk, other.pk])
    )

    actor.refresh_from_db()
    other.refresh_from_db()
    assert actor.is_active is True
    assert other.is_active is False
    messages_sent = [(m.level_tag, str(m)) for m in get_messages(request)]
    assert ("warning", "Your own account was not deactivated.") in messages_sent
    assert ("info", "1 account(s) deactivated.") in messages_sent


@pytest.mark.unit
def test_admin_activate_action_activates_selected_accounts(user):
    from user.admin import UserAdmin

    actor = _staff_actor()
    _set_inactive(user)
    model_admin = UserAdmin(get_user_model(), admin.site)

    model_admin.activate_accounts(
        _admin_request(actor), get_user_model().objects.filter(pk=user.pk)
    )

    user.refresh_from_db()
    assert user.is_active is True
