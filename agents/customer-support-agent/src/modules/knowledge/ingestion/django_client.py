"""Signed client for the Django internal job endpoints (Option A, owner-confirmed).

Signing matches the Phase 6 verifier:
    canonical = f"{METHOD}.{path}.{timestamp}.{nonce}.{sha256(body)}"
    signature = HMAC-SHA256(AI_INTERNAL_TOKEN, canonical), lowercase hex
Sent as X-SharpPace-Timestamp, X-SharpPace-Nonce, X-SharpPace-Signature.
The query string is not signed, so these routes take no query parameters.

Retry policy: transport errors, timeouts, 429 and 5xx are transient and retried
with a short linear delay. Other 4xx responses are terminal and are not retried.
A retried page POST is safe: Django answers an identical (job, URL, hash) with 200.

JSON bodies are encoded with ensure_ascii=False so that page text fits within
Django's request size limit. The signature covers the exact bytes sent.

Task 7.09 adds `get_active_source_ids`, the signed read the nightly reconciler uses.
Task 7.02 adds `post_page` and `get_page_content` for website ingestion.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from src.infrastructure.config import get_settings
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)

# Must equal the constants in ai/src/modules/execution_context/dependencies.py
# (TIMESTAMP_HEADER, NONCE_HEADER, SIGNATURE_HEADER). Defined here rather than
# imported, so this client does not depend on the FastAPI dependency module.
TIMESTAMP_HEADER = "X-SharpPace-Timestamp"
NONCE_HEADER = "X-SharpPace-Nonce"
SIGNATURE_HEADER = "X-SharpPace-Signature"

_API_PREFIX = "/api/v1/knowledge/internal/jobs"
_ORG_API_PREFIX = "/api/v1/knowledge/internal/organisations"
_INTEGRATION_API_PREFIX = "/api/v1/integrations/internal/organisations"
_MAX_BINDING_BYTES = 16 * 1024
_MAX_ATTEMPTS = 3
_RETRY_DELAY_SECONDS = 0.5


class ContentTooLargeError(TerminalIngestionError):
    error_code = "too_large"


class StatusUpdate(BaseModel):
    """Body of the signed status callback. Stages send running and succeeded only;
    the worker sends mark_failed. Codes and counts only, never content."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    extraction_status: Literal["running", "succeeded"] | None = None
    chunking_status: Literal["running", "succeeded"] | None = None
    embedding_status: Literal["running", "succeeded"] | None = None
    document_processing_state: (
        Literal["extracting", "chunking", "embedding", "available"] | None
    ) = None
    chunk_count: int | None = Field(default=None, ge=0)
    pages_processed: int | None = Field(default=None, ge=0)
    pages_failed: int | None = Field(default=None, ge=0)
    failure_reason: str | None = Field(default=None, max_length=64)
    mark_failed: bool = False


def sign_request(
    *, token: str, method: str, path: str, timestamp: int, nonce: str, body: bytes
) -> str:
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}.{path}.{timestamp}.{nonce}.{digest}".encode()
    return hmac.new(token.encode(), canonical, hashlib.sha256).hexdigest()


def _raise_for_status(response: httpx.Response) -> None:
    if response.status_code == 429 or response.status_code >= 500:
        raise TransientIngestionError("django returned a retryable status")
    if response.status_code >= 400:
        raise TerminalIngestionError("django rejected the internal request")


def _json_object(response: httpx.Response, what: str) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise TerminalIngestionError(f"{what} is not valid JSON") from exc
    if not isinstance(data, dict):
        raise TerminalIngestionError(f"{what} is not an object")
    return data


class DjangoInternalClient:
    def __init__(self, *, base_url: str, token: str, http: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._http = http

    @classmethod
    def from_settings(cls) -> DjangoInternalClient:
        settings = get_settings()
        http = httpx.AsyncClient(
            timeout=settings.ingest_per_request_timeout_s,
            follow_redirects=False,
        )
        return cls(
            base_url=settings.core_api_base_url,
            token=settings.internal_token.get_secret_value(),
            http=http,
        )

    async def __aenter__(self) -> DjangoInternalClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self._http.aclose()

    def _signed_headers(self, method: str, path: str, body: bytes) -> dict[str, str]:
        # A fresh timestamp and nonce for every attempt: a retry is a new request.
        timestamp = int(time.time())
        nonce = secrets.token_hex(16)
        headers = {
            TIMESTAMP_HEADER: str(timestamp),
            NONCE_HEADER: nonce,
            SIGNATURE_HEADER: sign_request(
                token=self._token,
                method=method,
                path=path,
                timestamp=timestamp,
                nonce=nonce,
                body=body,
            ),
        }
        if body:
            headers["Content-Type"] = "application/json"
        return headers

    async def _with_retries(self, operation, attempts: int = _MAX_ATTEMPTS):
        last_error: TransientIngestionError | None = None
        for attempt in range(attempts):
            try:
                return await operation()
            except TransientIngestionError as exc:
                last_error = exc
                if attempt + 1 < attempts:
                    await asyncio.sleep(_RETRY_DELAY_SECONDS * (attempt + 1))
        raise TransientIngestionError(
            "django internal endpoint unavailable"
        ) from last_error

    async def _request(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None
    ) -> httpx.Response:
        body = (
            b""
            if json_body is None
            else json.dumps(
                json_body, ensure_ascii=False, separators=(",", ":"), sort_keys=True
            ).encode("utf-8")
        )

        async def attempt() -> httpx.Response:
            try:
                response = await self._http.request(
                    method,
                    self._base_url + path,
                    content=body,
                    headers=self._signed_headers(method, path, body),
                )
            except httpx.TransportError as exc:
                raise TransientIngestionError("django unreachable") from exc
            _raise_for_status(response)
            return response

        return await self._with_retries(attempt)

    async def _stream_bytes(
        self, path: str, *, max_bytes: int, attempts: int = _MAX_ATTEMPTS
    ) -> bytes:
        """Stream a signed GET body, failing closed once it exceeds max_bytes."""

        async def attempt() -> bytes:
            try:
                async with self._http.stream(
                    "GET",
                    self._base_url + path,
                    headers=self._signed_headers("GET", path, b""),
                ) as response:
                    _raise_for_status(response)
                    buffer = bytearray()
                    async for part in response.aiter_bytes():
                        buffer.extend(part)
                        if len(buffer) > max_bytes:
                            raise ContentTooLargeError("content exceeds the size limit")
                    return bytes(buffer)
            except httpx.TransportError as exc:
                raise TransientIngestionError(
                    "django content stream interrupted"
                ) from exc

        return await self._with_retries(attempt, attempts)

    async def get_integration_binding(
        self, organisation_id: str, integration_type: str
    ) -> dict[str, Any]:
        """Signed per-call lookup of an organisation's integration (Task 8.09).

        One attempt, small body cap, no redirects: the caller fails closed on any error.
        """
        raw = await self._stream_bytes(
            f"{_INTEGRATION_API_PREFIX}/{organisation_id}/resolve/{integration_type}/",
            max_bytes=_MAX_BINDING_BYTES,
            attempts=1,
        )
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise TerminalIngestionError(
                "integration lookup is not valid JSON"
            ) from exc
        if not isinstance(data, dict):
            raise TerminalIngestionError("integration lookup is not an object")
        return data

    async def get_payload(self, job_id: str) -> dict[str, Any]:
        response = await self._request("GET", f"{_API_PREFIX}/{job_id}/payload/")
        return _json_object(response, "payload")

    async def get_content(self, job_id: str, *, max_bytes: int) -> bytes:
        return await self._stream_bytes(
            f"{_API_PREFIX}/{job_id}/content/", max_bytes=max_bytes
        )

    async def get_page_content(
        self, job_id: str, document_id: str, *, max_bytes: int
    ) -> bytes:
        """Stored text of one page of this website job (Option A)."""
        return await self._stream_bytes(
            f"{_API_PREFIX}/{job_id}/pages/{document_id}/content/", max_bytes=max_bytes
        )

    async def post_page(
        self,
        job_id: str,
        *,
        source_url: str,
        content_sha256: str,
        text: str,
        fetched_at: str,
    ) -> dict[str, Any]:
        """Store one crawled page under this website job. A retry is idempotent on the
        server. A refusal (409, 400) is terminal for this page only."""
        response = await self._request(
            "POST",
            f"{_API_PREFIX}/{job_id}/pages/",
            json_body={
                "source_url": source_url,
                "content_sha256": content_sha256,
                "text": text,
                "fetched_at": fetched_at,
            },
        )
        return _json_object(response, "page response")

    async def report_status(self, job_id: str, update: StatusUpdate) -> None:
        await self._request(
            "PATCH",
            f"{_API_PREFIX}/{job_id}/status/",
            json_body=update.model_dump(exclude_none=True),
        )

    async def get_active_source_ids(self, organisation_id: str) -> list[str]:
        """Source ids that the vector store should still hold (reconciler, §6.5)."""
        response = await self._request(
            "GET", f"{_ORG_API_PREFIX}/{organisation_id}/active-sources/"
        )
        data = _json_object(response, "active-sources")
        sources = data.get("sources")
        if not isinstance(sources, list):
            raise TerminalIngestionError("active-sources has no sources list")
        source_ids: list[str] = []
        for entry in sources:
            if not isinstance(entry, dict) or not isinstance(
                entry.get("source_id"), str
            ):
                raise TerminalIngestionError("active-sources entry is malformed")
            source_ids.append(entry["source_id"])
        return source_ids
