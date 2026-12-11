"""Amazon Bedrock implementation of the LLM provider (Task 6.04)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from src.modules.llm.exceptions import (
    ProviderAuthError,
    ProviderError,
    ProviderInvalidRequest,
    ProviderThrottled,
    ProviderTimeout,
    ProviderUnavailable,
)
from src.modules.llm.provider import LLMConfig, LLMMessage, LLMResult, ToolUse

# Converse error codes from the Bedrock Runtime API reference.
_ERROR_CODE_MAP = {
    "ValidationException": ProviderInvalidRequest,
    "ModelErrorException": ProviderInvalidRequest,
    "ResourceNotFoundException": ProviderInvalidRequest,
    "AccessDeniedException": ProviderAuthError,
    "UnauthorizedException": ProviderAuthError,
    "ThrottlingException": ProviderThrottled,
    "ServiceQuotaExceededException": ProviderThrottled,
    "ModelTimeoutException": ProviderTimeout,
    "ServiceUnavailableException": ProviderUnavailable,
    "InternalServerException": ProviderUnavailable,
    "ModelNotReadyException": ProviderUnavailable,
}


class BedrockProvider:
    """Calls Bedrock Converse. ``client`` may be injected for testing."""

    def __init__(self, *, client: Any | None = None) -> None:
        self._client = client

    def _get_client(self, config: LLMConfig) -> Any:
        if self._client is not None:
            return self._client
        import boto3
        from botocore.config import Config as BotoConfig

        boto_config = BotoConfig(
            connect_timeout=config.timeout_seconds,
            read_timeout=config.timeout_seconds,
            # total_max_attempts counts the first request as well as retries, so
            # max_retries=2 gives at most 3 attempts in total.
            retries={
                "total_max_attempts": config.max_retries + 1,
                "mode": "adaptive",
            },
        )
        self._client = boto3.client(
            "bedrock-runtime", region_name=config.region, config=boto_config
        )
        return self._client

    def generate(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        config: LLMConfig,
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResult:
        from botocore.exceptions import (
            BotoCoreError,
            ClientError,
            ConnectTimeoutError,
            CredentialRetrievalError,
            EndpointConnectionError,
            NoCredentialsError,
            ReadTimeoutError,
        )

        client = self._get_client(config)
        converse_messages = [_to_converse_message(m) for m in messages]
        request: dict[str, Any] = {
            "modelId": config.model_id,
            "system": [{"text": system}],
            "messages": converse_messages,
            "inferenceConfig": {
                "maxTokens": config.max_output_tokens,
                "temperature": config.temperature,
                "topP": config.top_p,
            },
        }
        if tools:
            # No toolChoice: the model may never be forced to call a tool.
            request["toolConfig"] = {"tools": [_to_tool_spec(t) for t in tools]}
        elif any(m.tool_uses or m.tool_results for m in messages):
            # Converse rejects tool blocks without a toolConfig; refuse locally.
            raise ProviderInvalidRequest("tool blocks require tool definitions")
        try:
            response = client.converse(**request)
        except (ReadTimeoutError, ConnectTimeoutError, EndpointConnectionError) as exc:
            raise ProviderTimeout(str(exc)) from exc
        except (NoCredentialsError, CredentialRetrievalError) as exc:
            raise ProviderAuthError("missing or invalid AWS credentials") from exc
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            raise _ERROR_CODE_MAP.get(code, ProviderError)(
                code or "provider_error"
            ) from exc
        except BotoCoreError as exc:
            raise ProviderError("bedrock client error") from exc

        return self._parse(response, config.model_id, tools_offered=bool(tools))

    @staticmethod
    def _parse(
        response: dict, model_id: str, *, tools_offered: bool = False
    ) -> LLMResult:
        try:
            blocks = response["output"]["message"]["content"]
            text_parts = [
                b["text"] for b in blocks if isinstance(b, dict) and "text" in b
            ]
            tool_uses = tuple(
                _parse_tool_use(b["toolUse"])
                for b in blocks
                if tools_offered and isinstance(b, dict) and "toolUse" in b
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("unexpected Bedrock response shape") from exc
        stop_reason = str(response.get("stopReason", ""))
        if tools_offered and stop_reason == "tool_use" and not tool_uses:
            raise ProviderError("Bedrock stopped for tool use without a tool call")
        if not text_parts and not tool_uses:
            raise ProviderError("Bedrock response contained no text blocks")
        usage = response.get("usage", {}) or {}
        return LLMResult(
            text="\n".join(text_parts),
            input_tokens=int(usage.get("inputTokens", 0)),
            output_tokens=int(usage.get("outputTokens", 0)),
            model_id=model_id,
            stop_reason=stop_reason,
            tool_uses=tool_uses,
        )


def _to_tool_spec(tool: dict[str, Any]) -> dict[str, Any]:
    return {
        "toolSpec": {
            "name": tool["name"],
            "description": tool["description"],
            "inputSchema": {"json": tool["input_schema"]},
        }
    }


def _to_converse_message(message: LLMMessage) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    if message.content:
        content.append({"text": message.content})
    content.extend(
        {
            "toolUse": {
                "toolUseId": use.call_id,
                "name": use.name,
                "input": use.arguments,
            }
        }
        for use in message.tool_uses
    )
    content.extend(
        {
            "toolResult": {
                "toolUseId": result.call_id,
                "content": [{"text": result.text}],
                "status": "success" if result.ok else "error",
            }
        }
        for result in message.tool_results
    )
    return {"role": message.role, "content": content}


def _parse_tool_use(block: Any) -> ToolUse:
    if not isinstance(block, dict):
        raise ProviderError("malformed toolUse block")
    call_id, name, arguments = (
        block.get("toolUseId"),
        block.get("name"),
        block.get("input"),
    )
    if not (isinstance(call_id, str) and call_id and isinstance(name, str) and name):
        raise ProviderError("malformed toolUse block")
    if not isinstance(arguments, dict):
        raise ProviderError("toolUse input was not an object")
    return ToolUse(call_id=call_id, name=name, arguments=arguments)
