"""Coverage audit, part 1: configuration and wiring edges (Phases 6 and 7).

Each test pins a behaviour that no other test exercised:

- the embedding dimension is checked against the allowed set, and accepts the
  string an environment file provides;
- the Redis-backed nonce store builds its client from a URL;
- the app factory wires the Redis nonce store and the retriever from settings;
- the embedding-provider factory picks the fake or the Bedrock provider;
- the request-path session factory needs a database URL and builds a pooled engine.

No network, database or AWS call is made: every collaborator is replaced.
"""

from __future__ import annotations

import types

import pytest
import redis
from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import async_sessionmaker

import src.main as main
from src.infrastructure.config import Settings
from src.infrastructure.internal_auth import InMemoryNonceStore
from src.infrastructure.redis_nonce_store import RedisNonceStore
from src.modules.knowledge.embeddings import dependencies as deps
from src.modules.knowledge.embeddings.bedrock import BedrockTitanEmbeddingProvider
from src.modules.knowledge.embeddings.fake import FakeEmbeddingProvider
from src.modules.knowledge.retrieval import Retriever
from src.modules.knowledge.store import session as session_mod

TOKEN = "unit-token-0123456789abcdef"  # noqa: S105 (test fixture)
DATABASE_URL = "postgresql+asyncpg://app:pw@db.test:5432/ai"


def _settings(**over) -> Settings:
    fields = {
        "internal_token": TOKEN,
        "bedrock_model_id": "us.anthropic.claude-sonnet-test-v1:0",
        "bedrock_region": "eu-west-2",
    }
    fields.update(over)
    return Settings(_env_file=None, **fields)


@pytest.fixture(autouse=True)
def _fresh_caches():
    """The factories are process-cached; each test starts and ends empty."""
    deps.get_embedding_provider.cache_clear()
    session_mod._sessionmaker.cache_clear()
    yield
    deps.get_embedding_provider.cache_clear()
    session_mod._sessionmaker.cache_clear()


# --- settings --------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("dimension", [0, 128, 2048])
def test_embedding_dimension_outside_the_allowed_set_is_refused(dimension):
    with pytest.raises(ValidationError, match="AI_EMBEDDING_DIMENSION must be"):
        _settings(embedding_dimension=dimension)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"), [("1024", 1024), ("512", 512), ("256", 256)]
)
def test_embedding_dimension_accepts_the_string_an_env_file_provides(
    monkeypatch, raw, expected
):
    """Environment values are strings. A Literal of ints rejected '1024'."""
    monkeypatch.setenv("AI_EMBEDDING_DIMENSION", raw)
    assert _settings().embedding_dimension == expected


# --- Redis nonce store -----------------------------------------------------------


class _FakeRedis:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def set(self, key, value, *, ex, nx):
        self.calls.append((key, value, ex, nx))
        return True


@pytest.mark.unit
def test_redis_nonce_store_builds_its_client_from_the_url(monkeypatch):
    client = _FakeRedis()
    seen: dict[str, str] = {}

    def fake_from_url(url):
        seen["url"] = url
        return client

    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(fake_from_url))

    store = RedisNonceStore.from_url("redis://cache.test:6379/1", key_prefix="replay")

    assert seen["url"] == "redis://cache.test:6379/1"
    assert store.check_and_record("abc", now=0, ttl_seconds=30) is True
    assert client.calls == [("replay:abc", "1", 30, True)]


# --- app factory -----------------------------------------------------------------


@pytest.mark.unit
def test_nonce_store_is_in_memory_without_a_redis_url():
    assert isinstance(main._default_nonce_store(_settings()), InMemoryNonceStore)


@pytest.mark.unit
def test_nonce_store_uses_redis_when_a_url_is_configured(monkeypatch):
    sentinel = object()
    built: dict[str, str] = {}

    def fake_from_url(url):
        built["url"] = url
        return sentinel

    monkeypatch.setattr(main.RedisNonceStore, "from_url", staticmethod(fake_from_url))
    settings = _settings(
        knowledge_nonce_redis_url=SecretStr("redis://cache.test:6379/0")
    )

    assert main._default_nonce_store(settings) is sentinel
    assert built["url"] == "redis://cache.test:6379/0"


@pytest.mark.unit
def test_retriever_is_built_only_when_knowledge_is_enabled(monkeypatch):
    monkeypatch.setattr(
        main, "get_embedding_provider", lambda: FakeEmbeddingProvider(dimension=256)
    )

    assert main._build_retriever(_settings()) is None
    assert isinstance(
        main._build_retriever(_settings(ai_knowledge_enabled=True)), Retriever
    )


# --- embedding provider factory --------------------------------------------------


@pytest.mark.unit
def test_the_fake_provider_is_chosen_for_ci(monkeypatch):
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: types.SimpleNamespace(
            embedding_provider="fake", embedding_dimension=512
        ),
    )

    provider = deps.get_embedding_provider()

    assert isinstance(provider, FakeEmbeddingProvider)
    assert provider.dimension == 512


@pytest.mark.unit
def test_the_bedrock_provider_gets_a_regional_runtime_client(monkeypatch):
    import boto3

    seen: dict[str, str] = {}

    def fake_client(service, region_name):
        seen.update(service=service, region=region_name)
        return object()

    monkeypatch.setattr(boto3, "client", fake_client)
    monkeypatch.setattr(
        deps,
        "get_settings",
        lambda: types.SimpleNamespace(
            embedding_provider="bedrock",
            bedrock_region="eu-west-2",
            embedding_model_id="amazon.titan-embed-text-v2:0",
            embedding_dimension=512,
            embed_concurrency=2,
        ),
    )

    provider = deps.get_embedding_provider()

    assert isinstance(provider, BedrockTitanEmbeddingProvider)
    assert provider.dimension == 512
    assert seen == {"service": "bedrock-runtime", "region": "eu-west-2"}


# --- request-path session --------------------------------------------------------


@pytest.mark.unit
def test_the_session_factory_needs_a_database_url(monkeypatch):
    monkeypatch.setattr(
        session_mod, "get_settings", lambda: types.SimpleNamespace(ai_database_url=None)
    )
    with pytest.raises(RuntimeError, match="AI_DATABASE_URL"):
        session_mod._sessionmaker()


@pytest.mark.unit
def test_the_session_factory_builds_a_pooled_pre_pinged_engine(monkeypatch):
    seen: dict = {}

    def fake_create_engine(url, **kwargs):
        seen.update(url=url, **kwargs)
        return object()

    monkeypatch.setattr(
        session_mod,
        "get_settings",
        lambda: types.SimpleNamespace(
            ai_database_url=SecretStr(DATABASE_URL),
            ai_db_pool_size=3,
            ai_db_max_overflow=2,
        ),
    )
    monkeypatch.setattr(session_mod, "create_async_engine", fake_create_engine)

    factory = session_mod._sessionmaker()

    assert isinstance(factory, async_sessionmaker)
    assert seen == {
        "url": DATABASE_URL,
        "pool_pre_ping": True,
        "pool_size": 3,
        "max_overflow": 2,
    }


class _FakeSessionContext:
    def __init__(self, events: list[str], session: object) -> None:
        self._events = events
        self._session = session

    async def __aenter__(self):
        self._events.append("opened")
        return self._session

    async def __aexit__(self, *exc):
        self._events.append("closed")
        return False


@pytest.mark.unit
async def test_get_session_yields_one_session_and_closes_it(monkeypatch):
    events: list[str] = []
    session = object()
    monkeypatch.setattr(
        session_mod,
        "_sessionmaker",
        lambda: lambda: _FakeSessionContext(events, session),
    )

    generator = session_mod.get_session()
    assert await generator.__anext__() is session
    assert events == ["opened"]

    await generator.aclose()
    assert events == ["opened", "closed"]
