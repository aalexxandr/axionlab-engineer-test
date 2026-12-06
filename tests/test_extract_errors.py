import logging
import os
import zipfile
from pathlib import Path

import pymupdf
import pytest
from openpyxl import Workbook
from pdfs import write_encrypted_pdf, write_pdf, write_png_named_pdf
from xlsx import save

import esgcheck.extract as extract_module
import esgcheck.extract.pdf as pdf_module
from esgcheck.documents import REPAIRED, FileError, Unit
from esgcheck.extract import Extraction, extract_dataroom
from esgcheck.settings import Settings


def extract(root: Path) -> Extraction:
    return extract_dataroom(root, Settings(), logging.getLogger("test-errors"))


def test_damaged_pdf_is_reported_and_the_other_file_is_extracted(tmp_path: Path) -> None:
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    write_pdf(tmp_path / "good.pdf", ["Alpha 100"])

    result = extract(tmp_path)

    assert result.report.errors == (FileError("bad.pdf", "damaged file"),)
    assert [document.path for document in result.documents] == ["good.pdf"]


def test_password_protected_pdf_is_reported_with_its_cause(tmp_path: Path) -> None:
    write_encrypted_pdf(tmp_path / "locked.pdf", ["Alpha 100"])

    result = extract(tmp_path)

    assert result.report.errors == (FileError("locked.pdf", "password protected"),)
    assert result.documents == ()


def test_zero_byte_file_is_reported_as_empty(tmp_path: Path) -> None:
    (tmp_path / "empty.pdf").write_bytes(b"")

    result = extract(tmp_path)

    assert result.report.errors == (FileError("empty.pdf", "empty file"),)


def test_unsupported_file_that_is_empty_is_still_just_unsupported(tmp_path: Path) -> None:
    (tmp_path / "notes.docx").write_bytes(b"")

    result = extract(tmp_path)

    assert result.report.unsupported == ("notes.docx",)
    assert result.report.errors == ()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_unreadable_file_is_reported(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "secret.pdf", ["Alpha 100"])
    path.chmod(0)
    try:
        result = extract(tmp_path)
    finally:
        path.chmod(0o644)

    assert result.report.errors == (FileError("secret.pdf", "cannot read file"),)


def test_unexpected_exception_in_one_file_does_not_stop_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100"])
    write_pdf(tmp_path / "b.pdf", ["Beta 200"])
    original = pdf_module.extract_pdf
    calls: list[str] = []

    def explode_on_first(data: bytes, settings: Settings, model: object) -> tuple[Unit, ...]:
        calls.append("called")
        if len(calls) == 1:
            raise RuntimeError("boom with secret text")
        return original(data, settings)

    monkeypatch.setattr(extract_module, "extract_pdf", explode_on_first)

    result = extract(tmp_path)

    assert result.report.errors == (FileError("a.pdf", "unexpected error (RuntimeError)"),)
    assert [document.path for document in result.documents] == ["b.pdf"]


def test_image_file_named_pdf_is_reported_as_not_a_pdf(tmp_path: Path) -> None:
    write_png_named_pdf(tmp_path / "img.pdf")

    result = extract(tmp_path)

    assert result.report.errors == (FileError("img.pdf", "not a PDF file"),)
    assert result.documents == ()


def test_an_error_from_the_pdf_library_while_reading_a_page_is_a_damaged_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100"])

    def fail(number: int, page: object, settings: Settings, model: object) -> Unit:
        raise pymupdf.mupdf.FzErrorFormat("broken page tree")

    monkeypatch.setattr(pdf_module, "_unit", fail)

    result = extract(tmp_path)

    assert result.report.errors == (FileError("a.pdf", "damaged file"),)


def test_repaired_pdf_keeps_its_text_but_is_flagged_and_warned_about(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = write_pdf(tmp_path / "two.pdf", ["Alpha 100", "Beta 200"])
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])

    with caplog.at_level(logging.WARNING, logger="test-errors"):
        result = extract(tmp_path)

    [document] = result.documents
    assert "Alpha 100" in document.units[0].text
    assert all(REPAIRED in unit.flags for unit in document.units)
    assert [record.getMessage() for record in caplog.records] == [
        "two.pdf: repaired while reading, content may be incomplete"
    ]
    assert result.report.errors == ()


def test_an_intact_pdf_is_not_flagged_as_repaired(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100"])

    [document] = extract(tmp_path).documents

    assert all(REPAIRED not in unit.flags for unit in document.units)


def test_zero_byte_workbook_is_reported_as_empty(tmp_path: Path) -> None:
    (tmp_path / "empty.xlsx").write_bytes(b"")

    result = extract(tmp_path)

    assert result.report.errors == (FileError("empty.xlsx", "empty file"),)


def test_damaged_workbook_is_reported_and_other_files_still_extracted(tmp_path: Path) -> None:
    (tmp_path / "bad.xlsx").write_bytes(b"not a workbook")
    write_pdf(tmp_path / "good.pdf", ["Alpha 100"])

    result = extract(tmp_path)

    assert result.report.errors == (FileError("bad.xlsx", "damaged file"),)
    assert [document.path for document in result.documents] == ["good.pdf"]


def test_zip_that_is_not_a_workbook_is_reported_as_damaged(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "other.xlsx", "w") as archive:
        archive.writestr("hello.txt", "hello")

    result = extract(tmp_path)

    assert result.report.errors == (FileError("other.xlsx", "damaged file"),)


def test_truncated_workbook_is_reported_as_damaged(tmp_path: Path) -> None:
    workbook = Workbook()
    workbook.active["A1"] = "text"  # type: ignore[index]
    path = save(workbook, tmp_path / "cut.xlsx")
    path.write_bytes(path.read_bytes()[:100])

    result = extract(tmp_path)

    assert result.report.errors == (FileError("cut.xlsx", "damaged file"),)


def test_password_protected_workbook_is_reported_with_its_cause(tmp_path: Path) -> None:
    # An encrypted workbook is an OLE2 container, not a ZIP archive; its first bytes are fixed.
    (tmp_path / "locked.xlsx").write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + bytes(512))

    result = extract(tmp_path)

    assert result.report.errors == (
        FileError("locked.xlsx", "password protected or old xls format"),
    )
