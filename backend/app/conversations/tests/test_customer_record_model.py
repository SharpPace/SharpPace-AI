"""Task 4.10 — CustomerRecord model and anonymisation tests (Phase 9).

Written before the implementation (CLAUDE.md section 4, Phase 9 exception:
RED tests first). Source: docs/engineering/phases/phase-09-conversation-and-human-support/
phase_9_conversation_and_human_support_revised.md, Task 4.10.

Decisions these tests encode:

- CR1: `CustomerRecord` inherits `TenantOwnedModel`; app label `conversations`.
- CR2: `public_id` is a unique, non-editable UUID.
- CR3: minimum identity only: optional `display_name`, optional `email`
  (stored lower-case), nullable `external_customer_ref`. No phone, address or
  free-form profile fields (PRD 11.4 data minimisation).
- CR4: `visitor_token_hash` holds a SHA-256 hex digest (64 lower-case hex chars)
  or is empty. The raw widget visitor token is never stored. Non-empty hashes
  are unique per organisation; empty hashes may repeat; the same hash may exist
  in two organisations.
- CR5: `(organisation, id)` is unique (`customer_org_id_key`), the target of the
  OB-2 composite foreign keys added in later tasks.
- CR6: `retention_until` and `anonymised_at` are nullable.
- CR7: `anonymise_customer` clears display name, email, external ref and visitor
  hash, stamps `anonymised_at`, keeps the row and its id (conversation history
  stays linked), and is idempotent.
- CR8: `anonymise_organisation_customers` anonymises only that organisation's
  customers (offboarding) and returns how many it changed.
- CR9: `__str__` never contains the email or display name.
- CR10: `hash_visitor_token` is deterministic SHA-256 hex and never equals the raw token.
"""

import hashlib
import re
import uuid

import pytest
from django.db import DataError, IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint

from conversations.models import CustomerRecord
from conversations.services import (
    anonymise_customer,
    anonymise_organisation_customers,
    hash_visitor_token,
)
from conversations.tests.helpers import make_org
from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel

HASH_A = "a" * 64
HASH_B = "b" * 64


def _constraint(name):
    for constraint in CustomerRecord._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from CustomerRecord.Meta")


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_conversations_app():
    assert CustomerRecord._meta.app_label == "conversations"


@pytest.mark.unit
def test_inherits_tenant_owned_base():
    assert issubclass(CustomerRecord, TenantOwnedModel)
    assert issubclass(CustomerRecord, BaseModel)
    assert isinstance(CustomerRecord._default_manager, TenantManager)


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    field = CustomerRecord._meta.get_field("public_id")
    assert field.unique is True
    assert field.editable is False


@pytest.mark.unit
def test_only_minimal_identity_fields_exist():
    names = {f.name for f in CustomerRecord._meta.get_fields() if not f.auto_created}
    assert names == {
        "created_at",
        "updated_at",
        "organisation",
        "public_id",
        "visitor_token_hash",
        "display_name",
        "email",
        "external_customer_ref",
        "retention_until",
        "anonymised_at",
    }


@pytest.mark.unit
@pytest.mark.parametrize("name", ["external_customer_ref", "retention_until", "anonymised_at"])
def test_nullable_fields(name):
    assert CustomerRecord._meta.get_field(name).null is True


@pytest.mark.unit
def test_declares_composite_key_and_check_constraints():
    assert isinstance(_constraint("customer_org_id_key"), UniqueConstraint)
    assert _constraint("customer_org_id_key").fields == ("organisation", "id")
    assert isinstance(_constraint("customer_org_visitor_unique"), UniqueConstraint)
    assert isinstance(_constraint("customer_visitor_hash_format"), CheckConstraint)


# --- Persistence ------------------------------------------------------------


@pytest.mark.django_db
def test_create_with_defaults():
    org = make_org()
    customer = CustomerRecord.objects.create(organisation=org)
    assert isinstance(customer.public_id, uuid.UUID)
    assert customer.display_name == ""
    assert customer.email == ""
    assert customer.visitor_token_hash == ""
    assert customer.external_customer_ref is None
    assert customer.retention_until is None
    assert customer.anonymised_at is None


@pytest.mark.django_db
def test_email_is_stored_lower_case_and_trimmed():
    customer = CustomerRecord.objects.create(organisation=make_org(), email="  Sam@Example.COM ")
    customer.refresh_from_db()
    assert customer.email == "sam@example.com"


@pytest.mark.django_db
def test_visitor_hash_unique_per_organisation():
    org = make_org()
    CustomerRecord.objects.create(organisation=org, visitor_token_hash=HASH_A)
    with pytest.raises(IntegrityError), transaction.atomic():
        CustomerRecord.objects.create(organisation=org, visitor_token_hash=HASH_A)


@pytest.mark.django_db
def test_same_visitor_hash_allowed_in_another_organisation():
    CustomerRecord.objects.create(organisation=make_org(), visitor_token_hash=HASH_A)
    other = make_org(name="Other Shop", slug="other-shop")
    CustomerRecord.objects.create(organisation=other, visitor_token_hash=HASH_A)
    assert CustomerRecord.objects.filter(visitor_token_hash=HASH_A).count() == 2


@pytest.mark.django_db
def test_empty_visitor_hashes_may_repeat():
    org = make_org()
    CustomerRecord.objects.create(organisation=org)
    CustomerRecord.objects.create(organisation=org)
    assert CustomerRecord.objects.filter(organisation=org).count() == 2


@pytest.mark.django_db
@pytest.mark.parametrize("bad", ["short", "g" * 64, "A" * 64, "a" * 63, "a" * 65])
def test_visitor_hash_format_is_enforced_by_database(bad):
    org = make_org()
    # Over-long values hit the column width (DataError); the rest hit the check constraint.
    with pytest.raises((IntegrityError, DataError)), transaction.atomic():
        CustomerRecord.objects.bulk_create(
            [CustomerRecord(organisation=org, visitor_token_hash=bad)]
        )


@pytest.mark.django_db
def test_str_never_contains_pii():
    customer = CustomerRecord.objects.create(
        organisation=make_org(), email="sam@example.com", display_name="Sam Shopper"
    )
    text = str(customer)
    assert "sam@example.com" not in text
    assert "Sam" not in text
    assert str(customer.public_id) in text


@pytest.mark.django_db
def test_tenant_manager_scopes_to_organisation():
    org = make_org()
    other = make_org(name="Other Shop", slug="other-shop")
    mine = CustomerRecord.objects.create(organisation=org)
    CustomerRecord.objects.create(organisation=other)
    assert list(CustomerRecord.objects.for_organisation(org)) == [mine]


# --- Hashing ----------------------------------------------------------------


@pytest.mark.unit
def test_hash_visitor_token_is_sha256_hex_and_deterministic():
    digest = hash_visitor_token("raw-visitor-token")
    assert digest == hashlib.sha256(b"raw-visitor-token").hexdigest()
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest == hash_visitor_token("raw-visitor-token")
    assert "raw-visitor-token" not in digest


@pytest.mark.unit
@pytest.mark.parametrize("empty", ["", None])
def test_hash_visitor_token_rejects_empty_token(empty):
    with pytest.raises(ValueError):
        hash_visitor_token(empty)


# --- Anonymisation ----------------------------------------------------------


def _full_customer(org, **extra):
    return CustomerRecord.objects.create(
        organisation=org,
        visitor_token_hash=extra.pop("visitor_token_hash", HASH_A),
        display_name="Sam Shopper",
        email="sam@example.com",
        external_customer_ref="shopify-123",
        **extra,
    )


@pytest.mark.django_db
def test_anonymise_clears_pii_and_keeps_the_row():
    customer = _full_customer(make_org())
    pk, public_id = customer.pk, customer.public_id
    anonymise_customer(customer)
    customer.refresh_from_db()
    assert customer.pk == pk
    assert customer.public_id == public_id
    assert customer.display_name == ""
    assert customer.email == ""
    assert customer.external_customer_ref is None
    assert customer.visitor_token_hash == ""
    assert customer.anonymised_at is not None


@pytest.mark.django_db
def test_anonymise_is_idempotent_and_keeps_first_timestamp():
    customer = _full_customer(make_org())
    anonymise_customer(customer)
    first = CustomerRecord.objects.get(pk=customer.pk).anonymised_at
    anonymise_customer(CustomerRecord.objects.get(pk=customer.pk))
    assert CustomerRecord.objects.get(pk=customer.pk).anonymised_at == first


@pytest.mark.django_db
def test_anonymise_returns_whether_it_changed_anything():
    customer = _full_customer(make_org())
    assert anonymise_customer(customer) is True
    assert anonymise_customer(CustomerRecord.objects.get(pk=customer.pk)) is False


@pytest.mark.django_db
def test_anonymised_visitor_hash_no_longer_blocks_reuse():
    org = make_org()
    customer = _full_customer(org)
    anonymise_customer(customer)
    CustomerRecord.objects.create(organisation=org, visitor_token_hash=HASH_A)


@pytest.mark.django_db
def test_offboarding_anonymises_only_that_organisation():
    org = make_org()
    other = make_org(name="Other Shop", slug="other-shop")
    mine_1 = _full_customer(org, visitor_token_hash=HASH_A)
    mine_2 = _full_customer(org, visitor_token_hash=HASH_B)
    theirs = _full_customer(other)
    assert anonymise_organisation_customers(org) == 2
    for customer in (mine_1, mine_2):
        customer.refresh_from_db()
        assert customer.anonymised_at is not None
        assert customer.email == ""
    theirs.refresh_from_db()
    assert theirs.anonymised_at is None
    assert theirs.email == "sam@example.com"


@pytest.mark.django_db
def test_offboarding_skips_already_anonymised_customers():
    org = make_org()
    done = _full_customer(org, visitor_token_hash=HASH_A)
    anonymise_customer(done)
    _full_customer(org, visitor_token_hash=HASH_B)
    assert anonymise_organisation_customers(org) == 1
    assert anonymise_organisation_customers(org) == 0
