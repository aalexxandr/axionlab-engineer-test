import logging
from pathlib import Path

import pytest
from fakes import ScriptedTransport, capture_logger, model_client
from openpyxl import Workbook
from pdfs import write_pdf
from xlsx import save

from esgcheck.extract import extract_dataroom
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Secret, Settings

LOGGER = "test-report"


def run(root: Path, caplog: pytest.LogCaptureFixture) -> list[tuple[str, str]]:
    with caplog.at_level(logging.INFO, logger=LOGGER):
        extract_dataroom(root, Settings(), logging.getLogger(LOGGER))
    return [(record.levelname, record.getMessage()) for record in caplog.records]


def test_summary_line_counts_files_pages_and_errors(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100", "Beta 200"])
    write_pdf(tmp_path / "b.pdf", ["Gamma 300"])

    records = run(tmp_path, caplog)

    [(level, line)] = [record for record in records if record[0] == "INFO"]
    assert level == "INFO"
    assert "files 2" in line
    assert "pdf 2" in line
    assert "xlsx 0" in line
    assert "csv 0" in line
    assert "pages 3" in line
    assert "scanned 0" in line
    assert "errors 0" in line
    assert "unsupported 0" in line


def test_summary_counts_scanned_pages_unsupported_files_and_errors(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_pdf(tmp_path / "scan.pdf", ["[image]", "[image]", "Plain page of text"])
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    (tmp_path / "notes.docx").write_bytes(b"PK")

    records = run(tmp_path, caplog)

    [line] = [message for level, message in records if level == "INFO"]
    assert "files 3" in line
    assert "pdf 1" in line
    assert "pages 3" in line
    assert "scanned 2" in line
    assert "not recognised 2" in line
    assert "unsupported 1" in line
    assert "errors 1" in line


def test_one_warning_per_file_with_an_error_and_no_traceback(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    (tmp_path / "empty.pdf").write_bytes(b"")

    records = run(tmp_path, caplog)

    warnings = [message for level, message in records if level == "WARNING"]
    assert warnings == ["bad.pdf: damaged file", "empty.pdf: empty file"]
    assert all(record.exc_info is None for record in caplog.records)


def test_one_warning_says_how_many_scanned_pages_were_not_recognised(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_pdf(tmp_path / "scan.pdf", ["[image]", "[image]", "[image]"])

    records = run(tmp_path, caplog)

    warnings = [message for level, message in records if level == "WARNING"]
    assert warnings == ["3 scanned pages were not recognised"]


def test_singular_wording_for_one_scanned_page(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_pdf(tmp_path / "scan.pdf", ["[image]"])

    records = run(tmp_path, caplog)

    warnings = [message for level, message in records if level == "WARNING"]
    assert warnings == ["1 scanned page was not recognised"]


def test_no_warning_for_a_clean_data_room(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100"])

    records = run(tmp_path, caplog)

    assert [level for level, _ in records] == ["INFO"]


def test_summary_counts_workbooks_and_their_rows_are_not_pages(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100"])
    workbook = Workbook()
    workbook.active["A1"] = "x"  # type: ignore[index]
    workbook.active["A2"] = "y"  # type: ignore[index]
    save(workbook, tmp_path / "b.xlsx")

    records = run(tmp_path, caplog)

    [line] = [message for level, message in records if level == "INFO"]
    assert "files 2" in line
    assert "pdf 1" in line
    assert "xlsx 1" in line
    assert "pages 1" in line


def test_summary_line_has_zero_model_counts_without_a_model(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100"])

    [(_, line)] = [record for record in run(tmp_path, caplog) if record[0] == "INFO"]

    assert line.endswith("| calls 0 | cached 0")


def test_summary_line_counts_model_calls_and_cached_answers(tmp_path: Path) -> None:
    logger, handler = capture_logger("test-report-model")
    settings = Settings(cache_dir=tmp_path / "cache", anthropic_api_key=Secret("test-key-123"))
    client = model_client(settings, ScriptedTransport(["one", "two"]), logger)
    prompt = Prompt("p1", "x")
    client.transcribe_image(b"a", prompt)
    client.transcribe_image(b"b", prompt)
    client.transcribe_image(b"a", prompt)
    write_pdf(tmp_path / "room" / "a.pdf", ["Alpha 100"])

    result = extract_dataroom(tmp_path / "room", settings, logger, client)

    assert result.report.model_calls == 2
    assert result.report.model_cached == 1
    assert "| calls 2 | cached 1" in result.report.summary_line()
    assert "extraction: files 1" in handler.lines[-1]


def test_each_unsupported_file_gets_one_warning_with_its_path(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "old.xls").write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "doc.docx").write_bytes(b"x")
    write_pdf(tmp_path / "a.pdf", ["Alpha 100"])

    warnings = [message for level, message in run(tmp_path, caplog) if level == "WARNING"]

    assert warnings == ["old.xls: unsupported file type", "sub/doc.docx: unsupported file type"]
