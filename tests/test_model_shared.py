"""Requests that repeat one long first part: its cache key and the order they are sent in."""

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fakes import capture_logger, model_client

from esgcheck.model.client import (
    JsonAnswer,
    LongAnswer,
    ModelClient,
    ModelError,
    Request,
    Unavailable,
)
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Settings

PROMPT = Prompt("p1", "Find the facts.")
SCHEMA: dict[str, object] = {"type": "object"}


def accept(value: object) -> list[str]:
    return []


@dataclass
class Watching:
    """Records each request and how many others were open when it was sent and answered."""

    failing: tuple[str, ...] = ()
    cut_off: tuple[str, ...] = ()  # billed answers that are thrown away
    requests: list[Request] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def send(self, request: Request) -> str:
        with self._lock:
            self.requests.append(request)
            self.events.append(f"sent {request.input_text}")
        time.sleep(0.05)  # long enough for a request sent at the same time to show up
        with self._lock:
            self.events.append(f"answered {request.input_text}")
        if request.input_text in self.failing:
            raise ModelError("request failed (HTTP 413)")
        if request.input_text in self.cut_off:
            raise ModelError("the answer was cut off", 1000, 24000)
        return "{}"


def client_for(tmp_path: Path, transport: Watching) -> ModelClient:
    settings = Settings(cache_dir=tmp_path, max_parallel_requests=4)
    logger, _ = capture_logger(f"shared-{tmp_path.name}")
    return model_client(settings, transport, logger)


def ask(client: ModelClient, shared: str, *texts: str) -> list[object]:
    return list(client.ask_json_shared(PROMPT, shared, [(text, accept) for text in texts], SCHEMA))


def test_the_first_request_goes_alone(tmp_path: Path) -> None:
    transport = Watching()

    results = ask(client_for(tmp_path, transport), "all documents", "a", "b", "c")

    assert results == [JsonAnswer({}, from_cache=False)] * 3
    assert transport.events[:2] == ["sent a", "answered a"]
    assert sorted(transport.events[2:4]) == ["sent b", "sent c"]  # then the others together
    assert [request.shared for request in transport.requests] == ["all documents"] * 3


def test_a_failed_first_request_does_not_let_the_others_go_together(tmp_path: Path) -> None:
    transport = Watching(failing=("a",))

    results = ask(client_for(tmp_path, transport), "all documents", "a", "b", "c")

    assert results[0] == Unavailable("request failed (HTTP 413)")
    assert transport.events == [
        f"{verb} {text}" for text in ("a", "b", "c") for verb in ("sent", "answered")
    ]


def test_after_a_cached_first_answer_the_next_request_goes_alone(tmp_path: Path) -> None:
    ask(client_for(tmp_path, Watching()), "all documents", "a")
    transport = Watching()

    results = ask(client_for(tmp_path, transport), "all documents", "a", "b", "c")

    assert results[0] == JsonAnswer({}, from_cache=True)
    assert transport.events == ["sent b", "answered b", "sent c", "answered c"]


def test_a_changed_shared_part_misses_the_disk_cache(tmp_path: Path) -> None:
    ask(client_for(tmp_path, Watching()), "all documents", "a")
    transport = Watching()

    results = ask(client_for(tmp_path, transport), "all documentz", "a")

    assert results == [JsonAnswer({}, from_cache=False)]
    assert len(transport.requests) == 1


def test_a_long_answer_request_carries_its_limits(tmp_path: Path) -> None:
    transport = Watching()
    client = client_for(tmp_path, transport)
    long = LongAnswer.for_evidence(Settings(evidence_max_tokens=999, evidence_effort="low"))

    client.ask_json_shared(PROMPT, "all documents", [("a", accept)], SCHEMA, long=long)

    [request] = transport.requests
    assert (request.max_tokens, request.long) == (
        999,
        LongAnswer(999, 600, "low", "ESGCHECK_EVIDENCE_MAX_TOKENS"),
    )


def test_the_effort_is_not_part_of_the_cache_key(tmp_path: Path) -> None:
    # openspec/specs/model-calls: the key is the model, prompt, schema and input, nothing else
    transport = Watching()
    client = client_for(tmp_path, transport)
    for effort in ("high", "low"):
        long = LongAnswer.for_evidence(Settings(evidence_effort=effort))
        client.ask_json(PROMPT, "a", SCHEMA, accept, long=long)

    assert len(transport.requests) == 1


def test_a_billed_answer_that_failed_still_lets_the_others_go_together(tmp_path: Path) -> None:
    transport = Watching(cut_off=("a",))

    results = ask(client_for(tmp_path, transport), "all documents", "a", "b", "c")

    assert results[0] == Unavailable("the answer was cut off")
    assert transport.events[:2] == ["sent a", "answered a"]
    assert sorted(transport.events[2:4]) == ["sent b", "sent c"]


@dataclass
class Refusing(Watching):
    """Answers 400: to every structured request, or to everything about the text `a`."""

    always: bool = False

    def send(self, request: Request) -> str:
        answered = super().send(request)
        if request.input_text == "a" and (self.always or request.structured):
            raise ModelError("request failed (HTTP 400)")
        return answered


@pytest.mark.parametrize(("always", "rest_structured"), [(False, False), (True, True)])
def test_the_schema_goes_as_text_only_when_that_helps(
    tmp_path: Path, always: bool, rest_structured: bool
) -> None:
    transport = Refusing(always=always)

    ask(client_for(tmp_path, transport), "all documents", "a", "b")

    assert [(r.input_text, r.structured) for r in transport.requests] == [
        ("a", True),
        ("a", False),
        ("b", rest_structured),
    ]
