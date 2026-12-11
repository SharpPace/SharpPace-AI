# agent-contracts

Versioned Pydantic schemas (`agent_contracts.v1`) and the shared HMAC signing and replay
helpers (`agent_contracts.signing`, `agent_contracts.replay`) used by Django, the
platform planner and every specialist agent.

Contains **only** schemas and signing helpers. Never planners, graphs, tools, ORM models or
business logic (Phase 8 plan, section 1.4).

Signing is byte-compatible with the existing Phase 6/7 scheme
(`METHOD.path.timestamp.nonce.sha256(body)`, `X-SharpPace-*` headers). `X-Key-Id` selects
one of at most two active keys (zero-downtime rotation) and is not part of the signed string.

Tests: `python -m pytest` from this folder. Vectors: `tests/vectors/hmac_v1.json`.
