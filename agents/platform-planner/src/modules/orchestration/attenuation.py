"""Capability attenuation: a delegated agent never receives more than it declares."""

from __future__ import annotations

from src.modules.agent_registry.registry import AgentEntry


def attenuate_capabilities(
    requested: list[str],
    entry: AgentEntry,
    *,
    effective: frozenset[str] | None = None,
) -> list[str]:
    """Exact-match intersection of the granted and the agent's capabilities.

    ``effective`` is the declared set as narrowed by the last probe; it is itself
    intersected with the declared set, so it can never widen what is granted.
    Returns a new sorted, de-duplicated list. It can only remove, never add.
    """
    allowed = entry.declared_capabilities
    if effective is not None:
        allowed = allowed & effective
    return sorted(set(requested) & allowed)
