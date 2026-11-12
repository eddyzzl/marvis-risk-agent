import json
from http.client import RemoteDisconnected
import traceback
from urllib.error import HTTPError, URLError

import pytest

from marvis.llm_outbound import outbound_prompt
from marvis.llm_client import (
    LLMClientError,
    LLMClientErrorKind,
    OpenAICompatibleLLMClient,
)


def test_llm_client_error_legacy_message_constructor_keeps_safe_defaults():
    error = LLMClientError("legacy message")

    assert str(error) == "legacy message"
    assert error.args == ("legacy message",)
    assert error.error_kind is None
    assert error.retry_count == 0
    assert error.finish_reason is None
    assert error.reasoning_tokens is None


def test_llm_client_error_kind_accepts_only_the_fixed_enum():
    error = LLMClientError(
        "safe message",
        error_kind=LLMClientErrorKind.TIMEOUT,
    )

    assert error.error_kind is LLMClientErrorKind.TIMEOUT
    assert error.error_kind == "timeout"
    with pytest.raises(TypeError, match="LLMClientErrorKind"):
        LLMClientError("safe message", error_kind="raw response text")


def test_llm_client_error_sanitizes_telemetry_scalars():
    private_text = "response-body-must-not-be-an-attribute"
    error = LLMClientError(
        "safe message",
        error_kind=LLMClientErrorKind.EMPTY_RESPONSE,
        retry_count="2",
        finish_reason=private_text,
        reasoning_tokens="1900",
    )

    assert error.retry_count == 2
    assert error.finish_reason == "other"
    assert error.reasoning_tokens == 1900
    assert private_text not in json.dumps(error.__dict__, default=str)


class _StreamingResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        events = [
            'data: {"choices":[{"delta":{"reasoning_content":"hidden thinking"}}]}\n',
            'data: {"choices":[{"delta":{"content":"第一段"}}]}\n',
            'data: {"choices":[{"delta":{"content":"第二段"}}]}\n',
            "data: [DONE]\n",
        ]
        return iter(event.encode("utf-8") for event in events)


class _JsonResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        return iter([
            b'{"choices":[{"message":{"content":"plain json"}}]}',
        ])


class _MalformedJsonResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        return iter([b"response-body-must-not-leak"])


class _ReasoningJsonResponse:
    def __init__(
        self,
        *,
        content: str,
        reasoning_content: str,
        finish_reason: str,
        reasoning_tokens: int,
    ) -> None:
        self.payload = {
            "choices": [
                {
                    "finish_reason": finish_reason,
                    "message": {
                        "content": content,
                        "reasoning_content": reasoning_content,
                    },
                }
            ],
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": reasoning_tokens,
                "completion_tokens_details": {
                    "reasoning_tokens": reasoning_tokens,
                },
            },
        }

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        return iter([json.dumps(self.payload).encode("utf-8")])


class _InterruptedStreamingResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        raise RemoteDisconnected("stream dropped")


def test_openai_compatible_client_defaults_to_portable_stream_payload(monkeypatch):
    captured = {}
    chunks = []

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["authorization"] = request.get_header("Authorization")
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _StreamingResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.deepseek.com",
            "model_name": "deepseek-v4-pro",
            "api_key": "secret",
            "timeout_seconds": 45,
        }
    ).complete(
        system_prompt="You are a helpful assistant",
        user_prompt=outbound_prompt({}),
        response_format={"type": "json_object"},
        on_delta=chunks.append,
    )

    assert content == "第一段第二段"
    assert chunks == ["第一段", "第二段"]
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["timeout"] == 45
    assert captured["authorization"] == "Bearer secret"
    assert captured["payload"]["model"] == "deepseek-v4-pro"
    assert captured["payload"]["stream"] is True
    assert "reasoning_effort" not in captured["payload"]
    assert captured["payload"]["thinking"] == {"type": "disabled"}
    assert captured["payload"]["response_format"] == {"type": "json_object"}


def test_client_rejects_non_http_base_url():
    with pytest.raises(LLMClientError):
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "file:///etc",
                "model_name": "m",
                "api_key": "secret",
            }
        ).complete(system_prompt="s", user_prompt=outbound_prompt({}))


@pytest.mark.parametrize(
    ("profile", "complete_kwargs", "expected_kind"),
    [
        (
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "",
            },
            {},
            LLMClientErrorKind.INCOMPLETE_PROFILE,
        ),
        (
            {
                "api_base_url": "file:///private/model",
                "model_name": "m",
                "api_key": "secret",
            },
            {},
            LLMClientErrorKind.INVALID_URL,
        ),
        (
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "context_window": 100,
            },
            {"system_prompt": "s" * 500, "max_tokens": 50},
            LLMClientErrorKind.CONTEXT_LENGTH_EXCEEDED,
        ),
    ],
)
def test_complete_preflight_failures_use_fixed_error_kinds(
    monkeypatch,
    profile,
    complete_kwargs,
    expected_kind,
):
    monkeypatch.setattr(
        "marvis.llm_client.urlopen",
        lambda *_args, **_kwargs: pytest.fail("preflight failure sent a request"),
    )
    kwargs = {"system_prompt": "s", "user_prompt": outbound_prompt({}), **complete_kwargs}

    with pytest.raises(LLMClientError) as exc_info:
        OpenAICompatibleLLMClient(profile).complete(**kwargs)

    assert exc_info.value.error_kind is expected_kind
    assert exc_info.value.retry_count == 0


def test_client_honors_reasoning_effort_from_profile(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _StreamingResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.deepseek.com",
            "model_name": "deepseek-v4-pro",
            "api_key": "secret",
            "enable_thinking": True,
            "reasoning_effort": "low",
            "thinking_style": "openai_reasoning",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}))

    assert captured["payload"]["reasoning_effort"] == "low"
    assert captured["payload"]["thinking"] == {"type": "enabled"}


def test_client_sends_extra_request_fields_when_configured(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _StreamingResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "compatible-model",
            "api_key": "secret",
            "extra_request_fields": {"top_p": 0.8},
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}))

    assert captured["payload"]["top_p"] == 0.8
    assert "thinking" not in captured["payload"]


def test_client_can_request_non_streaming_json_response(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "compatible-model",
            "api_key": "secret",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    assert content == "plain json"
    assert captured["payload"]["stream"] is False


def test_client_wraps_stream_interruptions(monkeypatch):
    def fake_urlopen(request, timeout):
        return _InterruptedStreamingResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="LLM stream interrupted"):
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "compatible-model",
                "api_key": "secret",
            }
        ).complete(system_prompt="s", user_prompt=outbound_prompt({}))


def test_client_sends_json_schema_when_profile_supports_it(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    schema = {"name": "decision", "schema": {"type": "object"}, "strict": True}
    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "structured_output": "json_schema",
        }
    ).complete(
        system_prompt="s",
        user_prompt=outbound_prompt({}),
        response_format={"type": "json_object"},
        json_schema=schema,
        stream=False,
    )

    assert captured["payload"]["response_format"] == {
        "type": "json_schema",
        "json_schema": schema,
    }


def test_client_falls_back_to_json_object_when_schema_unsupported(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    schema = {"name": "decision", "schema": {"type": "object"}, "strict": True}
    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            # JSON syntax is provider-enforced; fields are conveyed in the prompt.
        }
    ).complete(
        system_prompt="s",
        user_prompt=outbound_prompt({}),
        response_format={"type": "json_object"},
        json_schema=schema,
        stream=False,
    )

    assert captured["payload"]["response_format"] == {"type": "json_object"}


class _JsonResponseWithUsage:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        return iter([
            b'{"choices":[{"message":{"content":"ok"}}],'
            b'"usage":{"prompt_tokens":11,"completion_tokens":7}}',
        ])


class _EmptyJsonResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        return iter([
            b'{"choices":[{"message":{"content":'
            b'"<think>reasoning only</think>   "}}],'
            b'"usage":{"prompt_tokens":11,"completion_tokens":7}}',
        ])


def test_complete_invokes_on_call_recorded_with_usage(monkeypatch):
    requests = []
    def fake_urlopen(request, timeout):
        requests.append(json.loads(request.data))
        return _JsonResponseWithUsage()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    records = []
    OpenAICompatibleLLMClient(
        {
            "model_id": "m1",
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(
        system_prompt="sys",
        user_prompt=outbound_prompt({}),
        stream=False,
        caller="gate",
        on_call_recorded=records.append,
    )

    assert len(records) == 1
    record = records[0]
    assert record["caller"] == "gate"
    assert record["model_id"] == "m1"
    assert record["prompt_tokens"] == 11
    assert record["completion_tokens"] == 7
    assert record["ok"] is True
    assert record["error_kind"] is None
    assert record["streamed"] is False
    assert record["prompt_chars"] == sum(len(message["content"]) for message in requests[0]["messages"])
    assert record["latency_ms"] >= 0


def test_streaming_requests_include_usage_stream_option(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _StreamingResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}))

    assert captured["payload"]["stream_options"] == {"include_usage": True}


class _Http4xxError(HTTPError):
    def __init__(self):
        super().__init__(
            url="https://api.example.com/v1/chat/completions",
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=None,
        )

    def read(self):
        return b""


class _Http5xxError(HTTPError):
    def __init__(self):
        super().__init__(
            url="https://api.example.com/v1/chat/completions",
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=None,
        )

    def read(self):
        return b""


def test_transient_failure_is_retried_once_then_succeeds(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}
    records = []

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise URLError("connection reset")
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(
        system_prompt="s",
        user_prompt=outbound_prompt({}),
        stream=False,
        on_call_recorded=records.append,
    )

    assert content == "plain json"
    assert calls["n"] == 2
    assert records[0]["ok"] is True
    assert records[0]["retry_count"] == 1


def test_connection_retry_exhaustion_exposes_only_safe_typed_telemetry(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}
    credential = "credential-must-not-leak"
    response_text = "response-body-must-not-leak"
    prompt_text = "prompt-must-not-leak"

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise URLError(f"{response_text} {credential}")

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError) as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": credential,
                "transport_max_retries": 2,
            }
        ).complete(
            system_prompt=prompt_text,
            user_prompt=outbound_prompt({"goal": prompt_text}),
            stream=False,
        )

    error = exc_info.value
    rendered = "".join(traceback.format_exception(error))
    attributes = json.dumps(error.__dict__, default=str)
    assert calls["n"] == 3
    assert error.error_kind is LLMClientErrorKind.CONNECTION
    assert error.retry_count == 2
    assert error.finish_reason is None
    assert error.reasoning_tokens is None
    for private_text in (credential, response_text, prompt_text):
        assert private_text not in str(error)
        assert private_text not in attributes
        assert private_text not in rendered


def test_timeout_retry_exhaustion_exposes_fixed_error_kind(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise TimeoutError

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="timed out") as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "transport_max_retries": 2,
            }
        ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    assert calls["n"] == 3
    assert exc_info.value.error_kind is LLMClientErrorKind.TIMEOUT
    assert exc_info.value.retry_count == 2


def test_http_5xx_retry_exhaustion_exposes_fixed_error_kind(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise _Http5xxError()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="LLM HTTP 503") as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "transport_max_retries": 2,
            }
        ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    assert calls["n"] == 3
    assert exc_info.value.error_kind is LLMClientErrorKind.HTTP_5XX
    assert exc_info.value.retry_count == 2


def test_invalid_response_after_retry_exposes_safe_typed_telemetry(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise URLError("transient")
        return _MalformedJsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError) as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "transport_max_retries": 2,
            }
        ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    error = exc_info.value
    rendered = "".join(traceback.format_exception(error))
    assert calls["n"] == 3
    assert error.error_kind is LLMClientErrorKind.INVALID_RESPONSE
    assert error.retry_count == 2
    assert "response-body-must-not-leak" not in str(error)
    assert "response-body-must-not-leak" not in json.dumps(error.__dict__, default=str)
    assert "response-body-must-not-leak" not in rendered


def test_invalid_response_is_retried_then_valid_response_succeeds(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    responses = iter([_MalformedJsonResponse(), _JsonResponse()])
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        return next(responses)

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    result = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "transport_max_retries": 1,
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    assert result == "plain json"
    assert calls["n"] == 2


def test_empty_response_is_retried_then_nonempty_response_succeeds(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    responses = iter([_EmptyJsonResponse(), _JsonResponse()])
    calls = {"n": 0}
    records = []

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        return next(responses)

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(
        system_prompt="s",
        user_prompt=outbound_prompt({}),
        stream=False,
        on_call_recorded=records.append,
    )

    assert content == "plain json"
    assert calls["n"] == 2
    assert len(records) == 1
    assert records[0]["ok"] is True
    assert records[0]["error_kind"] is None
    assert records[0]["retry_count"] == 1


def test_empty_response_retry_exhaustion_records_typed_failure(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}
    records = []

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        return _EmptyJsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="empty response") as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "transport_max_retries": 2,
            }
        ).complete(
            system_prompt="s",
            user_prompt=outbound_prompt({}),
            stream=False,
            on_call_recorded=records.append,
        )

    assert calls["n"] == 3
    assert len(records) == 1
    assert records[0]["ok"] is False
    assert records[0]["error_kind"] == "empty_response"
    assert records[0]["retry_count"] == 2
    assert exc_info.value.error_kind is LLMClientErrorKind.EMPTY_RESPONSE
    assert exc_info.value.retry_count == 2
    assert exc_info.value.finish_reason is None
    assert exc_info.value.reasoning_tokens is None


def test_empty_reasoning_only_response_records_safe_length_telemetry(
    monkeypatch, caplog
):
    private_reasoning = "private chain that must never be persisted"
    records = []

    monkeypatch.setattr(
        "marvis.llm_client.urlopen",
        lambda request, timeout: _ReasoningJsonResponse(
            content="",
            reasoning_content=private_reasoning,
            finish_reason="length",
            reasoning_tokens=2048,
        ),
    )

    with pytest.raises(LLMClientError, match="empty response"):
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "transport_max_retries": 0,
            }
        ).complete(
            system_prompt="s",
            user_prompt=outbound_prompt({}),
            stream=False,
            on_call_recorded=records.append,
        )

    assert records[0]["finish_reason"] == "length"
    assert records[0]["reasoning_tokens"] == 2048
    assert records[0]["reasoning_chars"] == len(private_reasoning)
    assert private_reasoning not in caplog.text
    assert private_reasoning not in json.dumps(records)
    assert "finish_reason=length" in caplog.text
    assert "reasoning_tokens=2048" in caplog.text
    assert f"reasoning_chars={len(private_reasoning)}" in caplog.text


def test_reasoning_budget_exhaustion_after_two_retries_is_typed(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        return _ReasoningJsonResponse(
            content="",
            reasoning_content="private reasoning",
            finish_reason="length",
            reasoning_tokens=1900,
        )

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="empty response") as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "transport_max_retries": 2,
            }
        ).complete(
            system_prompt="s",
            user_prompt=outbound_prompt({}),
            stream=False,
            max_tokens=2000,
        )

    error = exc_info.value
    assert calls["n"] == 3
    assert error.error_kind is LLMClientErrorKind.REASONING_BUDGET_EXHAUSTED
    assert error.retry_count == 2
    assert error.finish_reason == "length"
    assert error.reasoning_tokens == 1900


def test_nonempty_response_records_finish_reason_and_reasoning_length(monkeypatch):
    records = []
    monkeypatch.setattr(
        "marvis.llm_client.urlopen",
        lambda request, timeout: _ReasoningJsonResponse(
            content='{"operation":"backtest"}',
            reasoning_content="hidden",
            finish_reason="stop",
            reasoning_tokens=7,
        ),
    )

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(
        system_prompt="s",
        user_prompt=outbound_prompt({}),
        stream=False,
        on_call_recorded=records.append,
    )

    assert content == '{"operation":"backtest"}'
    assert records[0]["finish_reason"] == "stop"
    assert records[0]["reasoning_tokens"] == 7
    assert records[0]["reasoning_chars"] == len("hidden")


def test_nonempty_response_is_not_retried(monkeypatch):
    calls = {"n": 0}
    records = []

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "transport_max_retries": 3,
        }
    ).complete(
        system_prompt="s",
        user_prompt=outbound_prompt({}),
        stream=False,
        on_call_recorded=records.append,
    )

    assert content == "plain json"
    assert calls["n"] == 1
    assert len(records) == 1
    assert records[0]["ok"] is True
    assert records[0]["retry_count"] == 0


def test_http_4xx_is_not_retried(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}
    records = []

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise _Http4xxError()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="LLM HTTP 400") as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
            }
        ).complete(
            system_prompt="s",
            user_prompt=outbound_prompt({}),
            stream=False,
            on_call_recorded=records.append,
        )

    assert calls["n"] == 1
    assert records[0]["ok"] is False
    assert records[0]["error_kind"] == "http_4xx"
    assert type(records[0]["error_kind"]) is str
    assert records[0]["retry_count"] == 0
    assert exc_info.value.error_kind is LLMClientErrorKind.HTTP_4XX
    assert exc_info.value.retry_count == 0


class _InterruptedAfterDeltaResponse:
    def __init__(self, error_type=RemoteDisconnected):
        self.error_type = error_type

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        yield 'data: {"choices":[{"delta":{"content":"partial"}}]}\n'.encode("utf-8")
        raise self.error_type("stream dropped after first delta")


@pytest.mark.parametrize("error_type", [RemoteDisconnected, TimeoutError])
def test_interruption_after_on_delta_is_not_retried(monkeypatch, error_type):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    calls = {"n": 0}
    deltas = []
    records = []

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        return _InterruptedAfterDeltaResponse(error_type)

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="LLM stream interrupted") as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
            }
        ).complete(
            system_prompt="s", user_prompt=outbound_prompt({}),
            on_delta=deltas.append, on_call_recorded=records.append,
        )

    assert calls["n"] == 1
    assert deltas == ["partial"]
    assert exc_info.value.error_kind is LLMClientErrorKind.STREAM_INTERRUPTED
    assert exc_info.value.retry_count == 0
    assert len(records) == 1
    assert records[0]["error_kind"] == "stream_interrupted"
    assert records[0]["retry_count"] == 0


def _capture_payload(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _StreamingResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)
    return captured


def test_thinking_style_none_sends_no_nonstandard_fields(monkeypatch):
    captured = _capture_payload(monkeypatch)
    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "enable_thinking": True,
            "reasoning_effort": "high",
            # thinking_style defaults to "none"
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}))
    payload = captured["payload"]
    assert "reasoning_effort" not in payload
    assert "thinking" not in payload
    assert "chat_template_kwargs" not in payload


@pytest.mark.parametrize("stream", [False, True])
def test_official_deepseek_explicit_thinking_off_reaches_wire(monkeypatch, stream):
    captured = _capture_payload(monkeypatch)
    client = OpenAICompatibleLLMClient({
        "api_base_url": "https://api.deepseek.com/v1", "model_name": "deepseek-v4-pro",
        "api_key": "secret", "enable_thinking": False, "thinking_style": "none",
    })
    if stream:
        client.complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=True, on_delta=lambda _: None)
    else:
        client.complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert captured["payload"]["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in captured["payload"]


@pytest.mark.parametrize("effort,expected", [("low", "low"), ("medium", "high"), ("xhigh", "high"), ("max", "max")])
def test_official_deepseek_thinking_effort_matches_provider_contract(monkeypatch, effort, expected):
    captured = _capture_payload(monkeypatch)
    OpenAICompatibleLLMClient({
        "api_base_url": "https://api.deepseek.com", "model_name": "deepseek-v4-flash",
        "api_key": "secret", "enable_thinking": True, "reasoning_effort": effort,
    }).complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert captured["payload"]["thinking"] == {"type": "enabled"}
    assert captured["payload"]["reasoning_effort"] == expected


def test_deepseek_named_model_on_other_host_does_not_infer_provider_toggle(monkeypatch):
    captured = _capture_payload(monkeypatch)
    OpenAICompatibleLLMClient({
        "api_base_url": "https://api.deepseek.com.example.org/v1", "model_name": "deepseek-v4-pro",
        "api_key": "secret", "enable_thinking": False,
    }).complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert "thinking" not in captured["payload"]


def test_deepseek_mode_contract_survives_loopback_metering_route(monkeypatch):
    captured = _capture_payload(monkeypatch)
    OpenAICompatibleLLMClient({
        "api_base_url": "http://127.0.0.1:8769/v1", "model_name": "deepseek-v4-pro",
        "api_key": "ephemeral-local-token", "enable_thinking": False, "thinking_style": "deepseek",
    }).complete(system_prompt="s", user_prompt=outbound_prompt({}))
    assert captured["payload"]["thinking"] == {"type": "disabled"}


def test_thinking_style_qwen_sends_chat_template_kwargs(monkeypatch):
    captured = _capture_payload(monkeypatch)
    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "enable_thinking": True,
            "thinking_style": "qwen_chat_template",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}))
    payload = captured["payload"]
    assert payload["chat_template_kwargs"] == {"enable_thinking": True}
    assert "reasoning_effort" not in payload
    assert "thinking" not in payload


def test_thinking_style_anthropic_sends_thinking_field(monkeypatch):
    captured = _capture_payload(monkeypatch)
    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "enable_thinking": True,
            "thinking_style": "anthropic",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}))
    payload = captured["payload"]
    assert payload["thinking"] == {"type": "enabled"}
    assert "reasoning_effort" not in payload


class _ThinkResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        return iter([
            b'{"choices":[{"message":{"content":'
            b'"<think>weighing options</think>final answer"}}]}',
        ])


def test_complete_strips_thinking_from_final_content(monkeypatch):
    def fake_urlopen(request, timeout):
        return _ThinkResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    assert content == "final answer"


# --- LLM-5: context-window budget ---------------------------------------------
def test_complete_sends_default_max_tokens_when_unset(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    assert captured["payload"]["max_tokens"] == 2048


def test_complete_honors_explicit_max_tokens_and_profile_defaults(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "max_output_tokens": 512,
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)
    assert captured["payload"]["max_tokens"] == 512

    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False, max_tokens=99)
    assert captured["payload"]["max_tokens"] == 99


def test_complete_rejects_prompt_that_exceeds_context_window(monkeypatch):
    def fake_urlopen(request, timeout):
        raise AssertionError("must not send a request once the pre-flight budget check fails")

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="上下文过长"):
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
                "context_window": 100,
                "max_output_tokens": 50,
            }
        ).complete(system_prompt="s" * 500, user_prompt=outbound_prompt({"features": [f"column_{i}_with_a_long_structural_name" for i in range(200)]}), stream=False)


def test_complete_allows_prompt_within_context_window(monkeypatch):
    def fake_urlopen(request, timeout):
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    content = OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
            "context_window": 32768,
            "max_output_tokens": 2048,
        }
    ).complete(system_prompt="s", user_prompt=outbound_prompt({}), stream=False)

    assert content == "plain json"


class _ContextLengthExceededError(HTTPError):
    def __init__(self):
        super().__init__(
            url="https://api.example.com/v1/chat/completions",
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=None,
        )
        self._body = json.dumps(
            {"error": {"message": "the rejected prompt echoed back", "code": "context_length_exceeded", "type": "invalid_request_error"}}
        ).encode("utf-8")

    def read(self):
        return self._body


def test_context_length_exceeded_body_is_classified_without_leaking_message(monkeypatch):
    monkeypatch.setattr("marvis.llm_client.time.sleep", lambda _s: None)
    records = []

    def fake_urlopen(request, timeout):
        raise _ContextLengthExceededError()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError, match="context_length_exceeded") as exc_info:
        OpenAICompatibleLLMClient(
            {
                "api_base_url": "https://api.example.com/v1",
                "model_name": "m",
                "api_key": "secret",
            }
        ).complete(
            system_prompt="s",
            user_prompt=outbound_prompt({}),
            stream=False,
            on_call_recorded=records.append,
        )

    assert "rejected prompt echoed back" not in str(exc_info.value)
    assert records[0]["error_kind"] == "context_length_exceeded"


def test_complete_records_prompt_name_version_and_truncated_flag(monkeypatch):
    def fake_urlopen(request, timeout):
        return _JsonResponse()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    records = []
    OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "m",
            "api_key": "secret",
        }
    ).complete(
        system_prompt="s",
        user_prompt=outbound_prompt({}),
        stream=False,
        caller="gate",
        prompt_name="GATE_SYSTEM_TEMPLATE",
        prompt_version=1,
        truncated=True,
        on_call_recorded=records.append,
    )

    assert records[0]["prompt_name"] == "GATE_SYSTEM_TEMPLATE"
    assert records[0]["prompt_version"] == 1
    assert records[0]["truncated"] is True


def test_estimate_tokens_counts_cjk_and_ascii_differently():
    from marvis.llm_client import estimate_tokens

    ascii_tokens = estimate_tokens("a" * 40)
    cjk_tokens = estimate_tokens("测" * 40)

    assert cjk_tokens > ascii_tokens


# --- GAP-8: LLM connection preflight ----------------------------------------


def test_llm_connection_test_succeeds_with_short_ping(monkeypatch):
    from marvis.llm_client import test_llm_connection

    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _JsonResponseWithModel()

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    result = test_llm_connection(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "gpt-test",
            "api_key": "secret",
        }
    )

    assert result.ok is True
    assert result.model_echo == "gpt-test"
    assert result.error_kind is None
    assert result.latency_ms >= 0
    assert captured["url"] == "https://api.example.com/v1/chat/completions"
    assert captured["payload"]["max_tokens"] == 8
    assert captured["payload"]["stream"] is False


def test_llm_connection_test_reports_incomplete_profile_without_network_call(monkeypatch):
    from marvis.llm_client import test_llm_connection

    def fail_urlopen(*_args, **_kwargs):
        raise AssertionError("should not attempt a network call")

    monkeypatch.setattr("marvis.llm_client.urlopen", fail_urlopen)

    result = test_llm_connection({"api_base_url": "", "model_name": "", "api_key": ""})

    assert result.ok is False
    assert result.error_kind == "incomplete_profile"


def test_llm_connection_test_classifies_connection_refused(monkeypatch):
    from marvis.llm_client import test_llm_connection

    def fake_urlopen(request, timeout):
        raise URLError(ConnectionRefusedError("connection refused"))

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    result = test_llm_connection(
        {
            "api_base_url": "http://127.0.0.1:1",
            "model_name": "gpt-test",
            "api_key": "secret",
        }
    )

    assert result.ok is False
    assert result.error_kind == "connection"


def test_llm_connection_test_classifies_http_404_as_actionable_hint(monkeypatch):
    from marvis.llm_client import test_llm_connection

    def fake_urlopen(request, timeout):
        raise HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    result = test_llm_connection(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "gpt-test",
            "api_key": "secret",
        }
    )

    assert result.ok is False
    assert result.error_kind == "http_404"
    assert "API 地址" in result.error_detail


class _JsonResponseWithModel:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(
            {"model": "gpt-test", "choices": [{"message": {"content": "pong"}}]}
        ).encode("utf-8")


# -- whole-call deadline -------------------------------------------------------


class _FakeClock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class _TricklingResponse:
    """Emits one token per ``step`` seconds forever: never trips a read timeout."""

    def __init__(self, clock, step):
        self.clock = clock
        self.step = step

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def __iter__(self):
        while True:
            self.clock.now += self.step
            yield b'data: {"choices":[{"delta":{"content":"x"}}]}\n'


def _deadline_client(**profile):
    return OpenAICompatibleLLMClient(
        {
            "api_base_url": "https://api.example.com/v1",
            "model_name": "compatible-model",
            "api_key": "secret",
            **profile,
        }
    )


def test_trickling_stream_ends_at_the_call_deadline(monkeypatch):
    clock = _FakeClock()
    monkeypatch.setattr("marvis.llm_client.time", clock)
    attempts = []

    def fake_urlopen(request, timeout):
        attempts.append(timeout)
        return _TricklingResponse(clock, step=5)

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError) as excinfo:
        _deadline_client(timeout_seconds=30, total_timeout_seconds=120).complete(
            system_prompt="s", user_prompt=outbound_prompt({})
        )

    assert excinfo.value.error_kind is LLMClientErrorKind.TIMEOUT
    assert len(attempts) == 1, "a call that has used its whole budget is not retried"
    assert clock.now - 1000.0 <= 130


def test_retries_stop_once_the_call_deadline_has_passed(monkeypatch):
    clock = _FakeClock()
    monkeypatch.setattr("marvis.llm_client.time", clock)
    attempts = []

    def fake_urlopen(request, timeout):
        attempts.append(timeout)
        clock.now += timeout  # each attempt burns its full read timeout
        raise TimeoutError

    monkeypatch.setattr("marvis.llm_client.urlopen", fake_urlopen)

    with pytest.raises(LLMClientError) as excinfo:
        _deadline_client(
            timeout_seconds=40, total_timeout_seconds=100, transport_max_retries=10
        ).complete(system_prompt="s", user_prompt=outbound_prompt({}))

    assert excinfo.value.error_kind is LLMClientErrorKind.TIMEOUT
    assert len(attempts) == 3
    assert attempts[-1] < 40, "the last attempt only gets the time that is left"


def test_default_call_budget_does_not_cut_a_slow_but_finishing_stream(monkeypatch):
    clock = _FakeClock()
    monkeypatch.setattr("marvis.llm_client.time", clock)

    class _SlowFinishing(_TricklingResponse):
        def __iter__(self):
            for _ in range(20):  # 20 tokens x 10s = 200s, under the 300s floor
                self.clock.now += self.step
                yield b'data: {"choices":[{"delta":{"content":"x"}}]}\n'
            yield b"data: [DONE]\n"

    monkeypatch.setattr(
        "marvis.llm_client.urlopen",
        lambda request, timeout: _SlowFinishing(clock, step=10),
    )

    content = _deadline_client(timeout_seconds=60).complete(
        system_prompt="s", user_prompt=outbound_prompt({})
    )

    assert content == "x" * 20


def test_default_call_budget_grows_with_the_allowed_answer_length():
    from marvis.llm_client import _call_budget_seconds

    assert _call_budget_seconds({}, 60) == 300
    assert _call_budget_seconds({}, 120) == 480
    # 8192 tokens at the slowest speed still treated as working: about 68 minutes.
    assert _call_budget_seconds({}, 60, max_tokens=8192) == 4096
    assert _call_budget_seconds({"total_timeout_seconds": 90}, 60, max_tokens=8192) == 90
    assert _call_budget_seconds({"total_timeout_seconds": "nan"}, 60) == 300
