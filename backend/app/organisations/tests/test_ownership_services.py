"""Task 3.12 — ownership and offboarding service tests (OW3–OW6).

Written before the implementation (CLAUDE.md section 4, step 4). Until
`grant_ownership`, `transfer_ownership`, `revoke_membership` and `suspend_membership`
exist in `organisations.services`, the import below fails with ImportError. That is
the expected red state.

Decisions these tests encode (proposal in Markdown, awaiting project-owner
approval; the owner may change any of them, and the tests change with them):

- OW3: `grant_ownership` makes an active membership an owner. It is idempotent.
  It refuses another organisation's membership and an inactive one.
- OW4: `grant_ownership`, `transfer_ownership`, `revoke_membership` and
  `suspend_membership` lock the parent Organisation row first (`FOR UPDATE`). That
  holds even in an organisation with zero ownership rows. The last active owner can
  never be released.
- OW5: `transfer_ownership` requires an active owner as actor. It keeps at least one
  owner. It sets `updated_at` on the ended ownership, bumps both membership
  versions, and audits with the actor's membership.
- OW6: `revoke_membership` needs `members.remove`. `suspend_membership` needs
  `members.suspend`. Both use the actor's membership, not the User, for the audit
  foreign key. Both refuse to release the last owner.

Tests lock on captured SQL. They don't mock the lock.
"""

from datetime import timedelta

import pytest
from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainPermissionError, DomainValidationError
from organisations.models import OrganisationMembership, OrganisationOwnership
from organisations.services import (
    grant_ownership,
    revoke_membership,
    suspend_membership,
    transfer_ownership,
)
from organisations.tests.helpers import grant_permission, make_member, make_org

ACTIVE = OrganisationOwnership.Status.ACTIVE
ENDED = OrganisationOwnership.Status.ENDED


def _owner(organisation, email):
    membership = make_member(organisation, email)
    grant_ownership(organisation=organisation, membership=membership)
    return membership


def _active_owners(organisation):
    return set(
        OrganisationOwnership.objects.filter(organisation=organisation, status=ACTIVE).values_list(
            "membership_id", flat=True
        )
    )


def _version(membership):
    return OrganisationMembership.objects.get(pk=membership.pk).authorization_version


def _audit(event_type):
    return apps.get_model("audit", "AuthorizationAuditEvent").objects.filter(event_type=event_type)


def _captured_sql(call):
    with CaptureQueriesContext(connection) as context:
        call()
    return [query["sql"] for query in context.captured_queries]


def _locks_organisation(statements):
    return any(
        "FOR UPDATE" in statement and "organisations_organisation" in statement
        for statement in statements
    )


# --- OW3: grant_ownership ------------------------------------------------------


@pytest.mark.django_db
def test_grant_ownership_makes_an_active_member_an_owner():
    org = make_org()
    member = make_member(org, "member@example.com")
    grant_ownership(organisation=org, membership=member)
    assert _active_owners(org) == {member.pk}


@pytest.mark.django_db
def test_grant_ownership_is_idempotent():
    org = make_org()
    member = make_member(org, "member@example.com")
    first = grant_ownership(organisation=org, membership=member)
    second = grant_ownership(organisation=org, membership=member)
    assert first.pk == second.pk
    assert OrganisationOwnership.objects.filter(organisation=org, membership=member).count() == 1


@pytest.mark.django_db
def test_grant_ownership_refuses_a_membership_from_another_organisation():
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    with pytest.raises(DomainValidationError):
        grant_ownership(organisation=acme, membership=make_member(globex, "member@example.com"))


@pytest.mark.django_db
def test_grant_ownership_refuses_an_inactive_membership():
    org = make_org()
    member = make_member(org, "suspended@example.com", status="suspended")
    with pytest.raises(DomainValidationError):
        grant_ownership(organisation=org, membership=member)
    assert _active_owners(org) == set()


@pytest.mark.django_db
def test_grant_ownership_locks_the_organisation_row():
    org = make_org()
    member = make_member(org, "member@example.com")
    statements = _captured_sql(lambda: grant_ownership(organisation=org, membership=member))
    assert _locks_organisation(statements)


# --- OW5: transfer_ownership ----------------------------------------------------


@pytest.mark.django_db
def test_transfer_moves_ownership_and_keeps_exactly_one_owner():
    org = make_org()
    old, new = _owner(org, "old@example.com"), make_member(org, "new@example.com")
    transfer_ownership(organisation=org, from_membership=old, to_membership=new, actor=old.user)
    assert _active_owners(org) == {new.pk}
    ended = OrganisationOwnership.objects.get(membership=old)
    assert ended.status == ENDED
    assert ended.ended_at is not None


@pytest.mark.django_db
def test_transfer_sets_updated_at_on_the_ended_ownership():
    org = make_org()
    old, new = _owner(org, "old@example.com"), make_member(org, "new@example.com")
    moment = timezone.now() + timedelta(days=1)
    transfer_ownership(
        organisation=org, from_membership=old, to_membership=new, actor=old.user, now=moment
    )
    assert OrganisationOwnership.objects.get(membership=old).updated_at == moment


@pytest.mark.django_db
def test_transfer_bumps_both_membership_versions():
    org = make_org()
    old, new = _owner(org, "old@example.com"), make_member(org, "new@example.com")
    before_old, before_new = _version(old), _version(new)
    transfer_ownership(organisation=org, from_membership=old, to_membership=new, actor=old.user)
    assert _version(old) == before_old + 1
    assert _version(new) == before_new + 1


@pytest.mark.django_db
def test_transfer_audits_with_the_actor_membership():
    org = make_org()
    old, new = _owner(org, "old@example.com"), make_member(org, "new@example.com")
    transfer_ownership(organisation=org, from_membership=old, to_membership=new, actor=old.user)
    event = _audit("ownership.transferred").get()
    assert event.actor_membership_id == old.pk
    assert event.target_ref == str(new.public_id)
    assert event.context == {"from": str(old.public_id)}


@pytest.mark.django_db
def test_transfer_refused_for_a_non_owner_actor():
    org = make_org()
    old, new = _owner(org, "old@example.com"), make_member(org, "new@example.com")
    admin = make_member(org, "admin@example.com")
    grant_permission(org, admin, "members.remove")
    with pytest.raises(DomainPermissionError):
        transfer_ownership(
            organisation=org, from_membership=old, to_membership=new, actor=admin.user
        )
    assert _active_owners(org) == {old.pk}


@pytest.mark.django_db
def test_transfer_refused_for_an_actor_from_another_organisation():
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    old, new = _owner(acme, "old@example.com"), make_member(acme, "new@example.com")
    outsider_owner = _owner(globex, "globex-owner@example.com")
    with pytest.raises(DomainPermissionError):
        transfer_ownership(
            organisation=acme,
            from_membership=old,
            to_membership=new,
            actor=outsider_owner.user,
        )
    assert _active_owners(acme) == {old.pk}


@pytest.mark.django_db
def test_transfer_refused_when_the_current_owner_is_not_an_owner():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    not_owner = make_member(org, "plain@example.com")
    successor = make_member(org, "new@example.com")
    with pytest.raises(DomainValidationError):
        transfer_ownership(
            organisation=org,
            from_membership=not_owner,
            to_membership=successor,
            actor=owner.user,
        )


@pytest.mark.django_db
def test_transfer_refused_to_the_same_member():
    org = make_org()
    old = _owner(org, "old@example.com")
    with pytest.raises(DomainValidationError):
        transfer_ownership(organisation=org, from_membership=old, to_membership=old, actor=old.user)
    assert _active_owners(org) == {old.pk}


@pytest.mark.django_db
def test_transfer_refused_for_an_inactive_successor_and_leaves_the_owner_unchanged():
    org = make_org()
    old = _owner(org, "old@example.com")
    suspended = make_member(org, "suspended@example.com", status="suspended")
    with pytest.raises(DomainValidationError):
        transfer_ownership(
            organisation=org, from_membership=old, to_membership=suspended, actor=old.user
        )
    assert _active_owners(org) == {old.pk}
    assert not OrganisationOwnership.objects.filter(membership=suspended).exists()


@pytest.mark.django_db
def test_transfer_refused_for_a_successor_from_another_organisation():
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    old = _owner(acme, "old@example.com")
    foreign = make_member(globex, "foreign@example.com")
    with pytest.raises(DomainValidationError):
        transfer_ownership(
            organisation=acme, from_membership=old, to_membership=foreign, actor=old.user
        )
    assert _active_owners(acme) == {old.pk}


@pytest.mark.django_db
def test_transfer_locks_the_organisation_row():
    org = make_org()
    old, new = _owner(org, "old@example.com"), make_member(org, "new@example.com")
    statements = _captured_sql(
        lambda: transfer_ownership(
            organisation=org, from_membership=old, to_membership=new, actor=old.user
        )
    )
    assert _locks_organisation(statements)


# --- OW6: revoke_membership ------------------------------------------------------


@pytest.mark.django_db
def test_revoke_requires_members_remove():
    org = make_org()
    _owner(org, "owner@example.com")
    viewer = make_member(org, "viewer@example.com")
    target = make_member(org, "target@example.com")
    with pytest.raises(DomainPermissionError):
        revoke_membership(organisation=org, membership=target, actor=viewer.user)
    target.refresh_from_db()
    assert target.status == OrganisationMembership.Status.ACTIVE


@pytest.mark.django_db
def test_revoke_by_a_holder_of_members_remove_revokes_the_membership():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    target = _owner(org, "second-owner@example.com")
    revoke_membership(organisation=org, membership=target, actor=owner.user)
    target.refresh_from_db()
    assert target.status == OrganisationMembership.Status.REVOKED


@pytest.mark.django_db
def test_revoke_ends_the_revoked_members_ownership_with_updated_at():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    target = _owner(org, "second-owner@example.com")
    moment = timezone.now() + timedelta(days=2)
    revoke_membership(organisation=org, membership=target, actor=owner.user, now=moment)
    ended = OrganisationOwnership.objects.get(membership=target)
    assert ended.status == ENDED
    assert ended.ended_at == moment
    assert ended.updated_at == moment
    assert _active_owners(org) == {owner.pk}


@pytest.mark.django_db
def test_revoke_bumps_the_target_version():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    target = make_member(org, "target@example.com")
    before = _version(target)
    revoke_membership(organisation=org, membership=target, actor=owner.user)
    assert _version(target) == before + 1


@pytest.mark.django_db
def test_revoke_audits_with_the_actor_membership_not_the_user():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    target = make_member(org, "target@example.com")
    revoke_membership(organisation=org, membership=target, actor=owner.user)
    event = _audit("membership.revoked").get()
    assert event.actor_membership_id == owner.pk


@pytest.mark.django_db
def test_last_owner_cannot_be_revoked():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    with pytest.raises(DomainConflictError):
        revoke_membership(organisation=org, membership=owner, actor=owner.user)
    owner.refresh_from_db()
    assert owner.status == OrganisationMembership.Status.ACTIVE
    assert _active_owners(org) == {owner.pk}


@pytest.mark.django_db
def test_revoking_an_inactive_membership_conflicts():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.remove")
    gone = make_member(org, "gone@example.com", status="revoked")
    with pytest.raises(DomainConflictError):
        revoke_membership(organisation=org, membership=gone, actor=owner.user)


@pytest.mark.django_db
def test_revoke_refused_for_a_membership_from_another_organisation():
    acme = make_org("Acme Retail", "acme-retail")
    globex = make_org("Globex", "globex")
    owner = _owner(acme, "owner@example.com")
    grant_permission(acme, owner, "members.remove")
    foreign = make_member(globex, "foreign@example.com")
    with pytest.raises(DomainValidationError):
        revoke_membership(organisation=acme, membership=foreign, actor=owner.user)


@pytest.mark.django_db
def test_revoke_locks_the_organisation_even_with_zero_owner_rows():
    org = make_org()
    actor = make_member(org, "actor@example.com")
    grant_permission(org, actor, "members.remove")
    target = make_member(org, "target@example.com")
    assert OrganisationOwnership.objects.filter(organisation=org).count() == 0
    statements = _captured_sql(
        lambda: revoke_membership(organisation=org, membership=target, actor=actor.user)
    )
    assert _locks_organisation(statements)


# --- OW6: suspend_membership ----------------------------------------------------


@pytest.mark.django_db
def test_suspend_requires_members_suspend_not_members_remove():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    remover = make_member(org, "remover@example.com")
    grant_permission(org, remover, "members.remove")
    target = make_member(org, "target@example.com")
    with pytest.raises(DomainPermissionError):
        suspend_membership(organisation=org, membership=target, actor=remover.user)
    target.refresh_from_db()
    assert target.status == OrganisationMembership.Status.ACTIVE
    assert _active_owners(org) == {owner.pk}


@pytest.mark.django_db
def test_suspend_sets_suspended_and_audits_with_the_actor_membership():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.suspend")
    target = make_member(org, "target@example.com")
    suspend_membership(organisation=org, membership=target, actor=owner.user)
    target.refresh_from_db()
    assert target.status == OrganisationMembership.Status.SUSPENDED
    event = _audit("membership.suspended").get()
    assert event.actor_membership_id == owner.pk


@pytest.mark.django_db
def test_suspend_bumps_the_target_version():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.suspend")
    target = make_member(org, "target@example.com")
    before = _version(target)
    suspend_membership(organisation=org, membership=target, actor=owner.user)
    assert _version(target) == before + 1


@pytest.mark.django_db
def test_last_owner_cannot_be_suspended():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.suspend")
    with pytest.raises(DomainConflictError):
        suspend_membership(organisation=org, membership=owner, actor=owner.user)
    owner.refresh_from_db()
    assert owner.status == OrganisationMembership.Status.ACTIVE


@pytest.mark.django_db
def test_suspend_locks_the_organisation_row():
    org = make_org()
    owner = _owner(org, "owner@example.com")
    grant_permission(org, owner, "members.suspend")
    target = make_member(org, "target@example.com")
    statements = _captured_sql(
        lambda: suspend_membership(organisation=org, membership=target, actor=owner.user)
    )
    assert _locks_organisation(statements)
