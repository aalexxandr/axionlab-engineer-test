"""What a run's model requests cost, and the limits that stop them."""

from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fakes import LogCapture, capture_logger, model_client

from esgcheck.documents import COST_LIMIT, REQUEST_LIMIT
from esgcheck.model.client import (
    JsonAnswer,
    ModelClient,
    ModelError,
    Reply,
    Request,
    RetryableError,
    Unavailable,
)
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Settings

PROMPT = Prompt("p1", "Name the title.")
SCHEMA: dict[str, object] = {"type": "object"}
CARD = Reply('{"title": "x"}', 1000, 500)  # costs 0.002 + 0.005 at the default prices


def accept(value: object) -> list[str]:
    return []


@dataclass
class BilledTransport:
    """Answers each request with the next scripted item; the last one is repeated."""

    script: list[Reply | Exception]
    requests: list[Request] = field(default_factory=list)

    def send(self, request: Request) -> Reply:
        self.requests.append(request)
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item


def client_for(
    tmp_path: Path, script: list[Reply | Exception], **overrides: object
) -> tuple[ModelClient, BilledTransport, LogCapture]:
    settings = Settings(cache_dir=tmp_path, **overrides)  # type: ignore[arg-type]
    transport = BilledTransport(script)
    logger, log = capture_logger(f"spend-{tmp_path.name}")
    return model_client(settings, transport, logger), transport, log


def test_a_text_answer_is_counted_priced_and_logged(tmp_path: Path) -> None:
    client, _, log = client_for(tmp_path, [CARD])

    client.ask_json(PROMPT, "doc", SCHEMA, accept)

    assert (client.spend.requests, client.spend.input_tokens, client.spend.output_tokens) == (
        1,
        1000,
        500,
    )
    assert client.spend.cost_usd == pytest.approx(0.007)
    assert "info: model answer: prompt p1, input tokens 1000, output tokens 500, about $0.0070" in (
        log.lines
    )


def test_a_scan_answer_is_priced_with_the_scan_model_prices(tmp_path: Path) -> None:
    client, _, log = client_for(tmp_path, [Reply("page text", 10000, 2000)])

    client.transcribe_image(b"png", PROMPT)

    assert client.spend.cost_usd == pytest.approx(0.002)
    assert any(line.endswith("about $0.0020") for line in log.lines)


def test_a_changed_price_changes_the_cost(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [CARD], model_output_usd_per_mtok=20.0)

    client.ask_json(PROMPT, "doc", SCHEMA, accept)

    assert client.spend.cost_usd == pytest.approx(0.012)


def test_a_cut_off_answer_is_counted(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [ModelError("cut off", 1000, 500)])

    result = client.transcribe_image(b"png", PROMPT)

    assert isinstance(result, Unavailable)
    assert (client.spend.input_tokens, client.spend.output_tokens) == (1000, 500)


def test_a_failed_request_counts_as_a_request_without_tokens(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [RetryableError("HTTP 529"), Reply("text", 1000, 500)])

    client.transcribe_image(b"png", PROMPT)

    assert (client.spend.requests, client.spend.input_tokens, client.spend.output_tokens) == (
        2,
        1000,
        500,
    )


def test_a_cached_answer_costs_nothing(tmp_path: Path) -> None:
    first, _, _ = client_for(tmp_path, [CARD])
    first.ask_json(PROMPT, "doc", SCHEMA, accept)
    second, transport, _ = client_for(tmp_path, [CARD])

    second.ask_json(PROMPT, "doc", SCHEMA, accept)

    assert transport.requests == []
    assert (second.spend.requests, second.spend.cost_usd) == (0, 0.0)


def test_the_spend_is_also_kept_per_prompt(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [CARD])

    client.ask_json(PROMPT, "doc", SCHEMA, accept)
    client.ask_json(Prompt("p2", "Name the date."), "doc", SCHEMA, accept)

    assert {version: spend.requests for version, spend in client.spend_by_prompt().items()} == {
        "p1": 1,
        "p2": 1,
    }


def warnings_naming(log: LogCapture, variable: str) -> list[str]:
    return [line for line in log.lines if line.startswith("warning:") and variable in line]


def ask(client: ModelClient, number: int) -> object:
    return client.ask_json(PROMPT, f"doc {number}", SCHEMA, accept)


def test_no_request_beyond_the_request_limit_is_sent(tmp_path: Path) -> None:
    client, transport, log = client_for(tmp_path, [CARD], max_model_requests=2)

    results = [ask(client, number) for number in range(4)]

    assert len(transport.requests) == 2
    assert results[2] == results[3] == Unavailable(REQUEST_LIMIT)
    assert "ESGCHECK_MAX_MODEL_REQUESTS" in REQUEST_LIMIT
    assert len(warnings_naming(log, "ESGCHECK_MAX_MODEL_REQUESTS")) == 1
    assert (client.calls, client.refused) == (2, 2)


def test_parallel_requests_do_not_pass_the_request_limit(tmp_path: Path) -> None:
    client, transport, _ = client_for(
        tmp_path, [CARD], max_model_requests=3, max_parallel_requests=4
    )

    client.map_parallel(lambda number: ask(client, number), list(range(40)))

    assert len(transport.requests) == 3
    assert (client.calls, client.refused) == (3, 37)


def test_a_retry_counts_against_the_limit(tmp_path: Path) -> None:
    client, transport, _ = client_for(tmp_path, [RetryableError("HTTP 529")], max_model_requests=1)

    result = client.transcribe_image(b"png", PROMPT)

    assert len(transport.requests) == 1
    assert result == Unavailable(REQUEST_LIMIT)


def test_the_repeat_after_a_failed_check_counts_against_the_limit(tmp_path: Path) -> None:
    client, transport, _ = client_for(tmp_path, [CARD], max_model_requests=1)

    result = client.ask_json(PROMPT, "doc", SCHEMA, lambda value: ["wrong"])

    assert len(transport.requests) == 1
    assert result == Unavailable(REQUEST_LIMIT)


def test_a_limit_of_zero_sends_nothing_and_still_serves_the_cache(tmp_path: Path) -> None:
    first, _, _ = client_for(tmp_path, [CARD])
    ask(first, 1)
    client, transport, _ = client_for(tmp_path, [CARD], max_model_requests=0)

    cached, new = ask(client, 1), ask(client, 2)

    assert transport.requests == []
    assert cached == JsonAnswer({"title": "x"}, from_cache=True)
    assert new == Unavailable(REQUEST_LIMIT)


def test_nothing_is_sent_once_the_cost_limit_is_reached(tmp_path: Path) -> None:
    client, transport, log = client_for(tmp_path, [CARD], max_run_cost_usd=0.01)

    results = [ask(client, number) for number in range(4)]

    assert len(transport.requests) == 2  # 0.007 is below the limit, 0.014 is not
    assert results[2] == results[3] == Unavailable(COST_LIMIT)
    assert "ESGCHECK_MAX_RUN_COST_USD" in COST_LIMIT
    assert len(warnings_naming(log, "ESGCHECK_MAX_RUN_COST_USD")) == 1
    assert client.refused == 2


def test_a_cost_limit_of_zero_sends_nothing(tmp_path: Path) -> None:
    client, transport, _ = client_for(tmp_path, [CARD], max_run_cost_usd=0.0)

    result = client.transcribe_image(b"png", PROMPT)

    assert transport.requests == []
    assert result == Unavailable(COST_LIMIT)


def test_a_billed_empty_answer_is_counted(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [Reply("", 1000, 500)])

    result = client.transcribe_image(b"png", PROMPT)

    assert isinstance(result, Unavailable)
    assert (client.spend.input_tokens, client.spend.output_tokens) == (1000, 500)


def test_prompt_cache_tokens_are_priced_and_shown(tmp_path: Path) -> None:
    client, _, log = client_for(tmp_path, [Reply('{"title": "x"}', 1000, 500, 100_000, 0)])

    client.ask_json(PROMPT, "doc", SCHEMA, accept)

    # 1000 * 2 + 500 * 10 + 100000 * 2.50 = 257000 per million
    assert str(client.spend) == (
        "requests 1, input tokens 1000, output tokens 500, "
        "cache written 100000, cache read 0, cost about $0.2570"
    )
    assert any("cache written 100000, cache read 0, about $0.2570" in line for line in log.lines)


def test_cache_reads_have_their_own_price(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [Reply('{"title": "x"}', 0, 0, 0, 1_000_000)])

    client.ask_json(PROMPT, "doc", SCHEMA, accept)

    assert client.spend.cost_usd == pytest.approx(0.10)


def test_spend_without_cache_tokens_reads_as_before(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [CARD])

    client.ask_json(PROMPT, "doc", SCHEMA, accept)

    assert str(client.spend) == (
        "requests 1, input tokens 1000, output tokens 500, cost about $0.0070"
    )


def test_the_cache_tokens_of_a_cut_off_answer_are_counted(tmp_path: Path) -> None:
    client, _, _ = client_for(tmp_path, [ModelError("cut off", 1000, 500, 100_000, 0)])

    client.ask_json(PROMPT, "doc", SCHEMA, accept)

    assert client.spend.cost_usd == pytest.approx(0.257)
