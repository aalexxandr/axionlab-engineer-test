"""What a run says about its model spend, also when it reaches a limit."""

import io
from pathlib import Path

import pytest
from cli_fakes import FAKE_KEY, HEADER_LINE, Run, run
from fakes import Sleeps
from objectives_fakes import SAMPLE
from pdfs import write_noisy_scan_pdf
from test_cli_objectives import Everything

from esgcheck.cli import main
from esgcheck.model.client import Reply, Request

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


class Billed:
    """The recorded answers, each billed as 1000 input and 500 output tokens."""

    def __init__(self) -> None:
        self.recorded = Everything()

    def send(self, request: Request) -> Reply:
        return Reply(self.recorded.send(request), 1000, 500)


def test_a_run_ends_with_its_totals(work: Path) -> None:
    (work / "room" / "a.csv").unlink()  # for each objective: parse, suggestion and extraction

    result = run(work, FAKE_KEY, Billed())

    assert (
        "info: spend: requests 6, input tokens 6000, output tokens 3000, "
        "cost about $0.0420, refused 0"
    ) in result.lines("info: spend:")


def test_a_run_lists_its_spend_for_each_prompt(work: Path) -> None:
    result = run(work, FAKE_KEY, Billed())

    per_prompt = result.lines("info: spend: prompt ")
    assert (
        "info: spend: prompt catalogue_card_v1: requests 1, input tokens 1000, "
        "output tokens 500, cost about $0.0070"
    ) in per_prompt
    assert [line.split()[3].rstrip(":") for line in per_prompt] == [
        "absence_scan_v1",
        "catalogue_card_v1",
        "catalogue_company_v1",
        "evidence_candidates_v1",
        "evidence_extract_v1",
        "objective_parse_v2",
        "perimeter_v1",
    ]
    assert "requests 2," in per_prompt[5]


def test_a_run_without_a_key_spends_nothing(work: Path) -> None:
    result = run(work)

    assert result.lines("info: spend:") == [
        "info: spend: requests 0, input tokens 0, output tokens 0, cost about $0.0000, refused 0"
    ]


def test_a_run_stopped_by_a_limit_writes_its_output_and_succeeds(work: Path) -> None:
    result = limited(work, "ESGCHECK_MAX_MODEL_REQUESTS", "0")

    assert result.code == 0
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE
    (line,) = result.lines("info: spend:")
    assert "requests 0," in line
    assert int(line.rsplit("refused ", 1)[1]) > 0


class InterruptedAfterOne(Billed):
    """The user stops the run while the second request is open."""

    def __init__(self) -> None:
        super().__init__()
        self.sent = 0

    def send(self, request: Request) -> Reply:
        self.sent += 1
        if self.sent > 1:
            raise KeyboardInterrupt
        return super().send(request)


def test_an_interrupted_run_still_says_what_it_spent(work: Path) -> None:
    err = io.StringIO()
    env = {**FAKE_KEY, "ESGCHECK_MAX_PARALLEL_REQUESTS": "1"}

    with pytest.raises(KeyboardInterrupt):
        main(
            ["objectives.md", "room/", "out.csv"],
            env,
            io.StringIO(),
            err,
            work,
            transport=InterruptedAfterOne(),
            sleep=Sleeps(),
        )

    assert "info: spend: requests 2, input tokens 1000, output tokens 500" in err.getvalue()
