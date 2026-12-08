"""The command searches the evidence and reports it; the CSV is not filled yet."""

import io
import json
import re
from pathlib import Path

import pytest
from catalogue_fakes import (
    COMPANY,
    FILE_NAMES,
    PERIMETER,
    PerDocumentTransport,
    card_answer,
)
from cli_fakes import HEADER_LINE, Run
from evidence_fakes import answer, fact
from fakes import Sleeps
from jev_fakes import FakeJev
from objectives_fakes import SAMPLE, sample_transport

from esgcheck.cli import main
from esgcheck.jev.client import JevReply, JevRequest
from esgcheck.model.client import Reply, Request

BOTH_KEYS = {"ANTHROPIC_API_KEY": "test-key-123", "TYPESAFE_API_KEY": "ts-invented-1"}
ROW = "item: Water reused | amount: 310 | unit: m3"


class Recorded:
    """Recorded answers for every request of a run over one CSV about water."""

    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.room = PerDocumentTransport(
            {
                "a.csv": [card_answer(describes_structure=True)],
                COMPANY: [json.dumps({"group_name": "Brimlow", "members": ["Brimlow NV"]})],
                PERIMETER: [json.dumps({"entities": [], "declared": []})],
                FILE_NAMES: [
                    json.dumps(
                        {"files": [{"path": "notes.docx", "subject_entities": [], "topics": []}]}
                    )
                ],
            }
        )
        self.objectives = sample_transport()

    def send(self, request: Request) -> Reply:
        self.requests.append(request)
        return Reply(self._answer(request), 100, 50)

    def _answer(self, request: Request) -> str:
        version = request.prompt.version
        if version.startswith("objective_parse"):
            return self.objectives.send(request)
        if version.startswith("evidence_candidates"):
            return json.dumps({"suggestions": []})
        if version.startswith("absence_scan"):
            return json.dumps({"answers": []})
        if not version.startswith("evidence_extract"):
            return self.room.send(request)
        names = re.findall(r"^(C\d+):", request.input_text, re.MULTILINE)
        rejected = [{"candidate": name, "reason": "no"} for name in names]
        if "## Objective 7" not in request.input_text or "## Look again" in request.input_text:
            return json.dumps(answer(rejected=rejected))
        found = fact(quote=ROW, address="row 2", elements=["e1.2"])
        return json.dumps(answer(found, rejected=rejected))


@pytest.fixture
def work(tmp_path: Path) -> Path:
    (tmp_path / "objectives.md").write_text(SAMPLE, encoding="utf-8")
    (tmp_path / "room").mkdir()
    (tmp_path / "room" / "a.csv").write_text(
        "item;amount;unit\nWater reused;310;m3\n", encoding="utf-8"
    )
    (tmp_path / "room" / "notes.docx").write_bytes(b"not read")
    return tmp_path


def run(work: Path, env: dict[str, str], model: Recorded | None, jev: FakeJev | None = None) -> Run:
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["objectives.md", "room/", "out.csv"],
        env,
        out,
        err,
        work,
        transport=model,
        sleep=Sleeps(),
        jev_transport=jev or FakeJev(),
    )
    return Run(code, err.getvalue())


def line_with(result: Run, *needles: str) -> str:
    [line] = [x for x in result.err.splitlines() if all(needle in x for needle in needles)]
    return line


def test_a_run_reports_the_evidence_of_each_objective_and_year(work: Path) -> None:
    result = run(work, BOTH_KEYS, Recorded())

    assert result.code == 0
    lines = result.err.splitlines()
    objectives = next(i for i, x in enumerate(lines) if x.startswith("info: objectives:"))
    evidence = next(i for i, x in enumerate(lines) if x.startswith("info: evidence:"))
    assert objectives < evidence
    # Gaps: objective 7 has 2 in 2022 and 4 in 2023, objective 2 has 2 in each year.
    # Calls: a suggestion and an extraction for each objective; one Jev request for the CSV.
    assert lines[evidence] == (
        "info: evidence: objectives searched 2, unavailable 0 | facts 1, discarded 0 | "
        "absence: found 0, absent 10, unconfirmed 0 | unread 1 | calls 4, cached 0 | "
        "jev calls 1, jev cached 0"
    )
    covered = line_with(result, "objective=7 year=2022")
    assert "a.csv (row 2)" in covered
    assert "e1.1 mains meter: absent" in covered and "e1.2" not in covered
    empty = line_with(result, "objective=7 year=2023")
    assert "documents: none" in empty and "e1.2 reuse meter: absent" in empty
    assert any("notes.docx" in x for x in lines if x.startswith("info: evidence:"))
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_the_jev_requests_are_part_of_the_spend(work: Path) -> None:
    def respond(request: JevRequest) -> JevReply:
        return JevReply({name: 0.0 for name in request.questions}, 100_000)

    result = run(work, BOTH_KEYS, Recorded(), FakeJev(respond))

    assert line_with(result, "spend: jev:").endswith(
        "requests 1, input tokens 100000, output tokens 0, cost about $0.0042"
    )


def test_without_keys_nothing_is_sent(work: Path) -> None:
    model, jev = Recorded(), FakeJev()

    result = run(work, {}, model, jev)

    assert result.code == 0
    assert model.requests == [] and jev.requests == []
    assert "objectives searched 0, unavailable 2" in line_with(result, "info: evidence:", "facts")


def test_a_second_run_sends_nothing_and_finds_the_same(work: Path) -> None:
    first = run(work, BOTH_KEYS, Recorded())
    model, jev = Recorded(), FakeJev()

    second = run(work, BOTH_KEYS, model, jev)

    assert model.requests == [] and jev.requests == []
    totals = line_with(second, "info: evidence:", "facts")
    # the 4 answers of the first run, and the 6 different absence questions about the CSV
    assert totals.endswith("| calls 0, cached 4 | jev calls 0, jev cached 6")
    assert [x for x in second.err.splitlines() if "year=" in x] == [
        x for x in first.err.splitlines() if "year=" in x
    ]
