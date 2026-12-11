"""Django -> Platform Planner client, hop 1 (Task 9.02).

Stdlib only (no new dependency), like the Phase 7 domain-check client. One signed POST
to the planner's own `/api/v1/orchestrate`, signed with the Phase 6 canonical string and
an `X-Key-Id` so keys can rotate. Redirects are refused (a redirect would carry the
signed request elsewhere), the answer size is bounded, and every transport problem
becomes `PlannerUnavailable` with a fixed message: no secrets, no raw response text.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.utils.module_loading import import_string

ORCHESTRATE_PATH = "/api/v1/orchestrate"
MAX_RESPONSE_BYTES = 256 * 1024
MIN_KEY_BYTES = 32
_PERMITTED_SCHEMES = frozenset({"http", "https"})


class PlannerUnavailable(Exception):
    """The planner did not give a usable answer. The caller hands the conversation over."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _sign(key, *, timestamp, nonce, body):
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"POST.{ORCHESTRATE_PATH}.{timestamp}.{nonce}.{digest}".encode()
    return hmac.new(key.encode(), canonical, hashlib.sha256).hexdigest()


def _configuration():
    base_url = settings.PLANNER_BASE_URL
    key_id = settings.PLANNER_KEY_ID
    key = settings.PLANNER_SIGNING_KEY
    if not (base_url and key_id and key):
        raise PlannerUnavailable("The planner is not configured.")
    if len(key.encode()) < MIN_KEY_BYTES:
        raise PlannerUnavailable("The planner signing key is too short.")
    if urllib.parse.urlsplit(base_url).scheme not in _PERMITTED_SCHEMES:
        raise PlannerUnavailable("The planner URL must be http or https.")
    return base_url.rstrip("/") + ORCHESTRATE_PATH, key_id, key


class HttpPlannerClient:
    def orchestrate(self, payload):
        url, key_id, key = _configuration()
        body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        timestamp = int(time.time())
        nonce = secrets.token_hex(16)
        headers = {
            "Content-Type": "application/json",
            "X-Key-Id": key_id,
            "X-SharpPace-Timestamp": str(timestamp),
            "X-SharpPace-Nonce": nonce,
            "X-SharpPace-Signature": _sign(key, timestamp=timestamp, nonce=nonce, body=body),
        }
        # The scheme was validated in _configuration; only http(s) reaches the opener.
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310
        try:
            with _OPENER.open(request, timeout=settings.PLANNER_TIMEOUT_S) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise PlannerUnavailable("The planner did not answer.") from exc
        if len(raw) > MAX_RESPONSE_BYTES:
            raise PlannerUnavailable("The planner answer is too large.")
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise PlannerUnavailable("The planner answer is not JSON.") from exc
        if not isinstance(data, dict):
            raise PlannerUnavailable("The planner answer is malformed.")
        return data


def get_planner_client():
    """The configured planner client (overridden in tests through PLANNER_CLIENT)."""
    return import_string(settings.PLANNER_CLIENT)()
