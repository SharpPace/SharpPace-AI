"""Fetch one domain's token file and compare it (Task 7.02b).

Uses the crawl's PinnedFetcher, so the allowlist, the private-address block and
redirect re-validation apply. The domain is the only allowed host: a redirect
off it is refused. The response body is never returned; only a reason code is.
"""

from __future__ import annotations

import hmac

from src.modules.knowledge.ingestion.crawl import PageSkipped, PinnedFetcher
from src.modules.knowledge.ingestion.errors import (
    TerminalIngestionError,
    TransientIngestionError,
)
from src.modules.knowledge.ingestion.url_guard import (
    DnsResolutionError,
    UnsafeUrlError,
    validate_allowlist,
)
from src.modules.knowledge.verification.schemas import DomainCheckResponse

VERIFY_PATH = "/.well-known/sharppace-verify.txt"
MAX_TOKEN_FILE_BYTES = 1024


def _any_content_type(_content_type: str) -> bool:
    # The token is the proof, not the content type: a server may label a text file as
    # anything.
    return True


async def check_domain_token(
    *, domain: str, token: str, fetcher: PinnedFetcher
) -> DomainCheckResponse:
    try:
        allowed = validate_allowlist([domain])
        outcome = await fetcher.get(
            f"https://{domain}{VERIFY_PATH}",
            allowed_domains=allowed,
            accept=_any_content_type,
            max_bytes=MAX_TOKEN_FILE_BYTES,
        )
    except UnsafeUrlError:
        return DomainCheckResponse(verified=False, reason="unsafe")
    except DnsResolutionError:
        return DomainCheckResponse(verified=False, reason="not_resolvable")
    except PageSkipped:
        return DomainCheckResponse(verified=False, reason="too_large")
    except (TransientIngestionError, TerminalIngestionError):
        return DomainCheckResponse(verified=False, reason="unreachable")

    if outcome.status_code != 200:
        return DomainCheckResponse(verified=False, reason="not_found")
    try:
        presented = outcome.body.decode("utf-8").strip()
    except UnicodeDecodeError:
        return DomainCheckResponse(verified=False, reason="mismatch")
    if hmac.compare_digest(presented.encode("utf-8"), token.encode("utf-8")):
        return DomainCheckResponse(verified=True, reason="ok")
    return DomainCheckResponse(verified=False, reason="mismatch")
