"""Task 4.13 - IntegrationConnection model (RED)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from integrations.models import IntegrationConnection
from integrations.tests.helpers import make_org


def _make(org, **over):
    values = {
        "organisation": org,
        "integration_type": "fake_store",
        "name": "Main store",
        "config": {"store_url": "https://shop.example.com"},
    }
    values.update(over)
    return IntegrationConnection.objects.create(**values)


@pytest.mark.django_db
def test_defaults():
    connection = _make(make_org())
    assert connection.status == "pending"
    assert connection.credential_ref == ""
    assert connection.credential_version == 0
    assert connection.last_validated_at is None
    assert connection.last_successful_sync_at is None
    assert connection.last_error_code == ""
    assert connection.last_error_at is None
    assert connection.public_id is not None
    assert str(connection) == "fake_store: Main store (pending)"


@pytest.mark.django_db
def test_str_never_shows_the_credential_reference():
    connection = _make(make_org(), credential_ref="sharppace/dev/integrations/org/conn")
    assert "sharppace" not in str(connection)
    assert "sharppace" not in repr(connection)


@pytest.mark.django_db
def test_status_choices_are_validated():
    connection = _make(make_org())
    connection.status = "exploded"
    with pytest.raises(ValidationError):
        connection.full_clean()


@pytest.mark.django_db
def test_status_is_guarded_by_a_database_check_constraint():
    with pytest.raises(IntegrityError), transaction.atomic():
        IntegrationConnection.objects.filter(pk=_make(make_org()).pk).update(status="exploded")


@pytest.mark.django_db
def test_one_live_connection_per_type_per_organisation():
    org = make_org()
    _make(org)
    with pytest.raises(IntegrityError), transaction.atomic():
        _make(org, name="Second store")


@pytest.mark.django_db
def test_disconnected_connection_frees_the_slot():
    org = make_org()
    first = _make(org)
    first.status = "disconnected"
    first.save()
    assert _make(org, name="Replacement").status == "pending"


@pytest.mark.django_db
def test_same_type_in_another_organisation_is_allowed():
    _make(make_org())
    assert _make(make_org()).pk is not None


@pytest.mark.django_db
def test_tenant_manager_scopes_to_the_organisation():
    org_a, org_b = make_org(), make_org()
    mine = _make(org_a)
    _make(org_b)
    assert list(IntegrationConnection.objects.for_organisation(org_a)) == [mine]


@pytest.mark.django_db
def test_organisation_and_id_pair_is_a_foreign_key_target():
    names = {c.name for c in IntegrationConnection._meta.constraints}
    assert "integration_org_id_key" in names


@pytest.mark.django_db
def test_config_must_be_a_json_object():
    connection = _make(make_org())
    connection.config = ["not", "an", "object"]
    with pytest.raises(ValidationError):
        connection.full_clean()


@pytest.mark.django_db
def test_credential_version_cannot_be_negative():
    connection = _make(make_org())
    connection.credential_version = -1
    with pytest.raises(ValidationError):
        connection.full_clean()


@pytest.mark.django_db
def test_model_defines_no_field_that_can_hold_a_raw_secret():
    forbidden = {"password", "secret", "token", "api_key", "credentials", "access_token"}
    names = {f.name for f in IntegrationConnection._meta.get_fields()}
    assert forbidden.isdisjoint(names)
