"""The Jev client over a fake transport: what is sent, cached, retried, split and counted."""

import math
from collections.abc import Callable
from pathlib import Path

import pytest
from evidence_fakes import rows
from fakes import Sleeps, capture_logger
from jev_fakes import FakeJev, jev_client

from esgcheck.documents import REQUEST_LIMIT, Document
from esgcheck.jev import build_jev
from esgcheck.jev.client import JevAnswer, JevClient, JevReply, JevRequest
from esgcheck.model.budget import Budget
from esgcheck.model.client import (
    KeyRejectedError,
    ModelError,
    RetryableError,
    Unavailable,
)
from esgcheck.settings import Secret, Settings

WATER = rows("a_water.csv", "Water reused;310;m3", "Water used;900;m3")
QUESTION = "Does this document report reused water for 2022?"
OTHER = "Does this document report sorted waste for 2022?"


def answering(probability: float, tokens: int = 10) -> Callable[[JevRequest], JevReply]:
    return lambda request: JevReply({name: probability for name in request.questions}, tokens)


LIKELY = answering(0.9)


class Setup:
    def __init__(
        self,
        tmp_path: Path,
        respond: Callable[[JevRequest], JevReply | Exception] = LIKELY,
        key: bool = True,
        budget: Budget | None = None,
        **settings: object,
    ) -> None:
        self.settings = Settings(cache_dir=tmp_path, **settings)  # type: ignore[arg-type]
        self.logger, self.log = capture_logger(f"jev-{tmp_path.name}")
        self.transport = FakeJev(respond)
        self.sleeps = Sleeps()
        self.budget = budget or Budget(self.settings, self.logger)
        self.client: JevClient = jev_client(
            self.settings,
            self.transport if key else None,
            self.logger,
            self.budget,
            self.sleeps,
        )

    def ask(self, document: Document = WATER, *questions: str) -> JevAnswer | Unavailable:
        return self.client.ask(document, questions or (QUESTION,))


def probabilities(result: JevAnswer | Unavailable) -> list[float]:
    assert isinstance(result, JevAnswer)
    return list(result.probabilities.values())


def test_the_request_holds_the_pinned_version_the_rows_and_the_question(tmp_path: Path) -> None:
    setup = Setup(tmp_path)

    result = setup.ask()

    [request] = setup.transport.requests
    assert request.model == "jev-1.14.0"
    assert request.state == "[row 1] Water reused;310;m3\n[row 2] Water used;900;m3"
    assert list(request.questions.values()) == [QUESTION]
    assert result == JevAnswer({QUESTION: 0.9})


@pytest.mark.parametrize(
    "given",
    [{}, {"q1": 1.7}, {"q1": -0.1}, {"q1": math.nan}, {"q1": True}, {"q1": "0.9"}],
)
def test_a_malformed_answer_leaves_the_document_unchecked(
    tmp_path: Path, given: dict[str, float]
) -> None:
    setup = Setup(tmp_path, lambda request: JevReply(given, 10))

    assert isinstance(setup.ask(), Unavailable)
    assert isinstance(setup.ask(), Unavailable)
    assert len(setup.transport.requests) == 2  # a bad answer is not kept


def test_a_long_document_is_split_between_rows_and_any_part_can_say_yes(tmp_path: Path) -> None:
    long = rows("a.csv", *[f"{number:03d} " + "x" * 196 for number in range(10)])
    answers = iter([0.1, 0.8, 0.2])
    setup = Setup(
        tmp_path,
        lambda request: JevReply({name: next(answers) for name in request.questions}, 10),
        jev_max_state_chars=1000,
    )

    result = setup.ask(long)

    states = [request.state for request in setup.transport.requests]
    assert len(states) == 3 and all(len(state) <= 1000 for state in states)
    assert "\n".join(states).splitlines() == [f"[{u.address}] {u.text}" for u in long.units]
    assert probabilities(result) == [0.8]


def test_a_row_longer_than_the_limit_is_sent_alone_and_whole(tmp_path: Path) -> None:
    setup = Setup(tmp_path, jev_max_state_chars=50)
    long = rows("a.csv", "short", "y" * 200, "short too")

    setup.ask(long)

    assert [len(request.state.splitlines()) for request in setup.transport.requests] == [1, 1, 1]


def test_many_questions_go_in_several_requests_within_the_limit(tmp_path: Path) -> None:
    questions = [f"Question {number}: " + "z" * 80 for number in range(5)]
    setup = Setup(tmp_path, jev_max_request_chars=300)

    result = setup.client.ask(WATER, questions)

    sizes = [
        len(request.state) + sum(map(len, request.questions.values()))
        for request in setup.transport.requests
    ]
    assert len(sizes) == 3 and max(sizes) <= 300
    assert isinstance(result, JevAnswer) and set(result.probabilities) == set(questions)


def test_a_question_asked_before_is_not_sent_again(tmp_path: Path) -> None:
    setup = Setup(tmp_path)
    setup.ask()

    again = setup.ask(rows("renamed.csv", "Water reused;310;m3", "Water used;900;m3"))
    both = setup.ask(WATER, QUESTION, OTHER)

    assert probabilities(again) == [0.9] and probabilities(both) == [0.9, 0.9]
    assert [list(r.questions.values()) for r in setup.transport.requests] == [[QUESTION], [OTHER]]
    assert (setup.client.calls, setup.client.cached) == (2, 2)


def test_an_overloaded_service_is_asked_again(tmp_path: Path) -> None:
    replies: list[JevReply | Exception] = [RetryableError("HTTP 529"), JevReply({"q1": 0.4}, 10)]
    script = iter(replies)
    setup = Setup(tmp_path, lambda request: next(script))

    assert probabilities(setup.ask()) == [0.4]
    assert len(setup.transport.requests) == 2 and setup.sleeps.waits == [1.0]


def test_after_the_last_retry_the_document_is_unchecked(tmp_path: Path) -> None:
    setup = Setup(tmp_path, lambda request: RetryableError("HTTP 503"), model_max_retries=2)

    result = setup.ask()

    assert result == Unavailable("Jev did not answer after 3 attempts (HTTP 503)")
    assert len(setup.transport.requests) == 3


@pytest.mark.parametrize("error", [ModelError("request failed (HTTP 422)"), ValueError("x")])
def test_another_failure_leaves_the_document_unchecked(tmp_path: Path, error: Exception) -> None:
    setup = Setup(tmp_path, lambda request: error)

    assert isinstance(setup.ask(), Unavailable)
    assert len(setup.transport.requests) == 1


def test_a_rejected_key_stops_further_requests_and_is_not_logged(tmp_path: Path) -> None:
    settings = Settings(cache_dir=tmp_path, typesafe_api_key=Secret("ts-invented-4711"))
    logger, log = capture_logger("jev-rejected")
    transport = FakeJev(lambda request: KeyRejectedError("HTTP 401"))
    client = build_jev(settings, logger, transport=transport)

    results = [client.ask(rows(f"{n}.csv", f"row {n}"), [QUESTION]) for n in range(3)]

    assert all(result == Unavailable("the TypeSafe API key was rejected") for result in results)
    assert len(transport.requests) == 1
    assert sum("rejected" in line for line in log.lines) == 1
    assert not any("ts-invented-4711" in line for line in log.lines)


def test_the_built_client_keeps_its_answers_under_jev(tmp_path: Path) -> None:
    settings = Settings(cache_dir=tmp_path, typesafe_api_key=Secret("ts-invented-4711"))
    logger, _ = capture_logger("jev-built")
    transport = FakeJev()

    build_jev(settings, logger, transport=transport).ask(WATER, [QUESTION])

    assert len(transport.requests) == 1
    assert len(list((tmp_path / "jev").glob("*.json"))) == 1


def test_without_a_key_no_transport_is_used(tmp_path: Path) -> None:
    logger, _ = capture_logger("jev-no-key")
    transport = FakeJev()

    client = build_jev(Settings(cache_dir=tmp_path), logger, transport=transport)

    assert client.ask(WATER, [QUESTION]) == Unavailable("no TypeSafe API key")
    assert transport.requests == [] and client.has_key is False


@pytest.mark.parametrize("pasted", ["ts invented", "ts-\u201cinvented\u201d", "   "])
def test_a_key_the_sdk_cannot_use_leaves_the_run_without_jev(tmp_path: Path, pasted: str) -> None:
    settings = Settings(cache_dir=tmp_path, typesafe_api_key=Secret(pasted))
    logger, log = capture_logger(f"jev-bad-key-{len(pasted)}")

    client = build_jev(settings, logger)

    assert client.ask(WATER, [QUESTION]) == Unavailable("the TypeSafe API key cannot be used")
    [line] = log.lines
    assert line.startswith("warning:") and "invented" not in line


@pytest.mark.parametrize("limits", [{"jev_max_state_chars": 30}, {"jev_max_request_chars": 80}])
def test_a_later_failure_leaves_the_whole_document_unchecked(
    tmp_path: Path, limits: dict[str, int]
) -> None:
    replies: list[JevReply | Exception] = [
        JevReply({"q1": 0.9, "q2": 0.9}, 10),
        ModelError("request failed (HTTP 422)"),
    ]
    script = iter(replies)
    setup = Setup(tmp_path, lambda request: next(script), **limits)  # type: ignore[arg-type]

    result = setup.client.ask(WATER, [QUESTION, OTHER])

    assert result == Unavailable("request failed (HTTP 422)")


def test_a_request_limit_below_the_part_limit_still_holds(tmp_path: Path) -> None:
    long = rows("a.csv", *["x" * 90 for _ in range(6)])
    setup = Setup(tmp_path, jev_max_request_chars=300)

    setup.client.ask(long, [QUESTION, OTHER])

    sizes = [
        len(request.state) + sum(map(len, request.questions.values()))
        for request in setup.transport.requests
    ]
    assert max(sizes) <= 300


def test_without_a_key_nothing_is_sent(tmp_path: Path) -> None:
    setup = Setup(tmp_path, key=False)

    assert setup.ask() == Unavailable("no TypeSafe API key")
    assert setup.transport.requests == [] and setup.client.has_key is False


def test_with_a_request_limit_of_zero_nothing_is_sent(tmp_path: Path) -> None:
    setup = Setup(tmp_path, max_model_requests=0)

    assert setup.ask() == Unavailable(REQUEST_LIMIT)
    assert setup.transport.requests == []


def test_jev_input_is_priced_and_shown_under_jev(tmp_path: Path) -> None:
    setup = Setup(tmp_path, answering(0.2, tokens=100_000))

    setup.ask()

    spend = setup.budget.by_prompt()["jev"]
    assert (spend.requests, spend.input_tokens) == (1, 100_000)
    assert f"{spend}".endswith("cost about $0.0042")


def test_jev_requests_count_against_the_limit_of_the_run(tmp_path: Path) -> None:
    setup = Setup(tmp_path, max_model_requests=1)

    setup.ask()

    assert setup.budget.admit("evidence") == REQUEST_LIMIT


def test_a_document_without_text_is_not_called_checked(tmp_path: Path) -> None:
    setup = Setup(tmp_path)

    assert isinstance(setup.ask(rows("empty.csv")), Unavailable)
    assert setup.transport.requests == []
