"""A run that reaches a spending limit: what the log says."""

from pathlib import Path

import pytest
from cli_fakes import FAKE_KEY, Run, run
from objectives_fakes import SAMPLE
from pdfs import write_noisy_scan_pdf
from test_cli_objectives import Everything

LIMITS = ["ESGCHECK_MAX_MODEL_REQUESTS", "ESGCHECK_MAX_RUN_COST_USD"]


@pytest.fixture
def work(tmp_path: Path) -> Path:
    (tmp_path / "objectives.md").write_text(SAMPLE, encoding="utf-8")
    (tmp_path / "room").mkdir()
    (tmp_path / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")
    return tmp_path


def limited(work: Path, variable: str, value: str) -> Run:
    env = {**FAKE_KEY, variable: value, "ESGCHECK_MAX_PARALLEL_REQUESTS": "1"}
    return run(work, env, Everything())


def warnings_naming(result: Run, variable: str) -> list[str]:
    return [line for line in result.lines("warning:") if variable in line]


@pytest.mark.parametrize("variable", LIMITS)
def test_refused_pages_documents_and_objectives_give_one_warning(work: Path, variable: str) -> None:
    write_noisy_scan_pdf(work / "room" / "scan.pdf", pages=2)

    result = limited(work, variable, "0")

    assert result.code == 0
    assert len(warnings_naming(result, variable)) == 1
    assert any(variable in line for line in result.lines("info:")), "each item keeps its cause"


# 1 sends the card only; 2 also identifies the company, so the perimeter is the first refused
@pytest.mark.parametrize("limit", ["1", "2"])
def test_a_limit_reached_after_the_cards_still_gives_one_warning(work: Path, limit: str) -> None:
    result = limited(work, "ESGCHECK_MAX_MODEL_REQUESTS", limit)

    assert result.code == 0
    assert len(warnings_naming(result, "ESGCHECK_MAX_MODEL_REQUESTS")) == 1


def test_objectives_that_could_not_be_split_are_still_warned_about(work: Path) -> None:
    (work / "objectives.md").write_text("No headings here.\n", encoding="utf-8")

    result = limited(work, "ESGCHECK_MAX_MODEL_REQUESTS", "0")

    assert any("no objectives were found" in line for line in result.lines("warning:"))
    assert len(warnings_naming(result, "ESGCHECK_MAX_MODEL_REQUESTS")) == 1
