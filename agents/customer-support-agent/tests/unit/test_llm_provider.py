"""Task 6.04 — LLM provider abstraction and the Bedrock implementation.

The provider interface is provider-agnostic. The Bedrock implementation is
tested with a mocked boto3 bedrock-runtime client (no network, no AWS account):
it must send the system prompt via `system=`, parse text and token usage from
the Converse response, and map botocore error codes to domain exceptions.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.modules.llm.bedrock import BedrockProvider
from src.modules.llm.exceptions import (
    ProviderAuthError,
    ProviderError,
    ProviderInvalidRequest,
    ProviderThrottled,
    ProviderTimeout,
)
from src.modules.llm.provider import LLMConfig, LLMMessage, LLMResult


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


def _converse_ok() -> dict:
    return {
        "output": {
            "message": {"role": "assistant", "content": [{"text": "Hello there."}]}
        },
        "stopReason": "end_turn",
        "usage": {"inputTokens": 12, "outputTokens": 7, "totalTokens": 19},
    }


def _client_error(code: str):
    from botocore.exceptions import ClientError

    return ClientError({"Error": {"Code": code, "Message": code}}, "Converse")


@pytest.mark.unit
def test_bedrock_sends_system_and_parses_result():
    """converse() is called with system=[{text}] and the result is parsed."""
    client = MagicMock()
    client.converse.return_value = _converse_ok()
    provider = BedrockProvider(client=client)

    result = provider.generate(
        system="You are a support agent.",
        messages=[LLMMessage(role="user", content="Hi")],
        config=_config(),
    )

    assert isinstance(result, LLMResult)
    assert result.text == "Hello there."
    assert result.input_tokens == 12
    assert result.output_tokens == 7
    assert result.model_id == "us.anthropic.claude-sonnet-test-v1:0"

    kwargs = client.converse.call_args.kwargs
    assert kwargs["modelId"] == "us.anthropic.claude-sonnet-test-v1:0"
    assert kwargs["system"] == [{"text": "You are a support agent."}]
    assert kwargs["messages"][0]["role"] == "user"
    assert kwargs["messages"][0]["content"] == [{"text": "Hi"}]
    assert kwargs["inferenceConfig"]["maxTokens"] == 256


@pytest.mark.unit
def test_validation_exception_maps_to_invalid_request():
    client = MagicMock()
    client.converse.side_effect = _client_error("ValidationException")
    provider = BedrockProvider(client=client)
    with pytest.raises(ProviderInvalidRequest):
        provider.generate(
            system="s",
            messages=[LLMMessage(role="user", content="x")],
            config=_config(),
        )


@pytest.mark.unit
@pytest.mark.security
def test_access_denied_maps_to_auth_error():
    client = MagicMock()
    client.converse.side_effect = _client_error("AccessDeniedException")
    provider = BedrockProvider(client=client)
    with pytest.raises(ProviderAuthError):
        provider.generate(
            system="s",
            messages=[LLMMessage(role="user", content="x")],
            config=_config(),
        )


@pytest.mark.unit
def test_throttling_maps_to_throttled():
    client = MagicMock()
    client.converse.side_effect = _client_error("ThrottlingException")
    provider = BedrockProvider(client=client)
    with pytest.raises(ProviderThrottled):
        provider.generate(
            system="s",
            messages=[LLMMessage(role="user", content="x")],
            config=_config(),
        )


@pytest.mark.unit
def test_timeout_maps_to_provider_timeout():
    from botocore.exceptions import ReadTimeoutError

    client = MagicMock()
    client.converse.side_effect = ReadTimeoutError(endpoint_url="https://bedrock")
    provider = BedrockProvider(client=client)
    with pytest.raises(ProviderTimeout):
        provider.generate(
            system="s",
            messages=[LLMMessage(role="user", content="x")],
            config=_config(),
        )


@pytest.mark.unit
def test_endpoint_connection_error_maps_to_timeout():
    from botocore.exceptions import EndpointConnectionError

    client = MagicMock()
    client.converse.side_effect = EndpointConnectionError(
        endpoint_url="https://bedrock"
    )
    provider = BedrockProvider(client=client)
    with pytest.raises(ProviderTimeout):
        provider.generate(
            system="s",
            messages=[LLMMessage(role="user", content="x")],
            config=_config(),
        )


@pytest.mark.unit
@pytest.mark.security
def test_missing_credentials_maps_to_auth_error():
    from botocore.exceptions import NoCredentialsError

    client = MagicMock()
    client.converse.side_effect = NoCredentialsError()
    provider = BedrockProvider(client=client)
    with pytest.raises(ProviderAuthError):
        provider.generate(
            system="s",
            messages=[LLMMessage(role="user", content="x")],
            config=_config(),
        )


@pytest.mark.unit
def test_multiple_text_blocks_are_joined():
    client = MagicMock()
    client.converse.return_value = {
        "output": {
            "message": {"role": "assistant", "content": [{"text": "a"}, {"text": "b"}]}
        },
        "stopReason": "end_turn",
        "usage": {"inputTokens": 1, "outputTokens": 2},
    }
    provider = BedrockProvider(client=client)
    result = provider.generate(
        system="s", messages=[LLMMessage(role="user", content="x")], config=_config()
    )
    assert result.text == "a\nb"


def _generate(client):
    return BedrockProvider(client=client).generate(
        system="s", messages=[LLMMessage(role="user", content="x")], config=_config()
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("UnauthorizedException", ProviderAuthError),
        ("ModelErrorException", ProviderInvalidRequest),
        ("ServiceQuotaExceededException", ProviderThrottled),
        ("ModelTimeoutException", ProviderTimeout),
    ],
)
def test_additional_converse_error_codes_are_mapped(code, expected):
    """P1: remaining documented Converse error codes map to their categories."""
    client = MagicMock()
    client.converse.side_effect = _client_error(code)
    with pytest.raises(expected):
        _generate(client)


@pytest.mark.unit
def test_connect_timeout_maps_to_provider_timeout():
    """P2: a connect timeout is a provider timeout."""
    from botocore.exceptions import ConnectTimeoutError

    client = MagicMock()
    client.converse.side_effect = ConnectTimeoutError(endpoint_url="https://bedrock")
    with pytest.raises(ProviderTimeout):
        _generate(client)


@pytest.mark.unit
@pytest.mark.security
def test_credential_retrieval_failure_maps_to_auth_error():
    """P3: a credential provider failure is an auth error."""
    from botocore.exceptions import CredentialRetrievalError

    client = MagicMock()
    client.converse.side_effect = CredentialRetrievalError(
        provider="env", error_msg="no creds"
    )
    with pytest.raises(ProviderAuthError):
        _generate(client)


@pytest.mark.unit
def test_other_botocore_error_maps_to_generic_provider_error():
    """P4: any other botocore failure becomes the generic provider error."""
    from botocore.exceptions import BotoCoreError

    client = MagicMock()
    client.converse.side_effect = BotoCoreError()
    with pytest.raises(ProviderError):
        _generate(client)


@pytest.mark.unit
def test_unknown_error_code_maps_to_exact_generic_provider_error():
    """P5: an unrecognised code is the base ProviderError, not a subclass."""
    client = MagicMock()
    client.converse.side_effect = _client_error("SomethingNewException")
    with pytest.raises(ProviderError) as exc:
        _generate(client)
    assert type(exc.value) is ProviderError


@pytest.mark.unit
@pytest.mark.security
def test_provider_error_message_does_not_echo_aws_message():
    """P6: AWS error text (can echo prompt content) never reaches the exception."""
    from botocore.exceptions import ClientError

    client = MagicMock()
    client.converse.side_effect = ClientError(
        {"Error": {"Code": "ValidationException", "Message": "SECRET-PROMPT-TEXT"}},
        "Converse",
    )
    with pytest.raises(ProviderInvalidRequest) as exc:
        _generate(client)
    assert "SECRET-PROMPT-TEXT" not in str(exc.value)


@pytest.mark.unit
def test_response_without_text_blocks_is_a_provider_error():
    """P7: a response with no text content raises ProviderError."""
    client = MagicMock()
    client.converse.return_value = {
        "output": {
            "message": {"role": "assistant", "content": [{"toolUse": {"x": 1}}]}
        },
        "usage": {},
    }
    with pytest.raises(ProviderError):
        _generate(client)


@pytest.mark.unit
def test_malformed_response_shape_is_a_provider_error():
    """P8: a response missing the expected output structure raises ProviderError."""
    client = MagicMock()
    client.converse.return_value = {"foo": 1}
    with pytest.raises(ProviderError):
        _generate(client)


@pytest.mark.unit
def test_text_is_taken_from_text_blocks_when_mixed_with_tool_use():
    """P9: non-text blocks are ignored; only text is returned."""
    client = MagicMock()
    client.converse.return_value = {
        "output": {
            "message": {
                "role": "assistant",
                "content": [{"toolUse": {"x": 1}}, {"text": "ok"}],
            }
        },
        "usage": {"inputTokens": 1, "outputTokens": 1},
    }
    assert _generate(client).text == "ok"


@pytest.mark.unit
def test_missing_usage_is_recorded_as_zero_tokens():
    """P10 (D-9): a response without usage metadata records zero tokens."""
    client = MagicMock()
    client.converse.return_value = {
        "output": {"message": {"role": "assistant", "content": [{"text": "t"}]}},
    }
    result = _generate(client)
    assert result.input_tokens == 0
    assert result.output_tokens == 0


@pytest.mark.unit
@pytest.mark.security
def test_bedrock_client_timeouts_and_retries_are_bounded():
    """P11 (D-10): timeouts equal the config; total attempts = max_retries + 1."""
    from unittest.mock import patch

    with patch("boto3.client") as factory:
        factory.return_value.converse.return_value = _converse_ok()
        BedrockProvider().generate(
            system="s",
            messages=[LLMMessage(role="user", content="x")],
            config=_config(),
        )

    kwargs = factory.call_args.kwargs
    assert kwargs["region_name"] == "us-east-1"
    boto_config = kwargs["config"]
    assert boto_config.connect_timeout == 10
    assert boto_config.read_timeout == 10
    assert boto_config.retries == {"total_max_attempts": 3, "mode": "adaptive"}


@pytest.mark.unit
def test_boto_client_is_created_once_and_reused():
    """P12: repeated calls reuse one boto3 client."""
    from unittest.mock import patch

    with patch("boto3.client") as factory:
        factory.return_value.converse.return_value = _converse_ok()
        provider = BedrockProvider()
        for _ in range(2):
            provider.generate(
                system="s",
                messages=[LLMMessage(role="user", content="x")],
                config=_config(),
            )
    assert factory.call_count == 1


@pytest.mark.unit
def test_sampling_parameters_are_sent_in_inference_config():
    """P13: temperature and topP reach the Converse request."""
    client = MagicMock()
    client.converse.return_value = _converse_ok()
    _generate(client)
    inference = client.converse.call_args.kwargs["inferenceConfig"]
    assert inference["temperature"] == 0.2
    assert inference["topP"] == 0.9


@pytest.mark.unit
@pytest.mark.parametrize(
    "code",
    [
        "ServiceUnavailableException",
        "InternalServerException",
        "ModelNotReadyException",
    ],
)
def test_transient_converse_errors_map_to_provider_unavailable(code):
    """R1 (D-8): transient service errors have their own category."""
    from src.modules.llm import exceptions as provider_exceptions

    unavailable = getattr(provider_exceptions, "ProviderUnavailable", None)
    assert unavailable is not None, "ProviderUnavailable is not defined"
    client = MagicMock()
    client.converse.side_effect = _client_error(code)
    with pytest.raises(unavailable):
        _generate(client)


@pytest.mark.unit
def test_resource_not_found_maps_to_invalid_request():
    """R2 (D-8): a missing model or profile is a configuration error."""
    client = MagicMock()
    client.converse.side_effect = _client_error("ResourceNotFoundException")
    with pytest.raises(ProviderInvalidRequest):
        _generate(client)
