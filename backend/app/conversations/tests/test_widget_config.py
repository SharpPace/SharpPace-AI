"""Task 9.05 — widget configuration, origin allowlist and session tokens (RED first).

- WC1: one widget per agent; the `widget_key` is a public, rotatable identifier
  (`wk_` + 32 random bytes). Rotation makes the old key stop working at once.
- WC2: allowed origins are exact `scheme://host[:port]` values (no path, wildcard or
  credentials); plain http only for localhost. A request's Origin must match exactly.
- WC3: the config belongs to the agent's organisation (app layer and OB-2 composite FK).
- WC4: a session token is signed, expires, and is bound to
  (organisation, conversation, visitor hash). It is not a login.
- WC5: audit events carry ids only, never the key.
"""

import pytest
from django.apps import apps
from django.db import IntegrityError, transaction
from django.test import override_settings

from conversations import widget
from conversations.models import WidgetConfig
from core.exceptions import DomainConflictError, DomainValidationError
from core.tests.factories import make_org, make_published_agent

ORIGIN = "https://shop.example.com"


def _config(org=None, origins=(ORIGIN,)):
    org = org or make_org()
    return widget.create_widget_config(make_published_agent(org), allowed_origins=list(origins))


def _events(event_type):
    return list(apps.get_model("audit", "DomainAuditEvent").objects.filter(event_type=event_type))


# ---- create / rotate / update ----------------------------------------------------


@pytest.mark.django_db
def test_create_generates_a_public_rotatable_key():
    config = _config()
    assert config.widget_key.startswith("wk_") and len(config.widget_key) >= 40
    assert config.is_active is True
    assert config.allowed_origins == [ORIGIN]
    [event] = _events("widget.created")
    assert event.entity_ref == str(config.public_id)
    assert config.widget_key not in str(event.redacted_payload)
    assert _config().widget_key != config.widget_key


@pytest.mark.django_db
def test_origins_are_normalised_and_deduplicated():
    config = _config(origins=["HTTPS://Shop.Example.com", ORIGIN, "http://localhost:3000"])
    assert config.allowed_origins == [ORIGIN, "http://localhost:3000"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "origin",
    [
        "",
        "shop.example.com",
        "https://shop.example.com/path",
        "https://shop.example.com/?q=1",
        "https://shop.example.com#frag",
        "https://*.example.com",
        "*",
        "ftp://shop.example.com",
        "http://shop.example.com",
        "https://user:pass@shop.example.com",
        "https://",
        "javascript:alert(1)",
        "https://shop.example.com:notaport",
        None,
        42,
    ],
)
def test_bad_origins_are_refused(origin):
    with pytest.raises(DomainValidationError):
        _config(origins=[origin])
    assert WidgetConfig.objects.count() == 0


@pytest.mark.django_db
def test_origin_count_is_bounded_and_the_list_must_not_be_empty():
    with pytest.raises(DomainValidationError):
        _config(origins=[])
    many = [f"https://shop{i}.example.com" for i in range(widget.MAX_ORIGINS + 1)]
    with pytest.raises(DomainValidationError):
        _config(origins=many)


@pytest.mark.django_db
def test_one_widget_per_agent():
    org = make_org()
    agent = make_published_agent(org)
    widget.create_widget_config(agent, allowed_origins=[ORIGIN])
    with pytest.raises(DomainConflictError):
        widget.create_widget_config(agent, allowed_origins=[ORIGIN])


@pytest.mark.django_db
def test_rotation_replaces_the_key_and_the_old_one_stops_working():
    config = _config()
    old = config.widget_key
    widget.rotate_widget_key(config)
    config.refresh_from_db()
    assert config.widget_key != old
    assert widget.resolve_config(old, ORIGIN) is None
    assert widget.resolve_config(config.widget_key, ORIGIN) == config
    [event] = _events("widget.key_rotated")
    assert old not in str(event.redacted_payload)
    assert config.widget_key not in str(event.redacted_payload)


@pytest.mark.django_db
def test_origins_can_be_replaced_and_the_widget_deactivated():
    config = _config()
    widget.set_allowed_origins(config, ["https://other.example.com"])
    config.refresh_from_db()
    assert widget.resolve_config(config.widget_key, ORIGIN) is None
    assert widget.resolve_config(config.widget_key, "https://other.example.com") == config
    widget.set_active(config, False)
    assert widget.resolve_config(config.widget_key, "https://other.example.com") is None
    widget.set_active(config, True)
    assert widget.resolve_config(config.widget_key, "https://other.example.com") == config


# ---- resolving a request (WC1, WC2) ---------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("key", "origin"),
    [
        ("wk_unknown", ORIGIN),
        ("", ORIGIN),
        (None, ORIGIN),
        ("KEY", None),
        ("KEY", ""),
        ("KEY", "https://evil.example.com"),
        ("KEY", "https://shop.example.com.evil.com"),
        ("KEY", "http://shop.example.com"),
        ("KEY", "https://shop.example.com:8443"),
        ("KEY", "null"),
    ],
)
def test_resolve_refuses_anything_but_the_exact_key_and_origin(key, origin):
    config = _config()
    key = config.widget_key if key == "KEY" else key
    assert widget.resolve_config(key, origin) is None


@pytest.mark.django_db
def test_resolve_matches_case_insensitively_on_the_host():
    config = _config()
    assert widget.resolve_config(config.widget_key, "https://SHOP.example.com") == config


@pytest.mark.django_db
def test_preflight_accepts_any_active_origin_and_nothing_else():
    config = _config()
    assert widget.origin_is_allowed_anywhere(ORIGIN) is True
    assert widget.origin_is_allowed_anywhere("https://evil.example.com") is False
    assert widget.origin_is_allowed_anywhere(None) is False
    widget.set_active(config, False)
    assert widget.origin_is_allowed_anywhere(ORIGIN) is False


# ---- tenant consistency (WC3) ----------------------------------------------------------


@pytest.mark.django_db
def test_the_model_refuses_another_organisations_agent():
    org, other = make_org(), make_org()
    agent = make_published_agent(other)
    with pytest.raises(Exception, match="same organisation"):
        WidgetConfig.objects.create(
            organisation=org, agent=agent, widget_key="wk_" + "a" * 43, allowed_origins=[ORIGIN]
        )


@pytest.mark.django_db
def test_the_database_refuses_a_cross_tenant_agent_even_without_save():
    org, other = make_org(), make_org()
    agent = make_published_agent(other)
    with pytest.raises(IntegrityError), transaction.atomic():
        WidgetConfig.objects.bulk_create(
            [
                WidgetConfig(
                    organisation=org,
                    agent=agent,
                    widget_key="wk_" + "b" * 43,
                    allowed_origins=[ORIGIN],
                )
            ]
        )


@pytest.mark.django_db
def test_widget_key_is_unique():
    first = _config()
    with pytest.raises(IntegrityError), transaction.atomic():
        WidgetConfig.objects.bulk_create(
            [
                WidgetConfig(
                    organisation=first.organisation,
                    agent=make_published_agent(first.organisation),
                    widget_key=first.widget_key,
                    allowed_origins=[ORIGIN],
                )
            ]
        )


# ---- session tokens (WC4) -----------------------------------------------------------------


def test_a_session_token_round_trips_its_claims():
    token = widget.issue_session_token("org-1", "conv-1", "hash-1")
    assert widget.read_session_token(token) == {
        "org": "org-1",
        "conversation": "conv-1",
        "visitor": "hash-1",
    }


@pytest.mark.parametrize("token", ["", None, "garbage", "a:b:c", 42])
def test_garbage_tokens_are_refused(token):
    assert widget.read_session_token(token) is None


def test_a_tampered_token_is_refused():
    token = widget.issue_session_token("org-1", "conv-1", "hash-1")
    assert widget.read_session_token(token[:-2] + "xx") is None
    assert widget.read_session_token("x" + token) is None


def test_an_expired_token_is_refused():
    token = widget.issue_session_token("org-1", "conv-1", "hash-1")
    with override_settings(WIDGET_SESSION_TTL_S=-1):
        assert widget.read_session_token(token) is None


def test_a_token_from_another_signing_context_is_refused():
    from django.core import signing

    foreign = signing.dumps(
        {"org": "o", "conversation": "c", "visitor": "v"}, salt="some-other-purpose"
    )
    assert widget.read_session_token(foreign) is None


def test_a_token_missing_a_claim_is_refused():
    from django.core import signing

    partial = signing.dumps({"org": "o", "conversation": "c"}, salt=widget.SESSION_SALT)
    assert widget.read_session_token(partial) is None


# ---- rate limits ---------------------------------------------------------------------------


@pytest.fixture
def _clean_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.mark.usefixtures("_clean_cache")
def test_a_limit_allows_up_to_its_count_then_refuses():
    with override_settings(WIDGET_RATE_LIMITS={"ip": (3, 60), "session": (3, 60), "org": (3, 60)}):
        for _ in range(3):
            widget.enforce_rate_limit("ip", "1.2.3.4")
        with pytest.raises(widget.RateLimited):
            widget.enforce_rate_limit("ip", "1.2.3.4")
        widget.enforce_rate_limit("ip", "5.6.7.8")


@pytest.mark.usefixtures("_clean_cache")
def test_each_tier_has_its_own_counter():
    with override_settings(WIDGET_RATE_LIMITS={"ip": (1, 60), "session": (1, 60), "org": (1, 60)}):
        widget.enforce_rate_limit("ip", "x")
        widget.enforce_rate_limit("session", "x")
        widget.enforce_rate_limit("org", "x")
        with pytest.raises(widget.RateLimited):
            widget.enforce_rate_limit("session", "x")


@pytest.mark.usefixtures("_clean_cache")
def test_an_unknown_tier_is_a_programming_error():
    with pytest.raises(KeyError):
        widget.enforce_rate_limit("galaxy", "x")


# ---- client address behind proxies ------------------------------------------------------------


def test_the_forwarded_header_is_ignored_without_trusted_proxies():
    meta = {"REMOTE_ADDR": "10.0.0.1", "HTTP_X_FORWARDED_FOR": "6.6.6.6"}
    assert widget.client_ip(meta) == "10.0.0.1"


@pytest.mark.parametrize(
    ("count", "header", "expected"),
    [
        (1, "6.6.6.6, 1.2.3.4", "1.2.3.4"),
        (1, "1.2.3.4", "1.2.3.4"),
        (2, "6.6.6.6, 1.2.3.4, 10.9.9.9", "1.2.3.4"),
        (2, "1.2.3.4", "10.0.0.1"),
        (1, "", "10.0.0.1"),
        (1, "not an ip", "10.0.0.1"),
    ],
)
def test_the_client_is_the_nth_address_from_the_right(count, header, expected):
    meta = {"REMOTE_ADDR": "10.0.0.1", "HTTP_X_FORWARDED_FOR": header}
    with override_settings(WIDGET_TRUSTED_PROXY_COUNT=count):
        assert widget.client_ip(meta) == expected


def test_a_missing_remote_address_is_an_empty_identifier():
    assert widget.client_ip({}) == ""
