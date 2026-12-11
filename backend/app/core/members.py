"""Shared member lookups and the `assigned` list filter (Tasks 5.07, 5.08).

Staff APIs in several apps name a member by `public_id` (an assignee) or filter
lists by assignment. The rules live here once: a member is always looked up inside
the request's organisation, so a foreign or unknown id is the same validation error.
"""

import uuid

from rest_framework import serializers

from core.exceptions import DomainValidationError


def find_member(request, public_id):
    """The organisation member with this public id, or DomainValidationError.

    Status is not checked here; services decide whether the member may be assigned.
    """
    member = (
        type(request.membership)
        .objects.filter(organisation=request.organisation, public_id=public_id)
        .first()
    )
    if member is None:
        raise DomainValidationError("Unknown member.")
    return member


def parse_assigned_filter(value):
    """Validate the `assigned` query value: me, unassigned, or a member public id."""
    if value in ("me", "unassigned"):
        return value
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise serializers.ValidationError("Use me, unassigned or a member id.") from exc


def apply_assigned_filter(queryset, assigned, membership):
    """Filter a queryset that has an `assigned_to` membership FK."""
    if assigned == "me":
        return queryset.filter(assigned_to=membership)
    if assigned == "unassigned":
        return queryset.filter(assigned_to__isnull=True)
    if assigned is not None:
        return queryset.filter(assigned_to__public_id=assigned)
    return queryset
