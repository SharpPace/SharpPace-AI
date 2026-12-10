"""Amazon Bedrock implementation of the LLM provider (Task 6.04)."""

from __future__ import annotations

from typing import Any

from src.modules.llm.exceptions import (
    ProviderAuthError,
    ProviderError,
    ProviderInvalidRequest,
    ProviderThrottled,
    ProviderTimeout,
    ProviderUnavailable,
)
from src.modules.llm.provider import LLMConfig, LLMMessage, LLMResult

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
        self, *, system: str, messages: list[LLMMessage], config: LLMConfig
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
        converse_messages = [
            {"role": m.role, "content": [{"text": m.content}]} for m in messages
        ]
        try:
            response = client.converse(
                modelId=config.model_id,
                system=[{"text": system}],
                messages=converse_messages,
                inferenceConfig={
                    "maxTokens": config.max_output_tokens,
                    "temperature": config.temperature,
                    "topP": config.top_p,
                },
            )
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

        return self._parse(response, config.model_id)

    @staticmethod
    def _parse(response: dict, model_id: str) -> LLMResult:
        try:
            blocks = response["output"]["message"]["content"]
            text_parts = [
                b["text"] for b in blocks if isinstance(b, dict) and "text" in b
            ]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("unexpected Bedrock response shape") from exc
        if not text_parts:
            raise ProviderError("Bedrock response contained no text blocks")
        usage = response.get("usage", {}) or {}
        return LLMResult(
            text="\n".join(text_parts),
            input_tokens=int(usage.get("inputTokens", 0)),
            output_tokens=int(usage.get("outputTokens", 0)),
            model_id=model_id,
            stop_reason=str(response.get("stopReason", "")),
        )
