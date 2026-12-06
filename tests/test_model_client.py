import dataclasses
from pathlib import Path

import pytest
from fakes import ScriptedTransport, Sleeps, capture_logger, model_client

from esgcheck.model.cache import DiskCache
from esgcheck.model.client import (
    Answer,
    KeyRejectedError,
    ModelClient,
    ModelError,
    RetryableError,
    Unavailable,
)
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Secret, Settings

PROMPT = Prompt("p1", "Transcribe this page.")
PNG = b"\x89PNG fake page one"


def make_client(
    tmp_path: Path,
    transport: ScriptedTransport | None,
    *,
    key: str | None = "test-key-123",
    sleeps: Sleeps | None = None,
    **overrides: object,
) -> tuple[ModelClient, Sleeps, list[str]]:
    logger, handler = capture_logger("test-model")
    settings = dataclasses.replace(
        Settings(),
        cache_dir=tmp_path / "cache",
        anthropic_api_key=Secret(key) if key else None,
        **overrides,  # type: ignore[arg-type]
    )
    sleep = sleeps or Sleeps()
    return model_client(settings, transport, logger, sleep), sleep, handler.lines


def test_the_request_carries_the_ocr_model_id_from_settings_and_the_prompt(tmp_path: Path) -> None:
    transport = ScriptedTransport(["page text"])
    client, _, _ = make_client(tmp_path, transport, ocr_model_id="claude-test-model")

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Answer("page text", from_cache=False)
    [request] = transport.requests
    assert request.model == "claude-test-model"
    assert request.prompt == PROMPT
    assert request.image_png == PNG


def test_limits_come_from_settings(tmp_path: Path) -> None:
    transport = ScriptedTransport(["x"])
    client, _, _ = make_client(tmp_path, transport, model_max_tokens=1234)

    client.transcribe_image(PNG, PROMPT)

    assert transport.requests[0].max_tokens == 1234


def test_the_request_record_in_the_log_names_the_model_and_the_prompt_version(
    tmp_path: Path,
) -> None:
    client, _, lines = make_client(tmp_path, ScriptedTransport(["x"]))

    client.transcribe_image(PNG, PROMPT)

    assert any("model request" in line and "prompt p1" in line for line in lines)


def test_the_second_identical_request_is_served_from_the_cache(tmp_path: Path) -> None:
    transport = ScriptedTransport(["page text"])
    client, _, _ = make_client(tmp_path, transport)

    first = client.transcribe_image(PNG, PROMPT)
    second = client.transcribe_image(PNG, PROMPT)

    assert first == Answer("page text", from_cache=False)
    assert second == Answer("page text", from_cache=True)
    assert len(transport.requests) == 1
    assert (client.calls, client.cached) == (1, 1)


def test_a_new_run_with_the_same_cache_folder_makes_no_call(tmp_path: Path) -> None:
    first_transport = ScriptedTransport(["page text"])
    make_client(tmp_path, first_transport)[0].transcribe_image(PNG, PROMPT)
    second_transport = ScriptedTransport(["other text"])
    client, _, _ = make_client(tmp_path, second_transport)

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Answer("page text", from_cache=True)
    assert second_transport.requests == []


def test_a_different_model_id_misses_the_cache(tmp_path: Path) -> None:
    make_client(tmp_path, ScriptedTransport(["one"]), ocr_model_id="m1")[0].transcribe_image(
        PNG, PROMPT
    )
    transport = ScriptedTransport(["two"])
    client, _, _ = make_client(tmp_path, transport, ocr_model_id="m2")

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Answer("two", from_cache=False)
    assert len(transport.requests) == 1


def test_a_different_prompt_text_or_version_misses_the_cache(tmp_path: Path) -> None:
    make_client(tmp_path, ScriptedTransport(["one"]))[0].transcribe_image(PNG, PROMPT)
    for prompt in (Prompt("p1", "An edited prompt."), Prompt("p2", PROMPT.text)):
        transport = ScriptedTransport(["new"])
        client, _, _ = make_client(tmp_path, transport)

        assert client.transcribe_image(PNG, prompt) == Answer("new", from_cache=False)


def test_different_image_bytes_miss_the_cache(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path, ScriptedTransport(["a", "b"]))

    assert client.transcribe_image(b"one", PROMPT) == Answer("a", from_cache=False)
    assert client.transcribe_image(b"two", PROMPT) == Answer("b", from_cache=False)


def test_a_damaged_cache_entry_is_replaced_with_a_warning(tmp_path: Path) -> None:
    make_client(tmp_path, ScriptedTransport(["old"]))[0].transcribe_image(PNG, PROMPT)
    [entry] = (tmp_path / "cache" / "model").glob("*.json")
    entry.write_text("{broken", encoding="utf-8")
    transport = ScriptedTransport(["fresh"])
    client, _, lines = make_client(tmp_path, transport)

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Answer("fresh", from_cache=False)
    assert any(line.startswith("warning:") and "cache" in line for line in lines)
    assert "fresh" in entry.read_text(encoding="utf-8")


@pytest.mark.parametrize("content", ['{"model": "m"}', "[]", '{"text": 5}', ""])
def test_a_cache_entry_without_usable_text_is_a_miss(tmp_path: Path, content: str) -> None:
    make_client(tmp_path, ScriptedTransport(["old"]))[0].transcribe_image(PNG, PROMPT)
    [entry] = (tmp_path / "cache" / "model").glob("*.json")
    entry.write_text(content, encoding="utf-8")
    client, _, _ = make_client(tmp_path, ScriptedTransport(["fresh"]))

    assert client.transcribe_image(PNG, PROMPT) == Answer("fresh", from_cache=False)


def test_file_names_do_not_matter_only_bytes(tmp_path: Path) -> None:
    transport = ScriptedTransport(["page text"])
    client, _, _ = make_client(tmp_path, transport)
    (tmp_path / "a.png").write_bytes(PNG)
    (tmp_path / "b.png").write_bytes(PNG)

    client.transcribe_image((tmp_path / "a.png").read_bytes(), PROMPT)
    result = client.transcribe_image((tmp_path / "b.png").read_bytes(), PROMPT)

    assert result == Answer("page text", from_cache=True)


def test_an_error_is_not_cached_and_the_next_run_calls_again(tmp_path: Path) -> None:
    failing = ScriptedTransport([ModelError("request failed (HTTP 400)")])
    first = make_client(tmp_path, failing)[0].transcribe_image(PNG, PROMPT)
    transport = ScriptedTransport(["good"])
    client, _, _ = make_client(tmp_path, transport)

    second = client.transcribe_image(PNG, PROMPT)

    assert isinstance(first, Unavailable)
    assert second == Answer("good", from_cache=False)
    assert len(transport.requests) == 1


@pytest.mark.parametrize("empty", ["", "   ", "\n\n"])
def test_an_empty_answer_is_unavailable_and_not_cached(tmp_path: Path, empty: str) -> None:
    client, _, _ = make_client(tmp_path, ScriptedTransport([empty]))

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Unavailable("the model gave an empty answer")
    assert list((tmp_path / "cache").rglob("*.json")) == []


def test_one_overload_then_success(tmp_path: Path) -> None:
    transport = ScriptedTransport([RetryableError("overloaded (HTTP 529)"), "page text"])
    client, sleeps, _ = make_client(tmp_path, transport)

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Answer("page text", from_cache=False)
    assert len(transport.requests) == 2
    assert len(sleeps.waits) == 1
    assert client.calls == 2


def test_waits_double_between_retries(tmp_path: Path) -> None:
    transport = ScriptedTransport(
        [RetryableError("x"), RetryableError("x"), RetryableError("x"), "ok"]
    )
    client, sleeps, _ = make_client(tmp_path, transport, model_max_retries=3)

    client.transcribe_image(PNG, PROMPT)

    assert sleeps.waits == [1, 2, 4]


def test_waits_are_capped_at_thirty_seconds(tmp_path: Path) -> None:
    transport = ScriptedTransport([RetryableError("x")])
    client, sleeps, _ = make_client(tmp_path, transport, model_max_retries=7)

    client.transcribe_image(PNG, PROMPT)

    assert sleeps.waits == [1, 2, 4, 8, 16, 30, 30]


def test_retries_stop_after_the_configured_number(tmp_path: Path) -> None:
    transport = ScriptedTransport([RetryableError("rate limited (HTTP 429)")])
    client, _, _ = make_client(tmp_path, transport, model_max_retries=2)

    result = client.transcribe_image(PNG, PROMPT)

    assert isinstance(result, Unavailable)
    assert "3 attempts" in result.reason
    assert len(transport.requests) == 3


def test_zero_retries_means_one_attempt(tmp_path: Path) -> None:
    transport = ScriptedTransport([RetryableError("x"), "never reached"])
    client, sleeps, _ = make_client(tmp_path, transport, model_max_retries=0)

    result = client.transcribe_image(PNG, PROMPT)

    assert isinstance(result, Unavailable)
    assert len(transport.requests) == 1
    assert sleeps.waits == []


def test_a_rejected_key_is_not_retried(tmp_path: Path) -> None:
    transport = ScriptedTransport([KeyRejectedError("HTTP 401"), "never reached"])
    client, sleeps, _ = make_client(tmp_path, transport)

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Unavailable("the Anthropic API key was rejected")
    assert len(transport.requests) == 1
    assert sleeps.waits == []


def test_after_a_rejected_key_later_requests_are_not_sent(tmp_path: Path) -> None:
    transport = ScriptedTransport([KeyRejectedError("HTTP 401"), "never reached"])
    client, _, _ = make_client(tmp_path, transport)

    client.transcribe_image(b"one", PROMPT)
    second = client.transcribe_image(b"two", PROMPT)

    assert second == Unavailable("the Anthropic API key was rejected")
    assert len(transport.requests) == 1


def test_another_error_is_not_retried_and_names_the_cause(tmp_path: Path) -> None:
    transport = ScriptedTransport([ModelError("request failed (HTTP 400)"), "never reached"])
    client, sleeps, _ = make_client(tmp_path, transport)

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Unavailable("request failed (HTTP 400)")
    assert len(transport.requests) == 1
    assert sleeps.waits == []


def test_a_surprise_exception_from_the_transport_is_unavailable_not_a_crash(
    tmp_path: Path,
) -> None:
    client, _, _ = make_client(tmp_path, ScriptedTransport([ValueError("odd")]))

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Unavailable("unexpected error (ValueError)")


def test_no_transport_means_unavailable(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path, None, key=None)

    assert client.transcribe_image(PNG, PROMPT) == Unavailable("no Anthropic API key")


def test_the_key_is_not_in_the_cache_or_the_log(tmp_path: Path) -> None:
    client, _, lines = make_client(
        tmp_path,
        ScriptedTransport([RetryableError("overloaded"), "page text"]),
        key="secret-value-3",
    )

    client.transcribe_image(PNG, PROMPT)

    for path in (tmp_path / "cache").rglob("*"):
        if path.is_file():
            assert "secret-value-3" not in path.read_text(encoding="utf-8")
    assert all("secret-value-3" not in line for line in lines)


def test_counts_after_a_cached_run(tmp_path: Path) -> None:
    transport = ScriptedTransport(["a", "b"])
    make_client(tmp_path, transport)[0].transcribe_image(b"one", PROMPT)
    first, _, _ = make_client(tmp_path, ScriptedTransport(["b"]))
    first.transcribe_image(b"one", PROMPT)
    first.transcribe_image(b"two", PROMPT)

    assert (first.calls, first.cached) == (1, 1)


def test_a_deeply_nested_cache_entry_is_a_damaged_entry_not_a_crash(tmp_path: Path) -> None:
    make_client(tmp_path, ScriptedTransport(["old"]))[0].transcribe_image(PNG, PROMPT)
    [entry] = (tmp_path / "cache" / "model").glob("*.json")
    entry.write_text("[" * 100_000, encoding="utf-8")
    client, _, lines = make_client(tmp_path, ScriptedTransport(["fresh"]))

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Answer("fresh", from_cache=False)
    assert any(line.startswith("warning:") and "damaged" in line for line in lines)


def test_moving_bytes_between_the_parts_of_the_key_changes_the_key() -> None:
    key = DiskCache.key
    assert key("m", "v", "ab", b"c") != key("m", "v", "a", b"bc")
    assert key("m", "v", "a\x00b", b"c") != key("m", "v", "a", b"b\x00c")
    assert key("m", "v1", "x", b"") != key("m", "v", "1x", b"")


def test_an_answer_that_is_not_text_is_unavailable_not_a_crash(tmp_path: Path) -> None:
    client, _, _ = make_client(tmp_path, ScriptedTransport([None]))  # type: ignore[list-item]

    assert client.transcribe_image(PNG, PROMPT) == Unavailable("the model gave an empty answer")


def test_the_reason_after_the_last_retry_names_the_last_cause(tmp_path: Path) -> None:
    transport = ScriptedTransport([RetryableError("HTTP 529")])
    client, _, _ = make_client(tmp_path, transport, model_max_retries=1)

    result = client.transcribe_image(PNG, PROMPT)

    assert result == Unavailable("the model did not answer after 2 attempts (HTTP 529)")


def test_the_general_model_id_does_not_change_the_transcription_model(tmp_path: Path) -> None:
    transport = ScriptedTransport(["x"])
    client, _, _ = make_client(
        tmp_path, transport, model_id="other-model", ocr_model_id="scan-model"
    )

    client.transcribe_image(PNG, PROMPT)

    assert transport.requests[0].model == "scan-model"
