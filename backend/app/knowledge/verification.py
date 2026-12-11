"""Domain ownership verification for website sources (Task 7.02b).

An organisation proves it controls each allowed domain by serving a token file
at https://<domain>/.well-known/sharppace-verify.txt. The AI service fetches it
(SSRF guard). The network call runs with no database transaction open.
"""

from __future__ import annotations

import re
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from core.exceptions import DomainConflictError, DomainValidationError
from knowledge.domain_check_client import DomainCheckUnavailable, request_domain_check
from knowledge.models import KnowledgeDomainVerification, KnowledgeSource
from knowledge.services import _audit

TOKEN_TTL = timedelta(days=7)
MAX_CHECKS = 10
VERIFY_PATH = "/.well-known/sharppace-verify.txt"
_HOSTNAME = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def normalise_domain(domain: str) -> str:
    value = (domain or "").strip().lower().rstrip(".")
    if not _HOSTNAME.match(value):
        raise DomainValidationError("Enter a valid domain name, such as shop.example.com.")
    return value


def verification_url(domain: str) -> str:
    return f"https://{domain}{VERIFY_PATH}"


def _require_website_source(source) -> None:
    if source.source_type != KnowledgeSource.SourceType.WEBSITE:
        raise DomainValidationError("Domain verification applies to website sources only.")
    if source.status != KnowledgeSource.Status.ACTIVE:
        raise DomainValidationError("Cannot verify a domain on an archived source.")


def _allowed_domains(source) -> list[str]:
    return [normalise_domain(d) for d in (source.config or {}).get("allowed_domains", [])]


def _require_allowed(source, domain: str) -> None:
    if domain not in _allowed_domains(source):
        raise DomainValidationError("That domain is not in this source's allowed domains.")


@transaction.atomic
def start_domain_verification(*, source, domain, actor=None, actor_membership=None):
    """Issue (or reissue) the token for one allowed domain. Returns the challenge row."""
    locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
    _require_website_source(locked)
    domain = normalise_domain(domain)
    _require_allowed(locked, domain)
    row, _ = KnowledgeDomainVerification.objects.get_or_create(
        organisation_id=locked.organisation_id,
        source=locked,
        domain=domain,
    )
    row = KnowledgeDomainVerification.objects.select_for_update().get(pk=row.pk)
    if row.verified_at is None:
        row.token = secrets.token_urlsafe(32)
        row.expires_at = timezone.now() + TOKEN_TTL
        row.attempts = 0
        row.last_reason = ""
        row.save(update_fields=["token", "expires_at", "attempts", "last_reason", "updated_at"])
        _audit(
            locked.organisation_id,
            "knowledge.domain.verification_started",
            "knowledge_source",
            locked.public_id,
            actor,
            actor_membership,
            {"domain": domain},
        )
    return row


def _reserve_attempt(source, domain: str) -> str:
    """Transaction 1: count one check and return the token to present. No network."""
    with transaction.atomic():
        locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
        _require_website_source(locked)
        _require_allowed(locked, domain)
        row = (
            KnowledgeDomainVerification.objects.select_for_update()
            .filter(source=locked, domain=domain)
            .first()
        )
        if row is None:
            raise DomainValidationError("Start the verification for this domain first.")
        if row.verified_at is not None:
            return ""
        now = timezone.now()
        if row.expires_at is None or row.expires_at < now:
            raise DomainValidationError("The verification token has expired; start again.")
        if row.attempts >= MAX_CHECKS:
            raise DomainConflictError("Too many checks for this domain; start verification again.")
        row.attempts += 1
        row.last_checked_at = now
        row.save(update_fields=["attempts", "last_checked_at", "updated_at"])
        return row.token


def check_domain_verification(*, source, domain, actor=None, actor_membership=None):
    """Check the token file for one domain. Returns the challenge row."""
    domain = normalise_domain(domain)
    token = _reserve_attempt(source, domain)
    if not token:
        return KnowledgeDomainVerification.objects.get(source=source, domain=domain)

    # No transaction and no row lock are held while the AI service fetches.
    try:
        result = request_domain_check(domain=domain, token=token)
    except DomainCheckUnavailable as exc:
        raise DomainConflictError(
            "The verification service is unavailable; try again shortly."
        ) from exc

    with transaction.atomic():
        locked = KnowledgeSource.objects.select_for_update().get(pk=source.pk)
        row = KnowledgeDomainVerification.objects.select_for_update().get(
            source=locked, domain=domain
        )
        if row.token != token:
            # The owner restarted the challenge while the fetch ran; this answer is stale.
            raise DomainConflictError("The verification was restarted; check again.")
        row.last_reason = result.reason
        if result.verified:
            row.verified_at = timezone.now()
            row.token = ""
            row.expires_at = None
            row.save(
                update_fields=[
                    "last_reason",
                    "verified_at",
                    "token",
                    "expires_at",
                    "updated_at",
                ]
            )
            _audit(
                locked.organisation_id,
                "knowledge.domain.verified",
                "knowledge_source",
                locked.public_id,
                actor,
                actor_membership,
                {"domain": domain},
            )
            _mark_source_if_all_verified(locked)
        else:
            row.save(update_fields=["last_reason", "updated_at"])
    return row


def _mark_source_if_all_verified(source) -> None:
    allowed = set(_allowed_domains(source))
    verified = set(
        source.domain_verifications.filter(verified_at__isnull=False).values_list(
            "domain", flat=True
        )
    )
    if allowed and allowed <= verified and source.domain_verified_at is None:
        source.domain_verified_at = timezone.now()
        source.save(update_fields=["domain_verified_at", "updated_at"])


def list_domain_verifications(*, source):
    return KnowledgeDomainVerification.objects.filter(source=source).order_by("domain")
