import hashlib
import logging
from pathlib import Path

from pdfs import write_pdf

from esgcheck.extract import Extraction, extract_dataroom
from esgcheck.settings import Settings


def extract(root: Path, settings: Settings | None = None) -> Extraction:
    return extract_dataroom(root, settings or Settings(), logging.getLogger("test-extract"))


def test_files_in_subfolders_have_relative_posix_paths(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["one"])
    write_pdf(tmp_path / "sub" / "b.pdf", ["two"])

    result = extract(tmp_path)

    assert [document.path for document in result.documents] == ["a.pdf", "sub/b.pdf"]
    assert [document.kind for document in result.documents] == ["pdf", "pdf"]


def test_hash_is_the_sha256_of_the_bytes(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "a.pdf", ["one"])

    [document] = extract(tmp_path).documents

    assert document.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert len(document.sha256) == 64


def test_same_content_under_two_names_gives_two_documents_with_one_hash(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "x.pdf", ["one"])
    (tmp_path / "y.pdf").write_bytes(path.read_bytes())

    result = extract(tmp_path)

    assert [document.path for document in result.documents] == ["x.pdf", "y.pdf"]
    assert result.documents[0].sha256 == result.documents[1].sha256


def test_dotfiles_are_skipped_without_a_report_entry(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["one"])
    (tmp_path / ".DS_Store").write_bytes(b"\x00\x01")

    result = extract(tmp_path)

    assert [document.path for document in result.documents] == ["a.pdf"]
    assert result.report.unsupported == ()
    assert result.report.errors == ()


def test_file_of_another_format_is_listed_as_unsupported(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["one"])
    (tmp_path / "notes.docx").write_bytes(b"PK")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "NOTES.TXT").write_text("x")

    result = extract(tmp_path)

    assert result.report.unsupported == ("notes.docx", "sub/NOTES.TXT")
    assert [document.path for document in result.documents] == ["a.pdf"]


def test_extension_is_matched_in_any_case(tmp_path: Path) -> None:
    write_pdf(tmp_path / "A.PDF", ["one"])

    assert [document.path for document in extract(tmp_path).documents] == ["A.PDF"]


def test_empty_data_room_gives_no_documents(tmp_path: Path) -> None:
    result = extract(tmp_path)

    assert result.documents == ()


def test_files_inside_a_dot_folder_are_skipped_too(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["one"])
    write_pdf(tmp_path / ".Trash" / "old.pdf", ["two"])

    result = extract(tmp_path)

    assert [document.path for document in result.documents] == ["a.pdf"]
    assert result.report.unsupported == ()


def test_a_dot_folder_above_the_data_room_does_not_hide_its_files(tmp_path: Path) -> None:
    room = tmp_path / ".hidden-parent" / "room"
    write_pdf(room / "a.pdf", ["one"])

    assert [document.path for document in extract(room).documents] == ["a.pdf"]
