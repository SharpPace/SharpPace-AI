"""Shared token estimate for knowledge ingestion and embedding (Tasks 7.04, 7.05).

Tokens are estimated as characters divided by TOKEN_CHARS (P7-OD6). The estimate
is a heuristic for sizing and limits, not for billing: exact billing uses the
provider's returned token count. Shared so the chunker and the embedding adapter
cannot drift apart.
"""

TOKEN_CHARS = 4  # rough chars-per-token heuristic
