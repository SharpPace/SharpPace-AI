"""Shared fixtures for knowledge tests.

Organisations and users are fetched through the app registry (`apps.get_model`
and `get_user_model`), never imported from the `organisations` app, because the
`knowledge` domain app may not import another domain app
(core/tests/test_app_structure.py scans every .py file, tests included).
"""

import hashlib
import hmac
import time
import uuid

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model

try:  # redis is an Appendix L dependency; may be absent before incorporation.
    import redis as _redis
except ImportError:  # pragma: no cover - exercised only without the package
    _redis = None

PASSWORD = "Correct-Horse-9-battery"  # noqa: S105 - test fixture
INTERNAL_TOKEN = "website-pages-internal-token"  # noqa: S105 - test fixture
NONCE_REDIS_URL = "redis://127.0.0.1:6379/1"
INTERNAL_MAX_AGE = 300


def _redis_available():
    if _redis is None:
        return False
    try:
        client = _redis.Redis.from_url(NONCE_REDIS_URL, socket_connect_timeout=0.25)
        client.ping()
        return True
    except Exception:  # noqa: BLE001 - any failure means "no Redis for this run"
        return False


needs_redis = pytest.mark.skipif(not _redis_available(), reason="no Redis at nonce URL")


def sign_internal(path, body, *, method="PATCH", ts=None, nonce=None):
    """Signed headers for an internal request (same canonical string as the AI client)."""
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{ts}.{nonce}.{digest}".encode()
    signature = hmac.new(INTERNAL_TOKEN.encode(), canonical, hashlib.sha256).hexdigest()
    return {
        "HTTP_X_SHARPPACE_TIMESTAMP": str(ts),
        "HTTP_X_SHARPPACE_NONCE": nonce,
        "HTTP_X_SHARPPACE_SIGNATURE": signature,
    }


def make_org(name="Acme Retail", slug="acme-retail"):
    organisation_model = apps.get_model("organisations", "Organisation")
    return organisation_model.objects.create(name=name, slug=slug)


def make_user(email="kb-author@example.com"):
    return get_user_model().objects.create_user(email=email, password=PASSWORD)
