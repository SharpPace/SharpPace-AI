"""Widget configuration, origin allowlist, session tokens and rate limits (Task 9.05).

The widget key is a public identifier, not a secret. What protects a widget is the
exact Origin allowlist plus a signed session token bound to
(organisation, conversation, visitor hash). The token is not a login.
"""

import ipaddress
import secrets
from urllib.parse import urlsplit

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction

from conversations.models import Conversation, CustomerRecord, WidgetConfig
from conversations.services import hash_visitor_token
from core.audit import record_domain_event
from core.exceptions import DomainConflictError, DomainValidationError

__all__ = [
    "MAX_ORIGINS",
    "SESSION_SALT",
    "RateLimited",
    "authorise_session",
    "client_ip",
    "create_widget_config",
    "enforce_rate_limit",
    "hash_visitor_token",
    "issue_session_token",
    "normalise_origin",
    "origin_is_allowed_anywhere",
    "read_session_token",
    "resolve_config",
    "rotate_widget_key",
    "set_active",
    "set_allowed_origins",
    "start_conversation",
]

MAX_ORIGINS = 20
SESSION_SALT = "sharppace.widget.session.v1"
_KEY_PREFIX = "wk_"
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})
_DEFAULT_PORTS = {"http": 80, "https": 443}
_CLAIMS = ("org", "conversation", "visitor")


class RateLimited(Exception):
    """A widget rate limit is used up; `retry_after` is the window in seconds."""

    def __init__(self, retry_after):
        super().__init__("Too many requests.")
        self.retry_after = retry_after


# --- origins -------------------------------------------------------------------


def normalise_origin(value):
    """Return the canonical `scheme://host[:port]` or None when not a plain origin."""
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if scheme not in _DEFAULT_PORTS or not host or "*" in value:
        return None
    if parts.path or parts.query or parts.fragment or parts.username or parts.password:
        return None
    if scheme == "http" and host not in _LOCAL_HOSTS:
        return None
    suffix = f":{port}" if port is not None and port != _DEFAULT_PORTS[scheme] else ""
    return f"{scheme}://{host}{suffix}"


def _clean_origins(origins):
    if not isinstance(origins, (list, tuple)) or not origins:
        raise DomainValidationError("At least one allowed origin is required.")
    if len(origins) > MAX_ORIGINS:
        raise DomainValidationError(f"At most {MAX_ORIGINS} origins are allowed.")
    cleaned = []
    for origin in origins:
        normal = normalise_origin(origin)
        if normal is None:
            raise DomainValidationError(
                "An origin is scheme://host[:port], with https (http only for localhost)."
            )
        if normal not in cleaned:
            cleaned.append(normal)
    return cleaned


# --- config ----------------------------------------------------------------------


def _new_key():
    return _KEY_PREFIX + secrets.token_urlsafe(32)


def _audit(config, event_type, payload, actor=None):
    record_domain_event(
        event_type=event_type,
        entity_type="widget",
        entity_ref=str(config.public_id),
        organisation_id=config.organisation_id,
        actor_type="member" if actor is not None else "system",
        actor_membership_id=getattr(actor, "pk", None),
        actor_user_id=getattr(actor, "user_id", None),
        redacted_payload=payload,
    )


def create_widget_config(agent, *, allowed_origins, actor=None):
    origins = _clean_origins(allowed_origins)
    if WidgetConfig.objects.filter(organisation_id=agent.organisation_id, agent=agent).exists():
        raise DomainConflictError("This agent already has a widget.")
    try:
        with transaction.atomic():
            config = WidgetConfig.objects.create(
                organisation_id=agent.organisation_id,
                agent=agent,
                widget_key=_new_key(),
                allowed_origins=origins,
            )
            _audit(config, "widget.created", {"origins": len(origins)}, actor)
    except IntegrityError as exc:
        raise DomainConflictError("This agent already has a widget.") from exc
    return config


def rotate_widget_key(config, actor=None):
    with transaction.atomic():
        config.widget_key = _new_key()
        config.save(update_fields=["widget_key", "updated_at"])
        _audit(config, "widget.key_rotated", {"rotated": True}, actor)
    return config


def set_allowed_origins(config, origins, actor=None):
    config.allowed_origins = _clean_origins(origins)
    with transaction.atomic():
        config.save(update_fields=["allowed_origins", "updated_at"])
        _audit(config, "widget.origins_changed", {"origins": len(config.allowed_origins)}, actor)
    return config


def set_active(config, active, actor=None):
    config.is_active = bool(active)
    with transaction.atomic():
        config.save(update_fields=["is_active", "updated_at"])
        _audit(config, "widget.activated" if config.is_active else "widget.deactivated", {}, actor)
    return config


def resolve_config(widget_key, origin):
    """The active config for this key whose allowlist holds exactly this Origin, or None."""
    normal = normalise_origin(origin)
    if normal is None or not isinstance(widget_key, str) or not widget_key:
        return None
    config = (
        WidgetConfig.objects.select_related("organisation", "agent")
        .filter(widget_key=widget_key, is_active=True)
        .first()
    )
    if config is None or normal not in config.allowed_origins:
        return None
    return config


def origin_is_allowed_anywhere(origin):
    """Preflight check: some active widget allows this Origin (no key is sent on a preflight)."""
    normal = normalise_origin(origin)
    if normal is None:
        return False
    return any(
        normal in origins
        for origins in WidgetConfig.objects.filter(is_active=True).values_list(
            "allowed_origins", flat=True
        )
    )


# --- session tokens ----------------------------------------------------------------


def issue_session_token(organisation_public_id, conversation_public_id, visitor_hash):
    return signing.dumps(
        {
            "org": str(organisation_public_id),
            "conversation": str(conversation_public_id),
            "visitor": visitor_hash,
        },
        salt=SESSION_SALT,
    )


def read_session_token(token):
    """The claims of a valid, unexpired token, or None."""
    if not isinstance(token, str) or not token:
        return None
    try:
        claims = signing.loads(token, salt=SESSION_SALT, max_age=settings.WIDGET_SESSION_TTL_S)
    except signing.BadSignature:
        return None
    if not isinstance(claims, dict) or not all(isinstance(claims.get(k), str) for k in _CLAIMS):
        return None
    return {key: claims[key] for key in _CLAIMS}


# --- rate limits ----------------------------------------------------------------------


def client_ip(meta):
    """The caller's address for per-IP limits.

    `X-Forwarded-For` is trusted only for `WIDGET_TRUSTED_PROXY_COUNT` proxies we run:
    the client is then the Nth address from the right, so a caller cannot choose it by
    prepending entries. With no trusted proxies the header is ignored.
    """
    remote = meta.get("REMOTE_ADDR", "")
    count = settings.WIDGET_TRUSTED_PROXY_COUNT
    if count <= 0:
        return remote
    parts = [p.strip() for p in meta.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
    if len(parts) < count:
        return remote
    candidate = parts[-count]
    try:
        ipaddress.ip_address(candidate)
    except ValueError:
        return remote
    return candidate


def enforce_rate_limit(tier, ident):
    """Count one request against `tier` for `ident`; raise RateLimited past the limit."""
    limit, window = settings.WIDGET_RATE_LIMITS[tier]
    key = f"widget:rl:{tier}:{ident}"
    cache.add(key, 0, timeout=window)
    try:
        count = cache.incr(key)
    except ValueError:  # expired between add and incr
        cache.add(key, 1, timeout=window)
        count = 1
    if count > limit:
        raise RateLimited(window)


# --- visitor conversations ------------------------------------------------------------


def start_conversation(config, *, visitor_token=None, display_name="", email=""):
    """Open a widget conversation; return (conversation, visitor_token, session_token).

    The raw visitor token is never stored: only its digest is. A returning visitor
    (same token, same organisation) keeps one customer record.
    """
    visitor_token = visitor_token or secrets.token_urlsafe(32)
    digest = hash_visitor_token(visitor_token)
    with transaction.atomic():
        customer, _ = CustomerRecord.objects.get_or_create(
            organisation_id=config.organisation_id, visitor_token_hash=digest
        )
        changed = []
        if display_name and customer.display_name != display_name:
            customer.display_name = display_name
            changed.append("display_name")
        if email and customer.email != email.strip().lower():
            customer.email = email
            changed.append("email")
        if changed:
            customer.save(update_fields=[*changed, "updated_at"])
        conversation = Conversation.objects.create(
            organisation_id=config.organisation_id,
            agent=config.agent,
            customer=customer,
        )
    session = issue_session_token(config.organisation.public_id, conversation.public_id, digest)
    return conversation, visitor_token, session


def authorise_session(config, conversation_public_id, token):
    """The conversation this token may use under this widget, or None.

    Every refusal (forged, expired, another conversation, another organisation or
    agent, an anonymised or changed visitor, an unknown id) is the same None.
    """
    claims = read_session_token(token)
    if claims is None:
        return None
    if claims["org"] != str(config.organisation.public_id):
        return None
    if claims["conversation"] != str(conversation_public_id):
        return None
    try:
        conversation = (
            Conversation.objects.select_related("organisation", "agent", "customer")
            .filter(
                organisation_id=config.organisation_id,
                agent_id=config.agent_id,
                public_id=conversation_public_id,
            )
            .first()
        )
    except (ValueError, TypeError, DjangoValidationError):  # not a UUID
        return None
    if conversation is None:
        return None
    customer = conversation.customer
    if customer.anonymised_at is not None or customer.visitor_token_hash != claims["visitor"]:
        return None
    return conversation
