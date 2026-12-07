"""The command catalogues the data room and builds the perimeter after extraction."""

import io
import json
from pathlib import Path

import pytest
from catalogue_fakes import COMPANY, PERIMETER, PerDocumentTransport, card_answer
from fakes import ScriptedTransport, Sleeps

from esgcheck.cli import main
from esgcheck.model.client import KeyRejectedError, Transport

HEADER_LINE = "objective_no,year,status,value,proving_document,confidence,reason\n"
FAKE_KEY = {"ANTHROPIC_API_KEY": "test-key-123"}


class Run:
    def __init__(self, code: int, err: str) -> None:
        self.code = code
        self.err = err

    def lines(self, prefix: str) -> list[str]:
        return [line for line in self.err.splitlines() if line.startswith(prefix)]


def run(
    cwd: Path,
    env: dict[str, str] | None = None,
    transport: Transport | None = None,
) -> Run:
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["objectives.md", "room/", "out.csv"],
        env or {},
        out,
        err,
        cwd,
        transport=transport,
        sleep=Sleeps(),
    )
    return Run(code, err.getvalue())


@pytest.fixture
def work(tmp_path: Path) -> Path:
    (tmp_path / "objectives.md").write_text("# Objectives\n")
    (tmp_path / "room").mkdir()
    return tmp_path


def recorded() -> PerDocumentTransport:
    return PerDocumentTransport(
        {
            "a.csv": [card_answer(describes_structure=True)],
            COMPANY: [json.dumps({"group_name": "Brimlow", "members": ["Brimlow NV"]})],
            PERIMETER: [json.dumps({"entities": [], "declared": []})],
        }
    )


def test_a_run_with_recorded_answers_logs_the_catalogue_and_perimeter_lines_in_order(
    work: Path,
) -> None:
    (work / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")

    result = run(work, FAKE_KEY, recorded())

    assert result.code == 0
    lines = result.err.splitlines()
    order = [
        next(i for i, line in enumerate(lines) if line.startswith(f"info: {prefix}"))
        for prefix in ("extraction:", "catalogue:", "perimeter:")
    ]
    assert order == sorted(order)
    assert "cards 1" in result.lines("info: catalogue:")[0]
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_run_without_a_key_warns_twice_and_still_writes_the_csv(work: Path) -> None:
    (work / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")

    result = run(work)

    assert result.code == 0
    warnings = result.lines("warning:")
    assert any("catalogue has no model data" in line for line in warnings)
    assert any("perimeter was not built" in line for line in warnings)
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_rejected_key_does_not_change_the_exit_code(work: Path) -> None:
    (work / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")
    (work / "room" / "b.csv").write_text("x;y\n3;4\n", encoding="utf-8")

    result = run(work, FAKE_KEY, ScriptedTransport([KeyRejectedError()]))

    assert result.code == 0
    assert "Traceback" not in result.err
    assert any("rejected" in line for line in result.lines("warning:"))
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_an_empty_data_room_sends_no_request(work: Path) -> None:
    transport = PerDocumentTransport({})

    result = run(work, FAKE_KEY, transport)

    assert result.code == 0
    assert "cards 0" in result.lines("info: catalogue:")[0]
    assert transport.requests == []


def test_a_second_run_is_served_from_the_cache(work: Path) -> None:
    (work / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")
    run(work, FAKE_KEY, recorded())

    second = recorded()
    result = run(work, FAKE_KEY, second)

    assert second.requests == []
    assert "calls 0" in result.lines("info: catalogue:")[0]
    assert "calls 0" in result.lines("info: extraction:")[0]
