"""Task 8.06 - Bedrock Converse tool use: toolConfig out, toolUse in, toolResult back.

The Bedrock client is mocked at the boundary (no network, no AWS account).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.modules.llm.bedrock import BedrockProvider
from src.modules.llm.exceptions import ProviderError, ProviderInvalidRequest
from src.modules.llm.provider import (
    LLMConfig,
    LLMMessage,
    LLMResult,
    ToolResultBlock,
    ToolUse,
)

TOOLS = [
    {
        "name": "get_product_information",
        "description": "Look up a product.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    }
]


def _config() -> LLMConfig:
    return LLMConfig(
        model_id="us.anthropic.claude-sonnet-test-v1:0",
        region="us-east-1",
        max_output_tokens=256,
        temperature=0.2,
        top_p=0.9,
        timeout_seconds=10,
        max_retries=2,
    )


def _text_response(text="Done.") -> dict:
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
        "usage": {"inputTokens": 5, "outputTokens": 3},
    }


def _tool_response(*blocks, text=None) -> dict:
    content = ([{"text": text}] if text else []) + list(blocks)
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": "tool_use",
        "usage": {"inputTokens": 9, "outputTokens": 4},
    }


def _tool_use_block(call_id="tu-1", name="get_product_information", **inp):
    return {
        "toolUse": {
            "toolUseId": call_id,
            "name": name,
            "input": inp or {"query": "mug"},
        }
    }


def _provider(response):
    client = MagicMock()
    client.converse.return_value = response
    return BedrockProvider(client=client), client


def _generate(provider, messages=None, tools=TOOLS):
    return provider.generate(
        system="sys",
        messages=messages or [LLMMessage(role="user", content="hi")],
        config=_config(),
        tools=tools,
    )


@pytest.mark.unit
def test_tools_are_sent_as_a_converse_tool_config():
    provider, client = _provider(_text_response())
    _generate(provider)
    sent = client.converse.call_args.kwargs["toolConfig"]
    spec = sent["tools"][0]["toolSpec"]
    assert spec["name"] == "get_product_information"
    assert spec["description"] == "Look up a product."
    assert spec["inputSchema"] == {"json": TOOLS[0]["input_schema"]}


@pytest.mark.unit
@pytest.mark.parametrize("tools", [None, []])
def test_no_tools_means_no_tool_config(tools):
    provider, client = _provider(_text_response())
    _generate(provider, tools=tools)
    assert "toolConfig" not in client.converse.call_args.kwargs


@pytest.mark.unit
def test_a_tool_use_response_is_parsed_into_proposed_calls():
    provider, _ = _provider(_tool_response(_tool_use_block(query="red mug")))
    result = _generate(provider)
    assert isinstance(result, LLMResult)
    assert result.stop_reason == "tool_use"
    assert result.text == ""
    assert result.tool_uses == (
        ToolUse(
            call_id="tu-1",
            name="get_product_information",
            arguments={"query": "red mug"},
        ),
    )
    assert (result.input_tokens, result.output_tokens) == (9, 4)


@pytest.mark.unit
def test_text_alongside_a_tool_use_is_kept_and_several_calls_are_ordered():
    provider, _ = _provider(
        _tool_response(
            _tool_use_block("a", query="x"),
            _tool_use_block("b", query="y"),
            text="Let me check.",
        )
    )
    result = _generate(provider)
    assert result.text == "Let me check."
    assert [t.call_id for t in result.tool_uses] == ["a", "b"]


@pytest.mark.unit
def test_a_plain_answer_has_no_tool_uses():
    provider, _ = _provider(_text_response("Hello."))
    result = _generate(provider)
    assert result.tool_uses == ()
    assert result.text == "Hello."


@pytest.mark.unit
def test_tool_exchange_messages_are_converted_to_converse_blocks():
    provider, client = _provider(_text_response())
    messages = [
        LLMMessage(role="user", content="Do you have mugs?"),
        LLMMessage(
            role="assistant",
            content="Checking.",
            tool_uses=(ToolUse("tu-1", "get_product_information", {"query": "mug"}),),
        ),
        LLMMessage(
            role="user",
            content="",
            tool_results=(
                ToolResultBlock("tu-1", "<tool_result>x</tool_result>", True),
            ),
        ),
    ]
    _generate(provider, messages=messages)
    sent = client.converse.call_args.kwargs["messages"]
    assert sent[0] == {"role": "user", "content": [{"text": "Do you have mugs?"}]}
    assert sent[1]["role"] == "assistant"
    assert {"text": "Checking."} in sent[1]["content"]
    assert {
        "toolUse": {
            "toolUseId": "tu-1",
            "name": "get_product_information",
            "input": {"query": "mug"},
        }
    } in sent[1]["content"]
    assert sent[2]["role"] == "user"
    block = sent[2]["content"][0]["toolResult"]
    assert block["toolUseId"] == "tu-1"
    assert block["status"] == "success"
    assert block["content"] == [{"text": "<tool_result>x</tool_result>"}]


@pytest.mark.unit
def test_a_failed_tool_result_is_sent_with_error_status():
    provider, client = _provider(_text_response())
    messages = [
        LLMMessage(role="user", content="hi"),
        LLMMessage(
            role="assistant",
            content="",
            tool_uses=(ToolUse("tu-1", "get_product_information", {"query": "m"}),),
        ),
        LLMMessage(
            role="user", content="", tool_results=(ToolResultBlock("tu-1", "e", False),)
        ),
    ]
    _generate(provider, messages=messages)
    block = client.converse.call_args.kwargs["messages"][2]["content"][0]["toolResult"]
    assert block["status"] == "error"


@pytest.mark.unit
def test_tool_blocks_without_tools_are_refused_before_any_call():
    provider, client = _provider(_text_response())
    messages = [
        LLMMessage(role="user", content="hi"),
        LLMMessage(
            role="user", content="", tool_results=(ToolResultBlock("tu-1", "x", True),)
        ),
    ]
    with pytest.raises(ProviderInvalidRequest):
        _generate(provider, messages=messages, tools=None)
    client.converse.assert_not_called()


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "block",
    [
        {"toolUse": {"name": "x", "input": {}}},  # no id
        {"toolUse": {"toolUseId": "a", "input": {}}},  # no name
        {"toolUse": {"toolUseId": "a", "name": "x", "input": "rm -rf"}},  # not a dict
        {"toolUse": {"toolUseId": "a", "name": "x", "input": ["q"]}},
        {"toolUse": "garbage"},
    ],
)
def test_a_malformed_tool_use_block_is_a_provider_error(block):
    provider, _ = _provider(_tool_response(block))
    with pytest.raises(ProviderError):
        _generate(provider)


@pytest.mark.unit
def test_a_tool_use_stop_reason_without_any_tool_use_block_is_a_provider_error():
    provider, _ = _provider(_tool_response(text=None))
    with pytest.raises(ProviderError):
        _generate(provider)


@pytest.mark.unit
@pytest.mark.security
def test_the_provider_never_adds_tool_choice_that_forces_a_tool():
    provider, client = _provider(_text_response())
    _generate(provider)
    assert "toolChoice" not in client.converse.call_args.kwargs["toolConfig"]
