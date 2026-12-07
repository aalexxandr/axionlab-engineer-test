import base64
import dataclasses
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from fakes import Sleeps

from esgcheck.model import build_client
from esgcheck.model.anthropic_transport import AnthropicTransport
from esgcheck.model.client import (
    Answer,
    KeyRejectedError,
    LongAnswer,
    ModelError,
    Reply,
    Request,
    RetryableError,
    Unavailable,
)
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Secret, Settings

REQUEST = Request("claude-test-model", Prompt("p1", "Read it."), b"\x89PNG-bytes", 777)


def status_error(code: int) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(code, request=request, json={"error": {"message": "x"}})
    return anthropic.APIStatusError("failed", response=response, body=None)


@dataclass
class Block:
    type: str
    text: str = ""


@dataclass
class Usage:
    input_tokens: int = 1000
    output_tokens: int = 500
    cache_creation_input_tokens: int | None = None
    cache_read_input_tokens: int | None = None


@dataclass
class Response:
    content: list[Block]
    stop_reason: str = "end_turn"
    usage: Usage = field(default_factory=Usage)


@dataclass
class FakeStream:
    outcome: Response | Exception

    def __enter__(self) -> "FakeStream":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def get_final_message(self) -> Response:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@dataclass
class FakeMessages:
    outcome: Response | Exception
    calls: list[dict[str, Any]] = field(default_factory=list)
    streamed: list[dict[str, Any]] = field(default_factory=list)

    def stream(self, **kwargs: Any) -> FakeStream:
        self.streamed.append(kwargs)
        return FakeStream(self.outcome)

    def create(self, **kwargs: Any) -> Response:
        self.calls.append(kwargs)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


@dataclass
class FakeSdk:
    messages: FakeMessages


def transport_for(outcome: Response | Exception) -> tuple[AnthropicTransport, FakeMessages]:
    messages = FakeMessages(outcome)
    return AnthropicTransport(FakeSdk(messages)), messages  # type: ignore[arg-type]


def test_the_request_is_an_image_block_then_the_prompt_text() -> None:
    transport, messages = transport_for(Response([Block("text", "page text")]))

    reply = transport.send(REQUEST)

    assert reply == Reply("page text", 1000, 500)
    [call] = messages.calls
    assert call["model"] == "claude-test-model"
    assert call["max_tokens"] == 777
    [message] = call["messages"]
    assert message["role"] == "user"
    image, prompt = message["content"]
    assert image == {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/png",
            "data": base64.b64encode(b"\x89PNG-bytes").decode("ascii"),
        },
    }
    assert prompt == {"type": "text", "text": "Read it."}


def test_text_blocks_are_joined_and_other_blocks_ignored() -> None:
    transport, _ = transport_for(
        Response([Block("text", "one"), Block("thinking", "hmm"), Block("text", "two")])
    )

    assert transport.send(REQUEST).text == "one\ntwo"


def test_an_answer_cut_off_by_the_token_limit_is_an_error() -> None:
    transport, _ = transport_for(Response([Block("text", "half a pa")], stop_reason="max_tokens"))

    with pytest.raises(ModelError, match="cut off") as caught:
        transport.send(REQUEST)

    assert (caught.value.input_tokens, caught.value.output_tokens) == (1000, 500)


@pytest.mark.parametrize("code", [401, 403])
def test_401_and_403_mean_a_rejected_key(code: int) -> None:
    transport, _ = transport_for(status_error(code))

    with pytest.raises(KeyRejectedError):
        transport.send(REQUEST)


@pytest.mark.parametrize("code", [429, 500, 502, 503, 529])
def test_429_529_and_5xx_are_retryable(code: int) -> None:
    transport, _ = transport_for(status_error(code))

    with pytest.raises(RetryableError, match=str(code)):
        transport.send(REQUEST)


@pytest.mark.parametrize("code", [400, 404, 413, 422])
def test_other_statuses_are_plain_errors(code: int) -> None:
    transport, _ = transport_for(status_error(code))

    with pytest.raises(ModelError, match=str(code)) as caught:
        transport.send(REQUEST)

    assert not isinstance(caught.value, RetryableError | KeyRejectedError)


def test_connection_errors_and_timeouts_are_retryable() -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    for error in (
        anthropic.APIConnectionError(request=request),
        anthropic.APITimeoutError(request=request),
    ):
        transport, _ = transport_for(error)

        with pytest.raises(RetryableError):
            transport.send(REQUEST)


def test_the_error_text_never_holds_the_key_or_the_response_body() -> None:
    transport, _ = transport_for(status_error(400))

    with pytest.raises(ModelError) as caught:
        transport.send(REQUEST)

    assert str(caught.value) == "request failed (HTTP 400)"


def test_the_live_client_switches_the_sdk_retries_off(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    class Recorder:
        def __init__(self, **kwargs: Any) -> None:
            seen.update(kwargs)

    monkeypatch.setattr(anthropic, "Anthropic", Recorder)

    AnthropicTransport.live(Secret("test-key-123"), timeout_seconds=45)

    assert seen == {"api_key": "test-key-123", "max_retries": 0, "timeout": 45.0}


def test_build_client_without_a_key_is_unavailable(tmp_path: Path) -> None:
    client = build_client(Settings(cache_dir=tmp_path), logging.getLogger("test-model"))

    assert client.transcribe_image(b"png", Prompt("p1", "x")) == Unavailable("no Anthropic API key")


def test_build_client_with_a_key_uses_the_given_transport(tmp_path: Path) -> None:
    messages = FakeMessages(Response([Block("text", "hello")]))
    settings = Settings(cache_dir=tmp_path, anthropic_api_key=Secret("test-key-123"))
    transport = AnthropicTransport(FakeSdk(messages))  # type: ignore[arg-type]
    client = build_client(
        settings, logging.getLogger("test-model"), transport=transport, sleep=Sleeps()
    )

    result = client.transcribe_image(b"png", Prompt("p1", "x"))

    assert result == Answer("hello", from_cache=False)
    assert (tmp_path / "model").is_dir()


def test_a_timeout_is_named_as_a_timeout() -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    transport, _ = transport_for(anthropic.APITimeoutError(request=request))

    with pytest.raises(RetryableError, match="timed out"):
        transport.send(REQUEST)


def test_a_missing_model_is_named_in_the_error() -> None:
    transport, _ = transport_for(status_error(404))

    with pytest.raises(ModelError, match="HTTP 404.*not found"):
        transport.send(REQUEST)


SCHEMA = {"type": "object", "properties": {"title": {"type": "string"}}}
TEXT_REQUEST = Request(
    "claude-text-model",
    Prompt("p1", "Describe the document."),
    None,
    888,
    "page 1: hello",
    SCHEMA,
)


def test_a_text_request_is_the_prompt_as_system_and_the_input_as_the_user_message() -> None:
    transport, messages = transport_for(Response([Block("text", '{"title": "x"}')]))

    text = transport.send(TEXT_REQUEST).text

    assert text == '{"title": "x"}'
    [call] = messages.calls
    assert call["model"] == "claude-text-model"
    assert call["max_tokens"] == 888
    assert call["system"] == "Describe the document."
    assert call["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "page 1: hello"}]}
    ]


def test_the_schema_goes_into_the_output_config() -> None:
    transport, messages = transport_for(Response([Block("text", "{}")]))

    transport.send(TEXT_REQUEST)

    assert messages.calls[0]["output_config"] == {
        "format": {"type": "json_schema", "schema": SCHEMA}
    }


def test_a_follow_up_adds_the_earlier_answer_and_the_problems_as_two_more_turns() -> None:
    transport, messages = transport_for(Response([Block("text", "{}")]))
    request = dataclasses.replace(
        TEXT_REQUEST, follow_up=("not json", "the answer is not valid JSON")
    )

    transport.send(request)

    assert messages.calls[0]["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "page 1: hello"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "not json"}]},
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": "The answer did not pass the check: the answer is not valid JSON. "
                    "Answer again with corrected JSON only.",
                }
            ],
        },
    ]


def test_an_image_request_has_no_system_and_no_output_config() -> None:
    transport, messages = transport_for(Response([Block("text", "page text")]))

    transport.send(REQUEST)

    assert "system" not in messages.calls[0]
    assert "output_config" not in messages.calls[0]


@pytest.mark.parametrize(("code", "error"), [(529, RetryableError), (401, KeyRejectedError)])
def test_text_requests_map_errors_like_image_requests(code: int, error: type[Exception]) -> None:
    transport, _ = transport_for(status_error(code))

    with pytest.raises(error):
        transport.send(TEXT_REQUEST)


def test_a_schema_that_is_not_structured_output_goes_with_the_prompt() -> None:
    transport, messages = transport_for(Response([Block("text", "{}")]))
    request = Request(
        "claude-test-model",
        Prompt("parse_v1", "Parse it."),
        None,
        777,
        "the input",
        {"type": "object", "properties": {"name": {"type": "string"}}},
        structured=False,
    )

    transport.send(request)

    [call] = messages.calls
    assert "output_config" not in call
    assert call["system"].startswith("Parse it.\n\n")
    schema = call["system"][call["system"].index("{") :]
    assert json.loads(schema) == {"type": "object", "properties": {"name": {"type": "string"}}}


def test_a_cut_off_answer_names_the_setting_to_raise() -> None:
    transport, _ = transport_for(Response([Block("text", "half")], "max_tokens"))

    with pytest.raises(ModelError, match="ESGCHECK_MODEL_MAX_TOKENS"):
        transport.send(REQUEST)


SHARED_REQUEST = dataclasses.replace(TEXT_REQUEST, shared="every document")


def test_a_shared_part_follows_the_prompt_and_is_marked_for_the_prompt_cache() -> None:
    transport, messages = transport_for(Response([Block("text", "{}")]))

    transport.send(SHARED_REQUEST)

    assert messages.calls[0]["system"] == [
        {"type": "text", "text": "Describe the document."},
        {"type": "text", "text": "every document", "cache_control": {"type": "ephemeral"}},
    ]


def test_a_schema_sent_as_text_comes_after_the_cached_part() -> None:
    transport, messages = transport_for(Response([Block("text", "{}")]))

    transport.send(dataclasses.replace(SHARED_REQUEST, structured=False))

    prompt, shared, schema = messages.calls[0]["system"]
    assert (prompt["text"], shared["text"]) == ("Describe the document.", "every document")
    assert "cache_control" in shared and "cache_control" not in schema
    assert json.loads(schema["text"][schema["text"].index("{") :]) == SCHEMA


def test_the_prompt_cache_tokens_of_an_answer_are_reported() -> None:
    transport, _ = transport_for(
        Response([Block("text", "{}")], usage=Usage(1000, 500, 100_000, 7))
    )

    assert transport.send(SHARED_REQUEST) == Reply("{}", 1000, 500, 100_000, 7)


LONG = LongAnswer(24000, 600, "high", "ESGCHECK_EVIDENCE_MAX_TOKENS")
LONG_REQUEST = dataclasses.replace(SHARED_REQUEST, max_tokens=24000, long=LONG)


def test_a_long_answer_is_streamed_with_its_own_timeout_and_effort() -> None:
    transport, messages = transport_for(Response([Block("text", "{}")]))

    assert transport.send(LONG_REQUEST).text == "{}"

    assert messages.calls == []
    [call] = messages.streamed
    assert (call["max_tokens"], call["timeout"]) == (24000, 600.0)
    assert call["output_config"] == {
        "effort": "high",
        "format": {"type": "json_schema", "schema": SCHEMA},
    }


def test_a_cut_off_long_answer_names_its_own_setting() -> None:
    transport, _ = transport_for(Response([Block("text", "half")], "max_tokens"))

    with pytest.raises(ModelError, match="ESGCHECK_EVIDENCE_MAX_TOKENS"):
        transport.send(LONG_REQUEST)


def stream_error(kind: str) -> anthropic.APIStatusError:
    """What the SDK raises for an `error` event inside a stream that began with HTTP 200."""
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx2.Response(200, request=request)
    body = {"type": "error", "error": {"type": kind, "message": "x"}}
    return anthropic.APIStatusError("failed", response=response, body=body)


@pytest.mark.parametrize(
    "kind", ["overloaded_error", "api_error", "rate_limit_error", "timeout_error"]
)
def test_a_temporary_error_inside_a_stream_is_retryable(kind: str) -> None:
    transport, _ = transport_for(stream_error(kind))

    with pytest.raises(RetryableError, match=kind):
        transport.send(LONG_REQUEST)


def test_another_error_inside_a_stream_is_a_plain_error() -> None:
    transport, _ = transport_for(stream_error("invalid_request_error"))

    with pytest.raises(ModelError, match="invalid_request_error") as caught:
        transport.send(LONG_REQUEST)

    assert not isinstance(caught.value, RetryableError | KeyRejectedError)


@pytest.mark.parametrize(
    ("stop_reason", "said"),
    [("refusal", "declined to answer"), ("model_context_window_exceeded", "context window")],
)
def test_an_answer_that_cannot_be_used_is_an_error_not_a_second_try(
    stop_reason: str, said: str
) -> None:
    transport, _ = transport_for(Response([Block("text", "")], stop_reason=stop_reason))

    with pytest.raises(ModelError, match=said) as caught:
        transport.send(TEXT_REQUEST)

    assert (caught.value.input_tokens, caught.value.output_tokens) == (1000, 500)
