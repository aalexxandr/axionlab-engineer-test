"""The limits of a run, shared by every client that sends requests."""

from pathlib import Path

from fakes import ScriptedTransport, Sleeps, capture_logger

from esgcheck.documents import REQUEST_LIMIT
from esgcheck.model.budget import Budget
from esgcheck.model.cache import DiskCache
from esgcheck.model.client import JsonAnswer, ModelClient, Unavailable
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Settings

SCHEMA: dict[str, object] = {"type": "object"}


def accept(value: object) -> list[str]:
    return []


def test_two_clients_share_the_request_limit_of_the_run(tmp_path: Path) -> None:
    settings = Settings(cache_dir=tmp_path, max_model_requests=1)
    logger, _ = capture_logger(f"budget-{tmp_path.name}")
    budget = Budget(settings, logger)
    transport = ScriptedTransport(["{}"])
    first, second = (
        ModelClient(
            settings, transport, DiskCache(tmp_path / name, logger), logger, Sleeps(), budget
        )
        for name in ("a", "b")
    )

    answered = first.ask_json(Prompt("p1", "x"), "one", SCHEMA, accept)
    refused = second.ask_json(Prompt("p2", "x"), "two", SCHEMA, accept)

    assert answered == JsonAnswer({}, from_cache=False)
    assert refused == Unavailable(REQUEST_LIMIT)
    assert (first.calls, second.calls, budget.refused) == (1, 0, 1)
    assert sorted(budget.by_prompt()) == ["p1"]
