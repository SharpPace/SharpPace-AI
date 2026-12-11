"""Task 4.04 — KnowledgeBase model tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until the
`knowledge` app and its `KnowledgeBase` model exist and the app is added to
INSTALLED_APPS, the import below fails with ModuleNotFoundError. That is the
expected red state.

The `knowledge` app is a domain app: it must not import another domain app's
models (core/tests/test_app_structure.py scans every .py file under a domain app,
tests included). The Organisation used by the database cases is fetched through
the app registry (`apps.get_model`), never imported from `organisations`.

Decisions these tests encode (source: docs/engineering/proposals/
phase-07-consolidated-proposal.md section 4.2, awaiting project-owner approval;
the owner may change any of them, and the tests change with them):

- KB1: App `knowledge`, model `KnowledgeBase`, inherits
  `core.tenancy.TenantOwnedModel` (organisation FK CASCADE, TenantManager,
  created_at/updated_at via BaseModel).
- KB2: `public_id` is a unique, non-editable UUID (default uuid4).
- KB3: `name` is required, max 255. `description` is optional text, default "".
- KB4: `status` is `active` or `archived`, default `active`; a database
  CheckConstraint `kb_status_valid` rejects any other value.
- KB5: `embedding_model_key` defaults to `amazon.titan-embed-text-v2:0@1024`
  (max 100). It is stored per knowledge base (P7-OD8, section 2.2).
- KB6: `created_by` and `updated_by` are nullable FKs to AUTH_USER_MODEL with
  on_delete SET_NULL. Provenance only; there is no owner field.
- KB7: Name uniqueness is case-insensitive and applies only to ACTIVE knowledge
  bases within one organisation (`kb_name_per_org_unique`). Archived bases do
  not block reuse of a name. Two organisations may share a name.
- KB8: A unique `(organisation, id)` constraint `kb_org_id_key` exists so later
  composite foreign keys (OB-2, Task 4.07 migration) can reference it.
- KB9: Index `kb_org_status_idx` on `(organisation, status)`;
  `Meta.ordering = ["name"]`.

Unit cases need no database. Cases marked `django_db` need the Compose
PostgreSQL service on the port in .env.

Host-side run (from the repo root):  scripts/run-backend-tests.ps1 knowledge/tests/test_knowledge_base_model.py
Or from backend/app/:                python -m pytest knowledge/tests/test_knowledge_base_model.py
"""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import CheckConstraint, UniqueConstraint

from core.models import BaseModel
from core.tenancy import TenantManager, TenantOwnedModel
from knowledge.models import KnowledgeBase
from knowledge.tests.helpers import make_org, make_user

DEFAULT_EMBEDDING_KEY = "amazon.titan-embed-text-v2:0@1024"


def _constraint(name):
    for constraint in KnowledgeBase._meta.constraints:
        if constraint.name == name:
            return constraint
    raise AssertionError(f"constraint {name!r} is missing from KnowledgeBase.Meta")


# --- Model configuration (unit, no database) -------------------------------


@pytest.mark.unit
def test_model_lives_in_knowledge_app():
    assert KnowledgeBase._meta.app_label == "knowledge"


@pytest.mark.unit
def test_inherits_tenant_owned_base_for_organisation_scope():
    # KB1: reuse of the Task 3.09 tenant base, not a redefined organisation FK.
    assert issubclass(KnowledgeBase, TenantOwnedModel)
    assert issubclass(KnowledgeBase, BaseModel)
    assert isinstance(KnowledgeBase._default_manager, TenantManager)


@pytest.mark.unit
def test_organisation_fk_cascades_from_tenant_base():
    organisation = KnowledgeBase._meta.get_field("organisation")
    assert organisation.remote_field.on_delete.__name__ == "CASCADE"


@pytest.mark.unit
def test_public_id_is_unique_non_editable_uuid():
    public_id = KnowledgeBase._meta.get_field("public_id")
    assert public_id.unique is True
    assert public_id.editable is False
    assert public_id.default is uuid.uuid4


@pytest.mark.unit
def test_name_is_required_and_max_255():
    name = KnowledgeBase._meta.get_field("name")
    assert name.max_length == 255
    assert name.blank is False


@pytest.mark.unit
def test_description_is_optional_and_defaults_to_empty():
    description = KnowledgeBase._meta.get_field("description")
    assert description.blank is True
    assert description.default == ""


@pytest.mark.unit
def test_status_choices_and_default_are_active():
    status = KnowledgeBase._meta.get_field("status")
    assert {value for value, _label in status.choices} == {"active", "archived"}
    assert status.default == "active"


@pytest.mark.unit
def test_status_check_constraint_is_named_and_present():
    constraint = _constraint("kb_status_valid")
    assert isinstance(constraint, CheckConstraint)


@pytest.mark.unit
def test_embedding_model_key_default_and_length():
    # KB5: the Titan V2 1024-dimension key, derived as model_id@dimension.
    field = KnowledgeBase._meta.get_field("embedding_model_key")
    assert field.default == DEFAULT_EMBEDDING_KEY
    assert field.max_length == 100


@pytest.mark.unit
def test_created_by_and_updated_by_are_nullable_set_null_user_fks():
    for field_name in ("created_by", "updated_by"):
        field = KnowledgeBase._meta.get_field(field_name)
        assert field.null is True
        assert field.blank is True
        assert field.remote_field.on_delete.__name__ == "SET_NULL"
        assert field.related_model == get_user_model()


@pytest.mark.unit
def test_has_no_owner_field():
    # KB6: provenance only; ownership is not modelled on the knowledge base.
    field_names = {field.name for field in KnowledgeBase._meta.get_fields()}
    assert "owner" not in field_names


@pytest.mark.unit
def test_name_uniqueness_is_active_only_and_case_insensitive_per_organisation():
    # KB7: `Lower("name")` plus organisation, restricted to active rows.
    constraint = _constraint("kb_name_per_org_unique")
    assert isinstance(constraint, UniqueConstraint)
    assert constraint.condition is not None
    assert "active" in str(constraint.condition)


@pytest.mark.unit
def test_organisation_id_key_constraint_exists_for_composite_fks():
    # KB8: referenced by the OB-2 composite foreign keys added in Task 4.07.
    constraint = _constraint("kb_org_id_key")
    assert isinstance(constraint, UniqueConstraint)


@pytest.mark.unit
def test_org_status_index_and_default_ordering():
    index_names = {index.name for index in KnowledgeBase._meta.indexes}
    assert "kb_org_status_idx" in index_names
    assert KnowledgeBase._meta.ordering == ["name"]


@pytest.mark.unit
def test_str_returns_name():
    kb = KnowledgeBase(name="Returns policy")
    assert str(kb) == "Returns policy"


# --- Database behaviour (needs PostgreSQL) ----------------------------------


@pytest.mark.django_db
def test_defaults_are_applied_on_create():
    organisation = make_org()
    kb = KnowledgeBase.objects.create(organisation=organisation, name="Shipping FAQ")
    kb.refresh_from_db()
    assert kb.status == "active"
    assert kb.description == ""
    assert kb.embedding_model_key == DEFAULT_EMBEDDING_KEY
    assert kb.public_id is not None
    assert kb.created_by is None
    assert kb.updated_by is None


@pytest.mark.django_db
def test_public_ids_are_distinct_per_row():
    organisation = make_org()
    first = KnowledgeBase.objects.create(organisation=organisation, name="One")
    second = KnowledgeBase.objects.create(organisation=organisation, name="Two")
    assert first.public_id != second.public_id


@pytest.mark.django_db
def test_invalid_status_rejected_by_database_check_constraint():
    organisation = make_org()
    kb = KnowledgeBase.objects.create(organisation=organisation, name="Bad status")
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeBase.objects.filter(pk=kb.pk).update(status="deleted")


@pytest.mark.django_db
def test_duplicate_active_name_in_same_org_is_rejected_case_insensitively():
    organisation = make_org()
    KnowledgeBase.objects.create(organisation=organisation, name="Returns Policy")
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeBase.objects.create(organisation=organisation, name="returns policy")


@pytest.mark.django_db
def test_archived_knowledge_base_does_not_block_name_reuse():
    organisation = make_org()
    KnowledgeBase.objects.create(organisation=organisation, name="Old FAQ", status="archived")
    replacement = KnowledgeBase.objects.create(organisation=organisation, name="Old FAQ")
    assert replacement.status == "active"


@pytest.mark.django_db
def test_same_name_is_allowed_in_different_organisations():
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    KnowledgeBase.objects.create(organisation=first_org, name="Shipping FAQ")
    other = KnowledgeBase.objects.create(organisation=second_org, name="Shipping FAQ")
    assert other.organisation_id == second_org.id


@pytest.mark.django_db
def test_rows_are_scoped_to_their_organisation():
    first_org = make_org(name="Acme Retail", slug="acme-retail")
    second_org = make_org(name="Beta Goods", slug="beta-goods")
    KnowledgeBase.objects.create(organisation=first_org, name="Acme only")
    KnowledgeBase.objects.create(organisation=second_org, name="Beta only")
    names = set(KnowledgeBase.objects.for_organisation(first_org).values_list("name", flat=True))
    assert names == {"Acme only"}


@pytest.mark.django_db
def test_created_by_and_updated_by_store_provenance():
    organisation = make_org()
    author = make_user()
    kb = KnowledgeBase.objects.create(
        organisation=organisation, name="Provenance", created_by=author, updated_by=author
    )
    kb.refresh_from_db()
    assert kb.created_by_id == author.id
    assert kb.updated_by_id == author.id


@pytest.mark.django_db
def test_deleting_creator_nulls_provenance_without_deleting_knowledge_base():
    organisation = make_org()
    author = make_user()
    kb = KnowledgeBase.objects.create(organisation=organisation, name="Keep me", created_by=author)
    author.delete()
    kb.refresh_from_db()
    assert kb.created_by_id is None
    assert KnowledgeBase.objects.filter(pk=kb.pk).exists()


@pytest.mark.django_db
def test_deleting_organisation_cascades_to_knowledge_bases():
    organisation = make_org()
    KnowledgeBase.objects.create(organisation=organisation, name="Goes with org")
    organisation.delete()
    assert KnowledgeBase.objects.count() == 0
