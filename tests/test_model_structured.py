"""Structured text requests: the main model, a schema, a checked JSON answer."""

import dataclasses
import json
import random
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fakes import ScriptedTransport, Sleeps, capture_logger, model_client

from esgcheck.model.client import (
    JsonAnswer,
    KeyRejectedError,
    ModelClient,
    ModelError,
    Request,
    Transport,
    Unavailable,
)
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Secret, Settings

PROMPT = Prompt("card_p1", "Describe the document.")
SCHEMA: dict[str, object] = {"type": "object", "properties": {"title": {"type": "string"}}}
GOOD = json.dumps({"title": "Annual report"})


def make_client(
    tmp_path: Path,
    transport: Transport | None,
    *,
    key: str | None = "test-key-123",
    **overrides: Any,
) -> tuple[ModelClient, list[str]]:
    logger, handler = capture_logger("test-structured")
    settings = dataclasses.replace(
        Settings(),
        cache_dir=tmp_path / "cache",
        anthropic_api_key=Secret(key) if key else None,
        **overrides,
    )
    return model_client(settings, transport, logger, Sleeps()), handler.lines


def title_check(value: object) -> Sequence[str]:
    if isinstance(value, dict) and isinstance(value.get("title"), str):
        return []
    return ["the answer needs a string field `title`"]


def test_a_text_request_carries_the_main_model_the_prompt_the_input_and_the_schema(
    tmp_path: Path,
) -> None:
    transport = ScriptedTransport([GOOD])
    client, _ = make_client(tmp_path, transport, model_id="text-model", ocr_model_id="scan-model")

    result = client.ask_json(PROMPT, "page 1: hello", SCHEMA, title_check)

    assert result == JsonAnswer({"title": "Annual report"}, from_cache=False)
    [request] = transport.requests
    assert request.model == "text-model"
    assert request.prompt == PROMPT
    assert request.input_text == "page 1: hello"
    assert request.schema == SCHEMA
    assert request.image_png is None


def test_a_text_request_uses_the_answer_limit_from_settings(tmp_path: Path) -> None:
    transport = ScriptedTransport([GOOD])
    client, _ = make_client(tmp_path, transport, model_max_tokens=1234)

    client.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert transport.requests[0].max_tokens == 1234


def test_an_ocr_request_still_has_an_image_and_no_schema(tmp_path: Path) -> None:
    transport = ScriptedTransport(["page text"])
    client, _ = make_client(tmp_path, transport, ocr_model_id="scan-model")

    client.transcribe_image(b"\x89PNG", PROMPT)

    [request] = transport.requests
    assert request.model == "scan-model"
    assert request.image_png == b"\x89PNG"
    assert request.schema is None
    assert request.input_text == ""


def test_no_key_means_unavailable_for_a_text_request(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path, None, key=None)

    result = client.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert isinstance(result, Unavailable)


def test_an_answer_that_is_not_json_is_retried_once_with_the_problem_named(
    tmp_path: Path,
) -> None:
    transport = ScriptedTransport(["sorry, here it is:", GOOD])
    client, _ = make_client(tmp_path, transport)

    result = client.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert result == JsonAnswer({"title": "Annual report"}, from_cache=False)
    first, second = transport.requests
    assert first.follow_up is None
    assert second.follow_up is not None
    previous, problems = second.follow_up
    assert previous == "sorry, here it is:"
    assert "not valid JSON" in problems
    assert second.input_text == first.input_text
    assert client.calls == 2


def test_the_problems_found_by_the_check_are_sent_back(tmp_path: Path) -> None:
    transport = ScriptedTransport(['{"oops": 1}', GOOD])
    client, _ = make_client(tmp_path, transport)

    client.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert transport.requests[1].follow_up == (
        '{"oops": 1}',
        "the answer needs a string field `title`",
    )


def test_an_answer_that_fails_twice_is_unavailable(tmp_path: Path) -> None:
    transport = ScriptedTransport(["no", "no"])
    client, _ = make_client(tmp_path, transport)

    result = client.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert result == Unavailable("the model answer did not pass the check")
    assert len(transport.requests) == 2


def test_a_json_value_of_the_wrong_shape_fails_the_check(tmp_path: Path) -> None:
    transport = ScriptedTransport(["[]", "[]"])
    client, _ = make_client(tmp_path, transport)

    result = client.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert isinstance(result, Unavailable)


def test_an_unavailable_first_answer_is_not_retried_as_a_bad_answer(tmp_path: Path) -> None:
    transport = ScriptedTransport([ModelError("request failed (HTTP 400)")])
    client, _ = make_client(tmp_path, transport)

    result = client.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert result == Unavailable("request failed (HTTP 400)")
    assert len(transport.requests) == 1


def test_an_answer_that_failed_the_check_is_not_cached(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path, ScriptedTransport(["no", "no"]))
    client.ask_json(PROMPT, "x", SCHEMA, title_check)
    transport = ScriptedTransport([GOOD])
    again, _ = make_client(tmp_path, transport)

    result = again.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert result == JsonAnswer({"title": "Annual report"}, from_cache=False)
    assert len(transport.requests) == 1


def test_a_valid_answer_after_a_retry_is_cached(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path, ScriptedTransport(["no", GOOD]))
    client.ask_json(PROMPT, "x", SCHEMA, title_check)
    transport = ScriptedTransport(["must not be asked"])
    again, _ = make_client(tmp_path, transport)

    result = again.ask_json(PROMPT, "x", SCHEMA, title_check)

    assert result == JsonAnswer({"title": "Annual report"}, from_cache=True)
    assert transport.requests == []
    assert again.cached == 1
    assert again.calls == 0


def test_the_same_input_twice_is_served_from_the_cache(tmp_path: Path) -> None:
    transport = ScriptedTransport([GOOD])
    client, _ = make_client(tmp_path, transport)
    client.ask_json(PROMPT, "same text", SCHEMA, title_check)

    result = client.ask_json(PROMPT, "same text", SCHEMA, title_check)

    assert result == JsonAnswer({"title": "Annual report"}, from_cache=True)
    assert len(transport.requests) == 1


def _second_request_is_sent(
    tmp_path: Path,
    *,
    first_prompt: Prompt = PROMPT,
    first_text: str = "text",
    first_schema: dict[str, object] = SCHEMA,
    first_overrides: dict[str, Any] | None = None,
    second_prompt: Prompt = PROMPT,
    second_text: str = "text",
    second_schema: dict[str, object] = SCHEMA,
    second_overrides: dict[str, Any] | None = None,
) -> bool:
    first, _ = make_client(tmp_path, ScriptedTransport([GOOD]), **(first_overrides or {}))
    first.ask_json(first_prompt, first_text, first_schema, title_check)
    transport = ScriptedTransport([GOOD])
    second, _ = make_client(tmp_path, transport, **(second_overrides or {}))
    second.ask_json(second_prompt, second_text, second_schema, title_check)
    return bool(transport.requests)


def test_the_cache_key_changes_with_the_input_text(tmp_path: Path) -> None:
    assert _second_request_is_sent(tmp_path, second_text="text, one value edited")


def test_the_cache_key_changes_with_the_schema(tmp_path: Path) -> None:
    other: dict[str, object] = {
        "type": "object",
        "properties": {"title": {"type": "string"}, "extra": {}},
    }

    assert _second_request_is_sent(tmp_path, second_schema=other)


def test_the_cache_key_ignores_the_order_of_schema_keys(tmp_path: Path) -> None:
    reordered: dict[str, object] = {"properties": {"title": {"type": "string"}}, "type": "object"}

    assert not _second_request_is_sent(tmp_path, second_schema=reordered)


def test_the_cache_key_changes_with_the_prompt_version_and_text(tmp_path: Path) -> None:
    assert _second_request_is_sent(tmp_path, second_prompt=Prompt("card_p2", PROMPT.text))
    assert _second_request_is_sent(tmp_path, second_prompt=Prompt(PROMPT.version, "Other text."))


def test_the_cache_key_changes_with_the_model(tmp_path: Path) -> None:
    assert _second_request_is_sent(
        tmp_path, first_overrides={"model_id": "m1"}, second_overrides={"model_id": "m2"}
    )


def test_a_scan_model_change_does_not_change_the_text_key(tmp_path: Path) -> None:
    assert not _second_request_is_sent(
        tmp_path, first_overrides={"ocr_model_id": "s1"}, second_overrides={"ocr_model_id": "s2"}
    )


def test_a_cached_answer_that_no_longer_passes_the_check_is_asked_again(tmp_path: Path) -> None:
    first, _ = make_client(tmp_path, ScriptedTransport([GOOD]))
    first.ask_json(PROMPT, "x", SCHEMA, title_check)
    transport = ScriptedTransport([json.dumps({"title": "Asked again", "year": 2025})])
    second, _ = make_client(tmp_path, transport)

    def stricter(value: object) -> Sequence[str]:
        return [] if isinstance(value, dict) and "year" in value else ["needs `year`"]

    result = second.ask_json(PROMPT, "x", SCHEMA, stricter)

    assert result == JsonAnswer({"title": "Asked again", "year": 2025}, from_cache=False)
    assert len(transport.requests) == 1


def test_a_text_key_never_equals_an_image_key_of_the_same_bytes() -> None:
    from esgcheck.model.cache import DiskCache

    image_key = DiskCache.key("m", "v", "prompt", b"same")
    text_key = DiskCache.key("m", "v", "prompt", b"same", schema=b"{}")

    assert image_key != text_key


@dataclass
class ConcurrencyTransport:
    """Answers every request after a pause and records how many were open at once."""

    pause: float = 0.03
    barrier: threading.Barrier | None = None  # makes two requests wait for each other
    open_now: int = 0
    most_open: int = 0
    sent: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def send(self, request: Request) -> str:
        with self.lock:
            self.open_now += 1
            self.sent += 1
            self.most_open = max(self.most_open, self.open_now)
        if self.barrier is not None:
            self.barrier.wait(timeout=5)
        time.sleep(self.pause)
        with self.lock:
            self.open_now -= 1
        return json.dumps({"title": request.input_text})


def test_parallel_requests_never_exceed_the_limit_and_use_it(tmp_path: Path) -> None:
    transport = ConcurrencyTransport(barrier=threading.Barrier(2))
    client, _ = make_client(tmp_path, transport, max_parallel_requests=2)

    client.map_parallel(
        lambda text: client.ask_json(PROMPT, text, SCHEMA, title_check),
        [f"doc {number}" for number in range(6)],
    )

    assert transport.most_open == 2
    assert transport.sent == 6


def test_results_come_back_in_input_order_whatever_the_answer_order(tmp_path: Path) -> None:
    class Shuffled:
        def send(self, request: Request) -> str:
            time.sleep(random.random() * 0.03)
            return json.dumps({"title": request.input_text})

    client, _ = make_client(tmp_path, Shuffled(), max_parallel_requests=4)
    texts = [f"doc {number}" for number in range(12)]

    results = client.map_parallel(
        lambda text: client.ask_json(PROMPT, text, SCHEMA, title_check), texts
    )

    assert results == [JsonAnswer({"title": text}, from_cache=False) for text in texts]


def test_counters_are_exact_under_parallel_use(tmp_path: Path) -> None:
    transport = ConcurrencyTransport(pause=0)
    client, _ = make_client(tmp_path, transport, max_parallel_requests=8)
    texts = [f"doc {number}" for number in range(200)]
    previous = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        client.map_parallel(lambda text: client.ask_json(PROMPT, text, SCHEMA, title_check), texts)
        client.map_parallel(lambda text: client.ask_json(PROMPT, text, SCHEMA, title_check), texts)
    finally:
        sys.setswitchinterval(previous)

    assert client.calls == 200
    assert client.cached == 200


def test_a_rejected_key_stops_the_remaining_text_requests(tmp_path: Path) -> None:
    transport = ScriptedTransport([KeyRejectedError("HTTP 401")])
    client, _ = make_client(tmp_path, transport, max_parallel_requests=1)

    results = client.map_parallel(
        lambda text: client.ask_json(PROMPT, text, SCHEMA, title_check), ["a", "b", "c"]
    )

    assert len(transport.requests) == 1
    assert results == [Unavailable("the Anthropic API key was rejected")] * 3


def test_nothing_to_run_gives_an_empty_list(tmp_path: Path) -> None:
    client, _ = make_client(tmp_path, ScriptedTransport([GOOD]))

    assert client.map_parallel(lambda text: text, []) == []


def test_a_check_that_raises_makes_the_answer_unavailable_and_does_not_stop_the_run(
    tmp_path: Path,
) -> None:
    transport = ScriptedTransport([GOOD])
    client, _ = make_client(tmp_path, transport)

    def broken(value: object) -> Sequence[str]:
        raise RuntimeError("bug in the check")

    results = client.map_parallel(
        lambda text: client.ask_json(PROMPT, text, SCHEMA, broken), ["a", "b"]
    )

    assert results == [Unavailable("the model answer did not pass the check")] * 2
