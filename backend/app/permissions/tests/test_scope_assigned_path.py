"""Assigned scope through a related object (Task 5.09) — RED first.

`apply_scope` already accepts a lookup path in `SCOPE_ASSIGNED_FIELD` (for example
`escalation__assigned_to`, an approval request owned through its escalation). The
single-object check must agree with it, otherwise a row listed for a member is
refused when they open it. Missing links fail closed.
"""

from types import SimpleNamespace

import pytest

from permissions.scopes import Scope
from permissions.services import _object_in_scope


def _model(path):
    return type("Stub", (), {"SCOPE_ASSIGNED_FIELD": path})


def _obj(path, **attrs):
    return _model(path)() if not attrs else _fill(_model(path)(), attrs)


def _fill(instance, attrs):
    instance.organisation_id = attrs.pop("organisation_id", 1)
    for name, value in attrs.items():
        setattr(instance, name, value)
    return instance


MEMBER = SimpleNamespace(id=7, organisation_id=1)
ASSIGNED = {Scope.ASSIGNED}


@pytest.mark.unit
def test_direct_field_still_works():
    obj = _obj("assigned_to", assigned_to_id=7)
    assert _object_in_scope(MEMBER, obj, ASSIGNED) is True
    assert _object_in_scope(MEMBER, _obj("assigned_to", assigned_to_id=8), ASSIGNED) is False


@pytest.mark.unit
def test_related_path_is_followed():
    path = "escalation__assigned_to"
    mine = _obj(path, escalation=SimpleNamespace(assigned_to_id=7))
    theirs = _obj(path, escalation=SimpleNamespace(assigned_to_id=8))
    assert _object_in_scope(MEMBER, mine, ASSIGNED) is True
    assert _object_in_scope(MEMBER, theirs, ASSIGNED) is False


@pytest.mark.unit
@pytest.mark.parametrize("link", [None, SimpleNamespace(assigned_to_id=None)])
def test_missing_links_fail_closed(link):
    assert (
        _object_in_scope(MEMBER, _obj("escalation__assigned_to", escalation=link), ASSIGNED)
        is False
    )


@pytest.mark.unit
def test_another_organisation_is_refused_even_when_assigned():
    obj = _obj(
        "escalation__assigned_to",
        organisation_id=2,
        escalation=SimpleNamespace(assigned_to_id=7),
    )
    assert _object_in_scope(MEMBER, obj, ASSIGNED) is False
