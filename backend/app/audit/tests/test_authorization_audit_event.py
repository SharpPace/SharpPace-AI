"""Task 3.06 — AuthorizationAuditEvent model and writer tests (A10, PW9).

Added beyond the table in the consolidated proposal, because A10 requires the
model and writer and the coverage gate needs them tested.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`AuthorizationAuditEvent` and `record_authorization_event` exist in the `audit`
app, the imports below fail with ImportError. That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- A10: `AuthorizationAuditEvent` is append-only. It has `public_id`, `occurred_at`,
  `actor_type` (default "member"), `event_type`, `target_type`, `target_ref`,
  `correlation_id`, and `context` (JSON, default {}). Its nullable foreign keys
  `organisation` and `actor_membership` use SET_NULL.
- It stores identifiers and short codes only. No field may hold a secret, token,
  password or API key.
"""

import inspect

import pytest
from django.apps import apps
from django.db.models.deletion import SET_NULL

from audit.models import AuditEvent, AuthorizationAuditEvent
from audit.services import record_authorization_event


@pytest.mark.unit
def test_authorization_audit_event_is_separate_from_audit_event():
    assert AuthorizationAuditEvent is not AuditEvent


@pytest.mark.unit
def test_authorization_audit_event_field_defaults_and_bounds():
    actor_type = AuthorizationAuditEvent._meta.get_field("actor_type")
    context = AuthorizationAuditEvent._meta.get_field("context")
    assert actor_type.default == "member"
    assert actor_type.max_length == 16
    assert context.default is dict
    assert context.blank is True
    assert AuthorizationAuditEvent._meta.get_field("event_type").max_length == 64
    assert AuthorizationAuditEvent._meta.get_field("target_ref").max_length == 64


@pytest.mark.unit
def test_optional_foreign_keys_use_set_null():
    organisation = AuthorizationAuditEvent._meta.get_field("organisation")
    actor = AuthorizationAuditEvent._meta.get_field("actor_membership")
    assert organisation.remote_field.on_delete is SET_NULL
    assert actor.remote_field.on_delete is SET_NULL
    assert organisation.null is True
    assert actor.null is True


@pytest.mark.unit
def test_declared_ordering_and_indexes():
    assert AuthorizationAuditEvent._meta.ordering == ["-occurred_at"]
    index_names = {index.name for index in AuthorizationAuditEvent._meta.indexes}
    assert {"authz_audit_org_time_idx", "authz_audit_target_idx"} <= index_names


@pytest.mark.unit
def test_no_field_can_hold_a_secret():
    names = {field.name for field in AuthorizationAuditEvent._meta.get_fields()}
    for forbidden in ("token", "password", "secret", "api_key"):
        assert not any(forbidden in name for name in names), forbidden


@pytest.mark.django_db
def test_writer_creates_an_event_with_the_given_codes():
    event = record_authorization_event(
        event_type="role.assigned",
        target_type="membership",
        target_ref="abc123",
        correlation_id="req-1",
        context={"role_key": "analyst"},
    )
    stored = AuthorizationAuditEvent.objects.get(pk=event.pk)
    assert stored.event_type == "role.assigned"
    assert stored.actor_type == "member"
    assert stored.target_ref == "abc123"
    assert stored.correlation_id == "req-1"
    assert stored.context == {"role_key": "analyst"}
    assert stored.organisation_id is None
    assert stored.actor_membership_id is None


@pytest.mark.django_db
def test_writer_defaults_context_to_an_empty_dict():
    event = record_authorization_event(event_type="invitation.revoked")
    assert event.context == {}


@pytest.mark.django_db
def test_writer_stores_organisation_and_actor_membership():
    organisation_model = apps.get_model("organisations", "Organisation")
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    user_model = apps.get_model("user", "User")
    organisation = organisation_model.objects.create(name="Acme Retail", slug="acme-retail")
    user = user_model.objects.create_user(
        email="owner@example.com",
        password="Correct-Horse-9",  # noqa: S106 - test fixture
    )
    actor = membership_model.objects.create(organisation=organisation, user=user)
    event = record_authorization_event(
        event_type="group.member_added",
        organisation=organisation,
        actor_membership=actor,
    )
    assert event.organisation_id == organisation.pk
    assert event.actor_membership_id == actor.pk


@pytest.mark.unit
def test_writer_signature_accepts_only_ids_and_short_codes():
    parameters = set(inspect.signature(record_authorization_event).parameters)
    assert parameters <= {
        "event_type",
        "organisation",
        "actor_membership",
        "actor_type",
        "target_type",
        "target_ref",
        "correlation_id",
        "context",
    }
