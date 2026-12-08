"""The command reads and parses the objectives file."""

import json
import os
import re
from pathlib import Path

import pytest
from catalogue_fakes import COMPANY, PERIMETER, PerDocumentTransport, card_answer
from cli_fakes import FAKE_KEY, HEADER_LINE, Run, run
from objectives_fakes import SAMPLE, sample_transport

from esgcheck.model.client import Request


@pytest.fixture
def work(tmp_path: Path) -> Path:
    (tmp_path / "objectives.md").write_text(SAMPLE, encoding="utf-8")
    (tmp_path / "room").mkdir()
    return tmp_path


def assert_stopped_before_writing(result: Run, cwd: Path) -> None:
    assert result.code == 1
    assert result.err.startswith("error:")
    assert result.err.count("\n") == 1
    assert "objectives.md" in result.err
    assert "Traceback" not in result.err
    assert not (cwd / "out.csv").exists()


def test_an_objectives_file_in_another_encoding_stops_the_run(work: Path) -> None:
    (work / "objectives.md").write_bytes("# Objectifs généraux".encode("latin-1"))

    assert_stopped_before_writing(run(work), work)


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs file permissions")
def test_an_unreadable_objectives_file_stops_the_run(work: Path) -> None:
    (work / "objectives.md").chmod(0)

    assert_stopped_before_writing(run(work), work)


def test_a_byte_order_mark_is_not_part_of_the_file(work: Path) -> None:
    # the first line is a heading: a mark left in front of it would hide it
    text = SAMPLE[SAMPLE.index("## Scoring rules") :]
    (work / "objectives.md").write_text(text, encoding="utf-8-sig")

    result = run(work)

    assert result.code == 0
    (report,) = result.lines("info: objectives:")
    assert "found 2" in report
    assert "years 2022, 2023" in report


class Everything:
    """Recorded answers for the data room requests and for both objectives."""

    def __init__(self) -> None:
        self.room = PerDocumentTransport(
            {
                "a.csv": [card_answer(describes_structure=True)],
                COMPANY: [json.dumps({"group_name": "Brimlow", "members": ["Brimlow NV"]})],
                PERIMETER: [json.dumps({"entities": [], "declared": []})],
            }
        )
        self.objectives = sample_transport()

    def send(self, request: Request) -> str:
        version = request.prompt.version
        if version.startswith("evidence_candidates"):
            return json.dumps({"suggestions": []})
        if version.startswith("absence_scan"):
            return json.dumps({"answers": []})
        if version.startswith("evidence_extract"):
            names = re.findall(r"^(C\d+):", request.input_text, re.MULTILINE)
            rejected = [{"candidate": name, "reason": "no"} for name in names]
            return json.dumps({"facts": [], "contradictions": [], "rejected": rejected})
        parse = version.startswith("objective_parse")
        return (self.objectives if parse else self.room).send(request)


def test_a_run_parses_the_objectives_after_the_perimeter(work: Path) -> None:
    (work / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")
    transport = Everything()

    result = run(work, FAKE_KEY, transport)

    assert result.code == 0
    lines = result.err.splitlines()
    perimeter = next(i for i, line in enumerate(lines) if line.startswith("info: perimeter:"))
    objectives = next(i for i, line in enumerate(lines) if line.startswith("info: objectives:"))
    assert perimeter < objectives
    assert "parsed 2, unavailable 0" in lines[objectives]
    assert len(transport.objectives.requests) == 2
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_stub_objectives_file_is_a_warning(work: Path) -> None:
    (work / "objectives.md").write_text("# Objectives\n")

    result = run(work)

    assert result.code == 0
    assert any("no objectives were found" in line for line in result.lines("warning:"))
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_run_without_a_key_counts_the_objectives(work: Path) -> None:
    result = run(work)

    assert result.code == 0
    (report,) = result.lines("info: objectives:")
    assert "found 2, parsed 0, unavailable 2" in report
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE
