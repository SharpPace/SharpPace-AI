"""Tasks 7.06/7.08 — execution lifecycle with retrieval (Appendix J).

Retrieval runs only when a retriever is supplied, the agent has at least one
knowledge base, and the context carries the `knowledge.view` capability. When
any of those is missing the Phase 6 path runs unchanged. The history record
carries retrieval counts and the grounding status, never customer text.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.modules.agent.service import execute_agent
from src.modules.execution_context.schemas import AgentConfig, ExecutionContext
from src.modules.knowledge.retrieval import Evidence
from tests.conftest import FakeProvider


def _context(*, capabilities, kb_ids, escalation=True) -> ExecutionContext:
    return ExecutionContext(
        organisation_id=uuid4(),
        agent_id=uuid4(),
        agent_version=1,
        correlation_id="corr-test-1",
        allowed_capabilities=list(capabilities),
        agent_config=AgentConfig(
            instructions="You are an e-commerce support agent.",
            escalation_enabled=escalation,
            knowledge_base_ids=list(kb_ids),
            embedding_model_key="m@1024",
        ),
    )


class _RecordingRetriever:
    def __init__(self, *, evidence: list[Evidence] | None = None):
        self._evidence = evidence or []
        self.calls: list[dict] = []

    async def retrieve(self, *, organisation_id, knowledge_base_ids, model_key, query):
        self.calls.append({"organisation_id": organisation_id, "query": query})
        return list(self._evidence)


@pytest.mark.unit
@pytest.mark.security
async def test_retrieval_skipped_without_capability(settings):
    retriever = _RecordingRetriever()
    context = _context(
        capabilities=[], kb_ids=[uuid4()]
    )  # kb present, capability absent
    response = await execute_agent(
        context=context,
        input_message="Where is my order?",
        provider=FakeProvider(reply="Hello."),
        settings=settings,
        retriever=retriever,
    )
    assert retriever.calls == []
    assert response.status == "succeeded"
    assert response.history.retrieval_hit_count == 0


@pytest.mark.unit
async def test_retrieval_skipped_without_knowledge_base(settings):
    retriever = _RecordingRetriever()
    context = _context(capabilities=["knowledge.view"], kb_ids=[])
    await execute_agent(
        context=context,
        input_message="Where is my order?",
        provider=FakeProvider(reply="Hello."),
        settings=settings,
        retriever=retriever,
    )
    assert retriever.calls == []


@pytest.mark.unit
async def test_phase6_path_unchanged(settings):
    """With no retriever the result matches the Phase 6 behaviour exactly."""
    context = _context(capabilities=["knowledge.view"], kb_ids=[])
    response = await execute_agent(
        context=context,
        input_message="Where is my order?",
        provider=FakeProvider(reply="Your order ships tomorrow."),
        settings=settings,
        retriever=None,
    )
    assert response.status == "succeeded"
    assert response.output.message == "Your order ships tomorrow."
    assert response.output.answer_status == "no_source"
    assert response.history.retrieval_hit_count == 0
    assert response.history.citation_count == 0


@pytest.mark.unit
async def test_retrieval_runs_and_records_counts_when_enabled(settings):
    evidence = [
        Evidence(
            label="S1",
            chunk_id=1,
            source_id="src-1",
            content="Orders ship within two days.",
            distance=0.1,
            location="policy.pdf",
            title="Shipping",
        )
    ]
    retriever = _RecordingRetriever(evidence=evidence)
    context = _context(capabilities=["knowledge.view"], kb_ids=[uuid4()])
    response = await execute_agent(
        context=context,
        input_message="How fast is shipping?",
        provider=FakeProvider(reply="Orders ship within two days [S1]."),
        settings=settings,
        retriever=retriever,
    )
    assert len(retriever.calls) == 1
    assert retriever.calls[0]["organisation_id"] == context.organisation_id
    assert response.status == "succeeded"
    assert response.output.answer_status == "cited"
    assert response.output.citations == ["S1"]
    assert response.history.retrieval_hit_count == 1
    assert response.history.citation_count == 1
