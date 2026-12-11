"""Task 3.04 — Permission catalogue seed migration tests.

Written before the implementation (CLAUDE.md section 4, step 4). Until
`permissions.models` and `permissions.catalogue` exist, the imports below fail.
That is the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- P5: migration `0002_seed_permission_catalogue` seeds 44 keys; `0005_add_knowledge_create` adds the 45th and `0006_add_support_keys` the 46th to 48th into the
  migrated database. The seed data is taken from an immutable snapshot inside the
  migration, so later catalogue additions do not change this seed.

The test database is built by running migrations, so these tests read the rows the
seed migration created.
"""

import pytest

from permissions.catalogue import PERMISSION_CATALOGUE, PERMISSION_KEYS
from permissions.models import PermissionDefinition

COMPARED_FIELDS = (
    "resource",
    "action",
    "description",
    "risk_level",
    "is_sensitive",
    "is_delegable",
    "is_active",
)


@pytest.mark.django_db
def test_migrated_database_holds_all_48_seeded_keys():
    assert PermissionDefinition.objects.count() == 48


@pytest.mark.django_db
def test_seeded_keys_match_catalogue_keys_exactly():
    seeded = set(PermissionDefinition.objects.values_list("permission_key", flat=True))
    assert seeded == PERMISSION_KEYS


@pytest.mark.django_db
def test_seeded_rows_match_catalogue_fields():
    rows = {row.permission_key: row for row in PermissionDefinition.objects.all()}
    for entry in PERMISSION_CATALOGUE:
        row = rows[entry["permission_key"]]
        for field in COMPARED_FIELDS:
            assert getattr(row, field) == entry[field], (entry["permission_key"], field)


@pytest.mark.django_db
def test_seeded_rows_have_generated_public_ids():
    public_ids = list(PermissionDefinition.objects.values_list("public_id", flat=True))
    assert len(public_ids) == len(set(public_ids)) == 48
