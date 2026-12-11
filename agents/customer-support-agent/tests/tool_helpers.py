"""Shared fakes for the Task 8.05 tool registry and gateway tests."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field

from src.modules.execution_context.schemas import AgentConfig, ExecutionContext
from src.modules.tools.gateway import ToolGateway
from src.modules.tools.registry import ToolRegistry
from src.modules.tools.schemas import ToolCall, ToolSpec

CAPABILITY = "tools.echo_text"


class EchoInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=50)


class EchoOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str


class FakeTool:
    """Configurable fake. ``behaviour`` is awaited with the validated arguments."""

    def __init__(self, behaviour=None, **spec_over) -> None:
        values = dict(
            name="echo",
            description="Echo text back.",
            input_model=EchoInput,
            output_model=EchoOutput,
            required_capability=CAPABILITY,
            timeout_seconds=1,
        )
        values.update(spec_over)
        self.spec = ToolSpec(**values)
        self.calls = 0
        self.seen_contexts: list[ExecutionContext] = []
        self._behaviour = behaviour

    async def run(self, context, arguments):
        self.calls += 1
        self.seen_contexts.append(context)
        if self._behaviour is not None:
            return await self._behaviour(arguments)
        return EchoOutput(text=arguments.text)


def make_context(
    capabilities=(CAPABILITY,),
    *,
    organisation_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
) -> ExecutionContext:
    return ExecutionContext(
        organisation_id=organisation_id or uuid.uuid4(),
        agent_id=uuid.uuid4(),
        conversation_id=conversation_id,
        allowed_capabilities=list(capabilities),
        correlation_id="corr-1",
        agent_config=AgentConfig(instructions="Help customers."),
    )


def make_gateway(*tools, **gateway_kwargs) -> ToolGateway:
    registry = ToolRegistry()
    for tool in tools:
        registry.register(tool)
    return ToolGateway(registry, retry_backoff_seconds=0.0, **gateway_kwargs)


def make_call(arguments=None, name="echo", call_id="call-1") -> ToolCall:
    return ToolCall(
        name=name,
        call_id=call_id,
        arguments={"text": "hi"} if arguments is None else arguments,
    )


# --- Task 8.09: integration binding fakes ---------------------------------------------

INTEGRATION_TYPE = "fake_store"


class FakeResolver:
    """Stands in for the signed Django lookup. ``binding`` may be a callable."""

    def __init__(self, binding=None, error=None, delay=0.0) -> None:
        self.binding = binding
        self.error = error
        self.delay = delay
        self.calls: list[tuple[uuid.UUID, str]] = []

    async def resolve(self, organisation_id, integration_type):
        import asyncio

        self.calls.append((organisation_id, integration_type))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.binding(organisation_id) if callable(self.binding) else self.binding


def make_binding(organisation_id, **over):
    from src.modules.tools.integrations import IntegrationBinding

    values = dict(
        organisation_id=organisation_id,
        integration_type=INTEGRATION_TYPE,
        available=True,
        status="connected",
        connection_id=uuid.uuid4(),
        config={"store_url": "https://shop.example.com"},
        credential_version=1,
    )
    values.update(over)
    return IntegrationBinding(**values)
