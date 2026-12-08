"""Task 3.03 — Organisation invitation model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`OrganisationInvitation` exists in `organisations.models`, the import below fails
with ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- I1: Model `OrganisationInvitation` in the `organisations` app. The logical ERD
  calls it `TenantInvitation`.
- I2: BigAutoField pk plus unique, non-editable UUID `public_id`.
- I3: `organisation` FK, on_delete CASCADE, related_name "invitations".
- I4: `invited_email` is normalised (strip + lowercase) on every save and is
  unique among PENDING invitations per organisation, case-insensitively.
- I5: `inviter` is a required FK to AUTH_USER_MODEL, on_delete PROTECT, related
  name "organisation_invitations_sent". An inviter with an invitation on record
  cannot be hard deleted (accountability; ERD section 4, RESTRICT for audit refs).
- I6: `token_hash` is a 64-character SHA-256 hex digest, unique. The raw token is
  never stored. ERD section 5: "single-use hashed token".
- I7: `expires_at` is required.
- I8: `status` TextChoices pending / accepted / revoked / expired, default
  pending, with a CheckConstraint. An invitation is single-use: its status moves
  away from pending once and never returns.
- I9: `accepted_at` and `revoked_at` are nullable timestamps. Actor identity for
  accept and revoke is recorded by AuthorizationAuditEvent (a later task), not as
  extra FK columns here.
- I10: Inherits core.BaseModel (created_at / updated_at). Not SoftDeleteModel.
- I11: Partial uniqueness: one PENDING invitation per (organisation, lower(email)),
  enforced by UniqueConstraint with condition status = pending. Accepted, revoked
  and expired rows do not block a new invitation (re-invite after revocation).
- I12: Index `org_invitation_org_status_idx` on (organisation, status).

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env.

Host-side run (from the repo root):
  scripts/run-backend-tests.ps1 organisations/tests/test_organisation_invitation_model.py
Or from backend/app/:
  python -m pytest organisations/tests/test_organisation_invitation_model.py
"""

import hashlib
import uuid
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models import CheckConstraint, UniqueConstraint
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from core.models import BaseModel
from organisations.models import Organisation, OrganisationInvitation

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture


def _digest(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _make_user(email="inviter@example.com"):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)


def _make_org(name="Acme Retail", slug="acme-retail"):
    return Organisation.objects.create(name=name, slug=slug)


def _make_invitation(org, inviter, **overrides):
    fields = {
        "organisation": org,
        "inviter": inviter,
        "invited_email": "newcomer@example.com",
        "token_hash": _digest(uuid.uuid4().hex),
        "expires_at": timezone.now() + timedelta(days=7),
    }
    fields.update(overrides)
    return OrganisationInvitation.objects.create(**fields)


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_organisations_app():
    assert OrganisationInvitation._meta.app_label == "organisations"


@pytest.mark.unit
def test_primary_key_is_integer_and_public_id_is_unique_uuid():
    assert OrganisationInvitation._meta.pk.get_internal_type() == "BigAutoField"
    public_id = OrganisationInvitation._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_inherits_shared_base_model_for_timestamps():
    assert issubclass(OrganisationInvitation, BaseModel)


@pytest.mark.unit
def test_organisation_fk_is_cascade_child_with_related_name():
    organisation = OrganisationInvitation._meta.get_field("organisation")
    assert organisation.null is False
    assert organisation.remote_field.on_delete.__name__ == "CASCADE"
    assert organisation.remote_field.related_name == "invitations"
    assert organisation.related_model is Organisation


@pytest.mark.unit
def test_inviter_fk_is_required_and_protected():
    inviter = OrganisationInvitation._meta.get_field("inviter")
    assert inviter.null is False
    assert inviter.remote_field.on_delete.__name__ == "PROTECT"
    assert inviter.remote_field.related_name == "organisation_invitations_sent"
    assert inviter.related_model is get_user_model()


@pytest.mark.unit
def test_token_hash_is_unique_64_char_field():
    field = OrganisationInvitation._meta.get_field("token_hash")
    assert field.unique is True
    assert field.max_length == 64


@pytest.mark.unit
def test_invited_email_is_bounded_email_field():
    field = OrganisationInvitation._meta.get_field("invited_email")
    # EmailField is a CharField at the database level (get_internal_type() == "CharField"),
    # so assert the Python field class, which is what carries the email validator.
    assert isinstance(field, models.EmailField)
    assert field.max_length == 254


@pytest.mark.unit
def test_expires_at_is_required():
    field = OrganisationInvitation._meta.get_field("expires_at")
    assert field.null is False


@pytest.mark.unit
def test_status_choices_and_default():
    status = OrganisationInvitation._meta.get_field("status")
    values = {value for value, _label in status.choices}
    assert values == {"pending", "accepted", "revoked", "expired"}
    assert status.default == "pending"


@pytest.mark.unit
def test_accepted_at_and_revoked_at_are_nullable():
    for name in ("accepted_at", "revoked_at"):
        field = OrganisationInvitation._meta.get_field(name)
        assert field.get_internal_type() == "DateTimeField"
        assert field.null is True


@pytest.mark.unit
def test_no_actor_columns_on_the_invitation():
    # Actor identity for accept and revoke is audited separately (I9).
    field_names = {f.name for f in OrganisationInvitation._meta.get_fields()}
    assert "accepted_by" not in field_names
    assert "revoked_by" not in field_names


@pytest.mark.unit
def test_pending_only_unique_constraint_declared():
    match = [
        c
        for c in OrganisationInvitation._meta.constraints
        if isinstance(c, UniqueConstraint) and c.name == "organisation_invitation_pending_unique"
    ]
    assert len(match) == 1
    assert match[0].condition is not None


@pytest.mark.unit
def test_status_check_constraint_declared():
    assert any(
        isinstance(c, CheckConstraint) and c.name == "organisation_invitation_status_valid"
        for c in OrganisationInvitation._meta.constraints
    )


# --- Behaviour (database) --------------------------------------------------


@pytest.mark.django_db
def test_create_sets_defaults():
    invitation = _make_invitation(_make_org(), _make_user())
    assert invitation.status == "pending"
    assert isinstance(invitation.public_id, uuid.UUID)
    assert invitation.accepted_at is None
    assert invitation.revoked_at is None
    assert invitation.created_at is not None


@pytest.mark.django_db
def test_invited_email_is_normalised_on_save():
    invitation = _make_invitation(
        _make_org(), _make_user(), invited_email="  NewComer@Example.COM "
    )
    invitation.refresh_from_db()
    assert invitation.invited_email == "newcomer@example.com"


@pytest.mark.django_db
def test_str_mentions_email_and_organisation():
    org = _make_org()
    invitation = _make_invitation(org, _make_user())
    text = str(invitation)
    assert "newcomer@example.com" in text
    assert org.name in text


@pytest.mark.django_db
def test_only_one_pending_invitation_per_organisation_and_email():
    org = _make_org()
    inviter = _make_user()
    _make_invitation(org, inviter)
    with pytest.raises(IntegrityError), transaction.atomic():
        _make_invitation(org, inviter, invited_email="NEWCOMER@example.com")


@pytest.mark.django_db
def test_same_email_allowed_in_another_organisation():
    inviter = _make_user()
    _make_invitation(_make_org(name="Acme", slug="acme"), inviter)
    _make_invitation(_make_org(name="Globex", slug="globex"), inviter)
    assert OrganisationInvitation.objects.count() == 2


@pytest.mark.django_db
def test_new_pending_allowed_after_previous_invitation_is_no_longer_pending():
    org = _make_org()
    inviter = _make_user()
    first = _make_invitation(org, inviter)
    first.status = "revoked"
    first.save(update_fields=["status"])
    # A revoked invitation does not block a fresh one (re-invite after revocation).
    _make_invitation(org, inviter)
    assert OrganisationInvitation.objects.filter(status="pending").count() == 1


@pytest.mark.django_db
def test_token_hash_must_be_unique():
    org = _make_org()
    inviter = _make_user()
    digest = _digest("same-token")
    _make_invitation(org, inviter, token_hash=digest)
    with pytest.raises(IntegrityError), transaction.atomic():
        _make_invitation(org, inviter, invited_email="other@example.com", token_hash=digest)


@pytest.mark.django_db
def test_invalid_status_rejected_by_full_clean():
    invitation = OrganisationInvitation(
        organisation=_make_org(),
        inviter=_make_user(),
        invited_email="newcomer@example.com",
        token_hash=_digest("x"),
        expires_at=timezone.now() + timedelta(days=1),
        status="bogus",
    )
    with pytest.raises(ValidationError):
        invitation.full_clean()


@pytest.mark.django_db
def test_invalid_status_rejected_by_database_constraint():
    invitation = _make_invitation(_make_org(), _make_user())
    with pytest.raises(IntegrityError), transaction.atomic():
        OrganisationInvitation.objects.filter(pk=invitation.pk).update(status="bogus")


@pytest.mark.django_db
def test_deleting_inviter_with_invitation_is_protected():
    inviter = _make_user()
    _make_invitation(_make_org(), inviter)
    with pytest.raises(ProtectedError), transaction.atomic():
        inviter.delete()


@pytest.mark.django_db
def test_deleting_organisation_cascades_its_invitations():
    org = _make_org()
    invitation = _make_invitation(org, _make_user())
    pk = invitation.pk
    org.delete()
    assert not OrganisationInvitation.objects.filter(pk=pk).exists()
