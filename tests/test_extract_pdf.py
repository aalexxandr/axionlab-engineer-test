import logging
from pathlib import Path

from pdfs import (
    write_caption_and_image_pdf,
    write_inline_image_pdf,
    write_lines_pdf,
    write_pdf,
)

from esgcheck.documents import BLANK, NOT_RECOGNIZED, Document
from esgcheck.extract import extract_dataroom
from esgcheck.settings import Settings


def extract_one(tmp_path: Path, settings: Settings | None = None) -> Document:
    result = extract_dataroom(tmp_path, settings or Settings(), logging.getLogger("test-pdf"))
    [document] = result.documents
    return document


def test_each_page_is_one_unit_with_its_page_number(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100", "Beta 200"])

    document = extract_one(tmp_path)

    assert [unit.address for unit in document.units] == ["page 1", "page 2"]
    assert "Alpha 100" in document.units[0].text
    assert "Beta 200" in document.units[1].text
    assert "Alpha 100" not in document.units[1].text
    assert "Beta 200" not in document.units[0].text
    assert {unit.source for unit in document.units} == {"text_layer"}
    assert all(unit.business_id is None and unit.flags == frozenset() for unit in document.units)


def test_lines_of_a_page_come_in_reading_order(tmp_path: Path) -> None:
    write_lines_pdf(tmp_path / "a.pdf", [(200, "Second line"), (100, "First line")])

    [unit] = extract_one(tmp_path).units

    assert unit.text.index("First line") < unit.text.index("Second line")


def test_image_only_page_is_a_scan_that_is_not_recognised_yet(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["[image]"])

    [unit] = extract_one(tmp_path).units

    assert unit.address == "page 1"
    assert unit.source == "ocr"
    assert unit.text == ""
    assert NOT_RECOGNIZED in unit.flags


def test_blank_page_has_empty_text_and_the_blank_flag(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Alpha 100 and more text here", None])

    first, second = extract_one(tmp_path).units

    assert BLANK not in first.flags
    assert (second.address, second.text, second.source) == ("page 2", "", "text_layer")
    assert second.flags == frozenset({BLANK})


def test_short_text_without_an_image_is_kept(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["Total 5"])

    [unit] = extract_one(tmp_path, Settings(scan_min_chars=20)).units

    assert unit.text == "Total 5"
    assert unit.source == "text_layer"
    assert BLANK not in unit.flags


def test_page_with_a_short_caption_and_an_image_is_a_scan(tmp_path: Path) -> None:
    write_caption_and_image_pdf(tmp_path / "a.pdf", "Page 3")

    [unit] = extract_one(tmp_path, Settings(scan_min_chars=20)).units

    assert unit.source == "ocr"
    assert NOT_RECOGNIZED in unit.flags


def test_page_with_enough_text_and_an_image_is_a_text_page(tmp_path: Path) -> None:
    write_caption_and_image_pdf(
        tmp_path / "a.pdf", "A caption that is longer than twenty characters"
    )

    [unit] = extract_one(tmp_path, Settings(scan_min_chars=20)).units

    assert unit.source == "text_layer"
    assert "longer than twenty" in unit.text


def test_threshold_comes_from_settings_and_counts_non_space_characters(tmp_path: Path) -> None:
    write_caption_and_image_pdf(tmp_path / "a.pdf", "a b c d e")

    [at_five] = extract_one(tmp_path, Settings(scan_min_chars=5)).units
    [at_six] = extract_one(tmp_path, Settings(scan_min_chars=6)).units

    assert at_five.source == "text_layer"
    assert at_six.source == "ocr"


def test_image_only_page_is_a_scan_even_when_the_threshold_is_zero(tmp_path: Path) -> None:
    write_pdf(tmp_path / "a.pdf", ["[image]"])

    [unit] = extract_one(tmp_path, Settings(scan_min_chars=0)).units

    assert unit.source == "ocr"


def test_page_with_an_inline_image_only_is_a_scan(tmp_path: Path) -> None:
    write_inline_image_pdf(tmp_path / "a.pdf")

    [unit] = extract_one(tmp_path).units

    assert unit.source == "ocr"
    assert NOT_RECOGNIZED in unit.flags
    assert BLANK not in unit.flags
