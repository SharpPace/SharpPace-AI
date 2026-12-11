"""Task 8.03 - contract v1 is frozen: its JSON Schemas are committed snapshots.

A change to any v1 model changes its schema and fails this test. The fix is a new
contract version (``v2``), not editing the snapshot; ``UPDATE_CONTRACT_SNAPSHOTS=1``
exists only to create the first snapshot of a model that has none.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agent_contracts.v1 import (
    AgentDescriptor,
    AgentRequest,
    AgentResponse,
    CatalogueResponse,
    ErrorEnvelope,
    OrchestrateRequest,
    OrchestrateResponse,
)

SNAPSHOT_DIR = Path(__file__).parent / "schemas" / "v1"
MODELS = {
    "agent_descriptor": AgentDescriptor,
    "agent_request": AgentRequest,
    "agent_response": AgentResponse,
    "catalogue_response": CatalogueResponse,
    "error_envelope": ErrorEnvelope,
    "orchestrate_request": OrchestrateRequest,
    "orchestrate_response": OrchestrateResponse,
}


def render(model) -> str:
    return json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"


@pytest.mark.unit
@pytest.mark.parametrize("name", sorted(MODELS))
def test_v1_schema_matches_the_committed_snapshot(name):
    path = SNAPSHOT_DIR / f"{name}.json"
    current = render(MODELS[name])
    if not path.exists() and os.environ.get("UPDATE_CONTRACT_SNAPSHOTS") == "1":
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(current, encoding="utf-8", newline="\n")
    assert path.exists(), f"missing snapshot for {name}"
    assert path.read_text(encoding="utf-8") == current, (
        f"contract v1 schema for {name} changed; add a new contract version instead"
    )


@pytest.mark.unit
def test_every_snapshot_belongs_to_a_known_model():
    on_disk = {p.stem for p in SNAPSHOT_DIR.glob("*.json")}
    assert on_disk == set(MODELS)
