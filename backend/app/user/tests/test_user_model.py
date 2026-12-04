"""Task 1.04 — Custom user model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until the
`user` app exists, the import below fails with ModuleNotFoundError. That is
the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- App `user`, model `User`, `AUTH_USER_MODEL = "user.User"` (phase-01-spec.md).
- Integer primary key (BigAutoField) plus a unique UUID `public_id`, as in the
  Amos DRF model pattern.
- Email is the login identifier (`USERNAME_FIELD`). No username field.
- Email is stripped and lowercased before storage. Uniqueness is
  case-insensitive, enforced by a database UniqueConstraint on Lower("email").
- `create_user` always stores staff and superuser flags as False.
- `create_user` with a password runs AUTH_PASSWORD_VALIDATORS. Without a
  password the account gets an unusable password.
- `created_at` (auto_now_add) and `updated_at` (auto_now) are on the model.
  Task 1.05 may move them into a shared abstract base without changing behaviour.
- The model is registered in the Django admin with email searchable.

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env.

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 user/tests/test_user_model.py
Or from backend/app/:                python -m pytest user/tests/test_user_model.py
"""

import uuid

import pytest
from django.conf import settings
from django.contrib import admin
from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower

from user.models import User, UserManager

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


# --- Model configuration (unit) --------------------------------------------


@pytest.mark.unit
def test_auth_user_model_points_at_custom_user():
    assert settings.AUTH_USER_MODEL == "user.User"


@pytest.mark.unit
def test_get_user_model_returns_custom_user():
    assert get_user_model() is User


@pytest.mark.unit
def test_login_identifier_is_email_without_username_field():
    assert User.USERNAME_FIELD == "email"
    assert User.REQUIRED_FIELDS == []
    assert all(field.name != "username" for field in User._meta.get_fields())


@pytest.mark.unit
def test_primary_key_is_integer_and_public_id_is_unique_uuid():
    assert User._meta.pk.get_internal_type() == "BigAutoField"
    public_id = User._meta.get_field("public_id")
    assert public_id.get_internal_type() == "UUIDField"
    assert public_id.unique is True
    assert isinstance(User(email="jane@example.com").public_id, uuid.UUID)


@pytest.mark.unit
def test_timestamps_are_declared_on_the_model():
    assert User._meta.get_field("created_at").auto_now_add is True
    assert User._meta.get_field("updated_at").auto_now is True


@pytest.mark.unit
def test_email_field_is_unique_for_django_username_check():
    # Django check auth.E003 requires the USERNAME_FIELD to be unique on the field.
    assert User._meta.get_field("email").unique is True


@pytest.mark.unit
def test_user_model_passes_django_system_checks():
    # Catches model/settings errors such as auth.E003 during the red phase.
    call_command("check")


@pytest.mark.unit
def test_email_uniqueness_is_case_insensitive_database_constraint():
    constraints = [c for c in User._meta.constraints if isinstance(c, UniqueConstraint)]
    assert any(isinstance(expr, Lower) for c in constraints for expr in c.expressions)


@pytest.mark.unit
def test_manager_is_user_manager():
    assert isinstance(User.objects, UserManager)


# --- Email normalisation and validation (unit) -----------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Jane.Doe@Example.COM ", "jane.doe@example.com"),
        ("a@b.co", "a@b.co"),
    ],
)
def test_normalize_email_strips_and_lowercases(raw, expected):
    assert User.objects.normalize_email(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize("empty", ["", None])
def test_create_user_without_email_is_rejected(empty):
    with pytest.raises(ValueError):
        User.objects.create_user(email=empty, password=PASSWORD)


@pytest.mark.unit
def test_blank_email_fails_model_validation():
    with pytest.raises(ValidationError) as exc:
        User(email="").full_clean(exclude=["password"], validate_unique=False)
    assert "email" in exc.value.message_dict


@pytest.mark.unit
@pytest.mark.parametrize("bad", ["not-an-email", "a@", "@example.com", "a b@example.com"])
def test_invalid_email_fails_model_validation(bad):
    with pytest.raises(ValidationError) as exc:
        User(email=bad).full_clean(exclude=["password"], validate_unique=False)
    assert "email" in exc.value.message_dict


# --- Password handling (unit) ----------------------------------------------


@pytest.mark.unit
def test_set_password_stores_hash_not_raw_value():
    user = User(email="jane@example.com")
    user.set_password(PASSWORD)
    assert user.password != PASSWORD
    assert user.check_password(PASSWORD) is True


@pytest.mark.unit
def test_check_password_rejects_wrong_value():
    user = User(email="jane@example.com")
    user.set_password(PASSWORD)
    assert user.check_password("wrong-password-value") is False


# --- Admin integration (unit) ----------------------------------------------


@pytest.mark.unit
def test_user_is_registered_in_admin_with_email_search_and_listing():
    assert admin.site.is_registered(User)
    model_admin = admin.site._registry[User]  # noqa: SLF001 - checking registration
    assert "email" in model_admin.search_fields
    assert "email" in model_admin.list_display


# --- Creation and persistence (database) -----------------------------------


@pytest.mark.django_db
def test_create_user_persists_normalised_email_and_hashed_password():
    user = User.objects.create_user(email="  Jane@Example.COM ", password=PASSWORD)
    user.refresh_from_db()
    assert user.email == "jane@example.com"
    assert user.password != PASSWORD
    assert user.check_password(PASSWORD) is True


@pytest.mark.django_db
def test_create_user_defaults_to_active_non_staff_non_superuser():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    assert user.is_active is True
    assert user.is_staff is False
    assert user.is_superuser is False


@pytest.mark.django_db
def test_create_user_sets_primary_key_public_id_and_timestamps():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    assert isinstance(user.pk, int)
    assert isinstance(user.public_id, uuid.UUID)
    assert user.created_at is not None
    assert user.updated_at is not None


@pytest.mark.django_db
def test_updated_at_changes_on_save_but_created_at_does_not():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    created, updated = user.created_at, user.updated_at
    user.is_active = False
    user.save()
    user.refresh_from_db()
    assert user.created_at == created
    assert user.updated_at > updated


@pytest.mark.django_db
def test_create_user_without_password_has_unusable_password():
    user = User.objects.create_user(email="sso-only@example.com")
    assert user.has_usable_password() is False


@pytest.mark.django_db
def test_create_user_rejects_password_failing_validators():
    with pytest.raises(ValidationError):
        User.objects.create_user(email="weak@example.com", password="short")  # noqa: S106 - test fixture
    assert not User.objects.filter(email="weak@example.com").exists()


@pytest.mark.django_db
@pytest.mark.security
@pytest.mark.parametrize("flag", ["is_staff", "is_superuser"])
def test_create_user_ignores_privilege_flags_passed_by_caller(flag):
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD, **{flag: True})
    user.refresh_from_db()
    assert getattr(user, flag) is False


# --- Uniqueness (database) -------------------------------------------------


@pytest.mark.django_db
def test_duplicate_email_is_rejected_regardless_of_case():
    User.objects.create_user(email="jane@example.com", password=PASSWORD)
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(email="JANE@example.com", password=PASSWORD)


@pytest.mark.django_db
def test_database_rejects_case_variant_duplicate_written_without_manager():
    # Bypasses the manager, so only the database constraint can stop this.
    User.objects.create(email="jane@example.com", password="not-used")  # noqa: S106 - test fixture
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(email="Jane@Example.com", password="not-used")  # noqa: S106 - test fixture


@pytest.mark.django_db
def test_public_id_is_stable_across_fetches():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    fetched = User.objects.get(public_id=user.public_id)
    assert fetched.pk == user.pk
    assert fetched.public_id == user.public_id


# --- Superuser and manager behaviour (database) ----------------------------


@pytest.mark.django_db
def test_create_superuser_grants_staff_superuser_and_active():
    admin_user = User.objects.create_superuser(email="root@example.com", password=PASSWORD)
    assert admin_user.is_staff is True
    assert admin_user.is_superuser is True
    assert admin_user.is_active is True


@pytest.mark.django_db
@pytest.mark.security
@pytest.mark.parametrize("flags", [{"is_staff": False}, {"is_superuser": False}])
def test_create_superuser_rejects_demoted_flags(flags):
    with pytest.raises(ValueError):
        User.objects.create_superuser(email="root@example.com", password=PASSWORD, **flags)


@pytest.mark.django_db
def test_get_by_natural_key_normalises_the_lookup_value():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    assert User.objects.get_by_natural_key("  JANE@Example.com ") == user


@pytest.mark.django_db
def test_get_by_natural_key_raises_for_unknown_email():
    with pytest.raises(User.DoesNotExist):
        User.objects.get_by_natural_key("nobody@example.com")


# --- Authentication and status (database) ----------------------------------


@pytest.mark.django_db
def test_active_user_authenticates_with_email_case_insensitively():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    assert authenticate(email="JANE@example.com", password=PASSWORD) == user


@pytest.mark.django_db
@pytest.mark.security
def test_inactive_user_cannot_authenticate():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    user.is_active = False
    user.save()
    assert authenticate(email="jane@example.com", password=PASSWORD) is None


@pytest.mark.django_db
@pytest.mark.security
def test_wrong_password_does_not_authenticate():
    User.objects.create_user(email="jane@example.com", password=PASSWORD)
    assert authenticate(email="jane@example.com", password="wrong-password-value") is None  # noqa: S106 - test fixture


@pytest.mark.django_db
def test_get_username_returns_email():
    user = User.objects.create_user(email="jane@example.com", password=PASSWORD)
    assert user.get_username() == "jane@example.com"
