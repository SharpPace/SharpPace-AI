"""Task 4.14 — DomainAuditEvent model, writer, immutability and bridge tests.

Written before the implementation of the 4.14 writer size check (CLAUDE.md section 4,
step 4). Source: consolidated Phase 4 proposal §4.3–§4.5 (model, writer, bridge),
§8 (immutability and writer allowlisting), §9 (8 KB payload limit).

Decisions these tests encode:
- Parent identities are immutable value snapshots (plain integer columns, not FKs),
  so deleting an organisation or membership never changes an audit row (OD-4).
- Append-only at model level: save() on an existing row, delete(), and the queryset
  update()/delete() all raise ValidationError (§8 layers 1 and 2). The authoritative
  DB-role REVOKE is deferred to infra (OD-5) and is not tested here.
- `actor_type` is constrained to member/agent/system/platform at database level.
- The writer takes only the explicit keyword fields in §4.4.
- `redacted_payload` serialises to at most 8192 bytes; larger payloads are refused by
  the writer with DomainValidationError (§8, §9). The proposal does not name the
  exception type, so DomainValidationError is used to match the rest of the domain code.

Expected RED on the incorporated code: test_writer_refuses_a_payload_over_8_kb
(the writer does not size-check yet). Everything else is expected to pass.
"""

import inspect

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from audit.models import DomainAuditEvent
from audit.services import record_domain_event
from core.audit import record_domain_event as bridge_record_domain_event
from core.exceptions import DomainValidationError

PAYLOAD_MAX_BYTES = 8 * 1024


def _org(slug="acme-retail"):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name="Acme Retail", slug=slug)


def _membership(organisation, email="owner@example.com"):
    membership_model = apps.get_model("organisations", "OrganisationMembership")
    user_model = apps.get_model("user", "User")
    user = user_model.objects.create_user(
        email=email,
        password="Correct-Horse-9",  # noqa: S106 - test fixture
    )
    return membership_model.objects.create(organisation=organisation, user=user)


# --- Model structure --------------------------------------------------------


@pytest.mark.unit
def test_snapshot_parent_columns_are_plain_integers_not_relations():
    for name in ("organisation_id", "actor_membership_id", "actor_user_id"):
        field = DomainAuditEvent._meta.get_field(name)
        assert not field.is_relation, name
        assert field.null is True, name


@pytest.mark.unit
def test_model_has_no_foreign_key_or_relation_fields():
    relations = [field.name for field in DomainAuditEvent._meta.get_fields() if field.is_relation]
    assert relations == []


@pytest.mark.unit
def test_field_length_bounds():
    assert DomainAuditEvent._meta.get_field("event_type").max_length == 64
    assert DomainAuditEvent._meta.get_field("entity_type").max_length == 64
    assert DomainAuditEvent._meta.get_field("entity_ref").max_length == 64
    assert DomainAuditEvent._meta.get_field("correlation_id").max_length == 64
    assert DomainAuditEvent._meta.get_field("actor_type").max_length == 16


@pytest.mark.unit
def test_actor_type_choices_and_default():
    field = DomainAuditEvent._meta.get_field("actor_type")
    assert [value for value, _ in field.choices] == ["member", "agent", "system", "platform"]
    assert field.default == "member"


@pytest.mark.unit
def test_declared_ordering_indexes_and_constraint():
    assert DomainAuditEvent._meta.ordering == ["-occurred_at"]
    index_names = {index.name for index in DomainAuditEvent._meta.indexes}
    assert {"domain_audit_org_time_idx", "domain_audit_entity_idx"} <= index_names
    constraint_names = {constraint.name for constraint in DomainAuditEvent._meta.constraints}
    assert "domain_audit_actor_type_valid" in constraint_names


@pytest.mark.unit
def test_no_field_can_hold_a_secret():
    names = {field.name for field in DomainAuditEvent._meta.get_fields()}
    for forbidden in ("token", "password", "secret", "api_key"):
        assert not any(forbidden in name for name in names), forbidden


# --- Writer -----------------------------------------------------------------


@pytest.mark.unit
def test_writer_accepts_only_the_explicit_keyword_fields():
    parameters = set(inspect.signature(record_domain_event).parameters)
    assert parameters == {
        "event_type",
        "entity_type",
        "entity_ref",
        "actor_type",
        "organisation_id",
        "actor_membership_id",
        "actor_user_id",
        "correlation_id",
        "redacted_payload",
    }


@pytest.mark.django_db
def test_writer_creates_an_event_with_the_given_codes():
    event = record_domain_event(
        event_type="agent.version.published",
        entity_type="agent",
        entity_ref="agent-ref-1",
        correlation_id="req-42",
        redacted_payload={"status": "published", "config_version": 2},
    )
    stored = DomainAuditEvent.objects.get(pk=event.pk)
    assert stored.event_type == "agent.version.published"
    assert stored.entity_type == "agent"
    assert stored.entity_ref == "agent-ref-1"
    assert stored.actor_type == "member"
    assert stored.correlation_id == "req-42"
    assert stored.redacted_payload == {"status": "published", "config_version": 2}
    assert stored.occurred_at is not None
    assert stored.public_id is not None


@pytest.mark.django_db
def test_writer_defaults_payload_to_an_empty_dict():
    event = record_domain_event(event_type="agent.paused")
    assert event.redacted_payload == {}


@pytest.mark.django_db
def test_writer_stores_snapshot_ids_as_plain_values():
    organisation = _org()
    membership = _membership(organisation)
    event = record_domain_event(
        event_type="agent.paused",
        organisation_id=organisation.pk,
        actor_membership_id=membership.pk,
        actor_user_id=membership.user_id,
    )
    stored = DomainAuditEvent.objects.get(pk=event.pk)
    assert stored.organisation_id == organisation.pk
    assert stored.actor_membership_id == membership.pk
    assert stored.actor_user_id == membership.user_id


@pytest.mark.django_db
def test_database_refuses_an_unknown_actor_type():
    with pytest.raises(IntegrityError), transaction.atomic():
        DomainAuditEvent.objects.create(event_type="agent.paused", actor_type="robot")


@pytest.mark.django_db
def test_writer_refuses_a_payload_over_8_kb():
    """RED: the writer does not size-check redacted_payload yet (§8, §9)."""
    oversized = {"note": "x" * (PAYLOAD_MAX_BYTES + 1)}
    with pytest.raises(DomainValidationError):
        record_domain_event(event_type="agent.paused", redacted_payload=oversized)
    assert DomainAuditEvent.objects.count() == 0


@pytest.mark.django_db
def test_writer_accepts_a_payload_at_exactly_8_kb():
    # json.dumps({"note": "x" * n}) is n + 12 bytes, so n = 8192 - 12 gives exactly 8192.
    at_limit = {"note": "x" * (PAYLOAD_MAX_BYTES - 12)}
    event = record_domain_event(event_type="agent.paused", redacted_payload=at_limit)
    assert len(DomainAuditEvent.objects.get(pk=event.pk).redacted_payload["note"]) == (
        PAYLOAD_MAX_BYTES - 12
    )


# --- Immutability -----------------------------------------------------------


@pytest.mark.django_db
def test_saving_an_existing_row_is_refused():
    event = record_domain_event(event_type="agent.paused")
    event.event_type = "agent.resumed"
    with pytest.raises(ValidationError):
        event.save()
    assert DomainAuditEvent.objects.get(pk=event.pk).event_type == "agent.paused"


@pytest.mark.django_db
def test_instance_delete_is_refused():
    event = record_domain_event(event_type="agent.paused")
    with pytest.raises(ValidationError):
        event.delete()
    assert DomainAuditEvent.objects.filter(pk=event.pk).exists()


@pytest.mark.django_db
def test_queryset_update_is_refused():
    record_domain_event(event_type="agent.paused")
    with pytest.raises(ValidationError):
        DomainAuditEvent.objects.update(event_type="tampered")
    with pytest.raises(ValidationError):
        DomainAuditEvent.objects.filter(event_type="agent.paused").update(event_type="tampered")


@pytest.mark.django_db
def test_queryset_delete_is_refused():
    record_domain_event(event_type="agent.paused")
    with pytest.raises(ValidationError):
        DomainAuditEvent.objects.all().delete()
    with pytest.raises(ValidationError):
        DomainAuditEvent.objects.filter(event_type="agent.paused").delete()
    assert DomainAuditEvent.objects.count() == 1


@pytest.mark.django_db
def test_audit_row_survives_deletion_of_its_organisation_and_membership():
    organisation = _org()
    membership = _membership(organisation)
    event = record_domain_event(
        event_type="agent.paused",
        organisation_id=organisation.pk,
        actor_membership_id=membership.pk,
        actor_user_id=membership.user_id,
    )
    membership.delete()
    organisation.delete()
    stored = DomainAuditEvent.objects.get(pk=event.pk)
    assert stored.organisation_id == event.organisation_id
    assert stored.actor_membership_id == event.actor_membership_id
    assert stored.actor_user_id == event.actor_user_id


# --- Bridge -----------------------------------------------------------------


@pytest.mark.django_db
def test_core_bridge_writes_a_domain_audit_event():
    event = bridge_record_domain_event(
        event_type="agent.version.published",
        entity_type="agent",
        entity_ref="agent-ref-2",
        redacted_payload={"config_version": 3},
    )
    stored = DomainAuditEvent.objects.get(pk=event.pk)
    assert stored.event_type == "agent.version.published"
    assert stored.redacted_payload == {"config_version": 3}
