import io
from pathlib import Path

import pytest
from fakes import ScriptedTransport, Sleeps
from pdfs import write_pdf

from esgcheck.cli import main
from esgcheck.model.client import ModelError, Request, Transport

HEADER_LINE = "objective_no,year,status,value,proving_document,confidence,reason\n"
FAKE_KEY = {"ANTHROPIC_API_KEY": "test-key-123"}


class Run:
    def __init__(self, code: int, err: str) -> None:
        self.code = code
        self.err = err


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


def page_requests(transport: ScriptedTransport) -> list[Request]:
    """The requests that transcribe a page: the catalogue and perimeter use the same transport."""
    return [request for request in transport.requests if request.image_png is not None]


@pytest.fixture
def work(tmp_path: Path) -> Path:
    (tmp_path / "objectives.md").write_text("# Objectives\n")
    (tmp_path / "room").mkdir()
    return tmp_path


def test_data_room_with_one_csv(work: Path) -> None:
    (work / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")

    result = run(work)

    assert result.code == 0
    [line] = [line for line in result.err.splitlines() if line.startswith("info: extraction:")]
    assert "files 1" in line and "csv 1" in line
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_broken_file_is_a_warning_and_does_not_change_the_exit_code(work: Path) -> None:
    (work / "room" / "bad.pdf").write_bytes(b"not a pdf")

    result = run(work)

    assert result.code == 0
    assert any(
        line.startswith("warning:") and "bad.pdf" in line for line in result.err.splitlines()
    )
    assert "Traceback" not in result.err
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_scanned_page_without_a_key_is_a_warning(work: Path) -> None:
    write_pdf(work / "room" / "scan.pdf", ["[image]"])

    result = run(work)

    assert result.code == 0
    assert "warning: 1 scanned page was not recognised" in result.err.splitlines()
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_scanned_page_with_a_key_is_transcribed_and_counted(work: Path) -> None:
    write_pdf(work / "room" / "scan.pdf", ["[image]"])
    transport = ScriptedTransport(["Certificate total 1 500 MWh"])

    result = run(work, FAKE_KEY, transport)

    assert result.code == 0
    assert len(page_requests(transport)) == 1
    summary = [line for line in result.err.splitlines() if line.startswith("info: extraction:")]
    assert "scanned 1 (recognised 1, not recognised 0)" in summary[0]
    assert summary[0].endswith("calls 1 | cached 0")
    assert "test-key-123" not in result.err


def test_the_cache_lives_under_the_working_folder_and_a_second_run_makes_no_call(
    work: Path,
) -> None:
    write_pdf(work / "room" / "scan.pdf", ["[image]"])
    run(work, FAKE_KEY, ScriptedTransport(["one"]))
    second = ScriptedTransport(["two"])

    result = run(work, FAKE_KEY, second)

    assert (work / ".cache" / "model").is_dir()
    assert page_requests(second) == []
    assert "calls 0 | cached 1" in result.err


def test_the_cache_folder_setting_is_relative_to_the_working_folder(work: Path) -> None:
    write_pdf(work / "room" / "scan.pdf", ["[image]"])
    env = {**FAKE_KEY, "ESGCHECK_CACHE_DIR": "elsewhere"}

    run(work, env, ScriptedTransport(["one"]))

    assert (work / "elsewhere" / "model").is_dir()


def test_a_failing_model_never_changes_the_exit_code(work: Path) -> None:
    write_pdf(work / "room" / "scan.pdf", ["[image]"])

    result = run(work, FAKE_KEY, ScriptedTransport([ModelError("request failed (HTTP 400)")]))

    assert result.code == 0
    assert "warning: scan.pdf: page 1: request failed (HTTP 400)" in result.err.splitlines()
    assert (work / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_a_bad_setting_still_stops_the_run_before_extraction(work: Path) -> None:
    (work / "room" / "a.csv").write_text("x;y\n1;2\n", encoding="utf-8")

    result = run(work, {"ESGCHECK_SCAN_DPI": "5000"})

    assert result.code == 1
    assert "info: extraction" not in result.err
    assert not (work / "out.csv").exists()
