"""Django → AI client for one domain-ownership check (Task 7.02b).

Stdlib only (no new dependency). The request is signed with the same canonical
string the AI service verifies. Redirects are refused: the check is one POST to
the AI service's own URL, and a redirect would send the signed request elsewhere.
"""

from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from knowledge.internal_auth import (
    OUTBOUND_NONCE_HEADER,
    OUTBOUND_SIGNATURE_HEADER,
    OUTBOUND_TIMESTAMP_HEADER,
    sign_request,
)

DOMAIN_CHECK_PATH = "/api/v1/knowledge/internal/domain-checks"
_MAX_RESPONSE_BYTES = 4096
_PERMITTED_SCHEMES = frozenset({"http", "https"})


class DomainCheckUnavailable(Exception):
    """The AI service did not give a usable answer. The caller may retry."""


@dataclass(frozen=True, slots=True)
class DomainCheckResult:
    verified: bool
    reason: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def request_domain_check(*, domain: str, token: str) -> DomainCheckResult:
    body = json.dumps(
        {"domain": domain, "token": token},
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    timestamp = int(time.time())
    nonce = secrets.token_hex(16)
    headers = {
        "Content-Type": "application/json",
        OUTBOUND_TIMESTAMP_HEADER: str(timestamp),
        OUTBOUND_NONCE_HEADER: nonce,
        OUTBOUND_SIGNATURE_HEADER: sign_request(
            token=settings.AI_INTERNAL_TOKEN,
            method="POST",
            path=DOMAIN_CHECK_PATH,
            timestamp=timestamp,
            nonce=nonce,
            body=body,
        ),
    }
    url = settings.AI_SERVICE_BASE_URL.rstrip("/") + DOMAIN_CHECK_PATH
    if urllib.parse.urlsplit(url).scheme not in _PERMITTED_SCHEMES:
        raise ImproperlyConfigured("AI_SERVICE_BASE_URL must be an http or https URL")
    # Scheme validated above; only http(s) reaches urlopen.
    request = urllib.request.Request(  # noqa: S310
        url,
        data=body,
        headers=headers,
        method="POST",
    )
    try:
        with _OPENER.open(request, timeout=settings.KNOWLEDGE_DOMAIN_CHECK_TIMEOUT_S) as response:
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DomainCheckUnavailable("the AI service did not answer") from exc
    if len(raw) > _MAX_RESPONSE_BYTES:
        raise DomainCheckUnavailable("the AI service answer is too large")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise DomainCheckUnavailable("the AI service answer is not JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("verified"), bool):
        raise DomainCheckUnavailable("the AI service answer is malformed")
    return DomainCheckResult(
        verified=data["verified"],
        reason=str(data.get("reason", ""))[:32],
    )
