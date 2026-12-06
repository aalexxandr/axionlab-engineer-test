import logging
from pathlib import Path

import pytest

from esgcheck.documents import Document
from esgcheck.extract import extract_dataroom
from esgcheck.settings import Settings


def extract_bytes(tmp_path: Path, data: bytes, name: str = "a.csv") -> Document:
    (tmp_path / name).write_bytes(data)
    result = extract_dataroom(tmp_path, Settings(), logging.getLogger("test-csv"))
    assert result.report.errors == ()
    [document] = result.documents
    return document


def extract_text(tmp_path: Path, text: str) -> Document:
    return extract_bytes(tmp_path, text.encode("utf-8"))


def test_semicolon_csv_with_european_numbers(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "site;energy_kwh\nNorth;1.234,5\n")

    assert document.kind == "csv"
    [unit] = document.units
    assert unit.address == "row 2"
    assert unit.text == "site: North | energy_kwh: 1.234,5"
    assert unit.source == "csv_row"
    assert unit.business_id is None
    assert unit.flags == frozenset()


@pytest.mark.parametrize("delimiter", [";", ",", "\t"])
def test_each_delimiter_is_detected(tmp_path: Path, delimiter: str) -> None:
    lines = [("site", "year", "value"), ("North", "2024", "12"), ("South", "2025", "7")]
    document = extract_text(tmp_path, "\n".join(delimiter.join(line) for line in lines) + "\n")

    assert [unit.address for unit in document.units] == ["row 2", "row 3"]
    assert document.units[0].text == "site: North | year: 2024 | value: 12"
    assert document.units[1].text == "site: South | year: 2025 | value: 7"


def test_the_most_frequent_delimiter_of_the_header_wins(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "name, remark;year;value\nA, b;2024;1,5\n")

    assert document.units[0].text == "name, remark: A, b | year: 2024 | value: 1,5"


def test_a_delimiter_inside_quotes_is_not_counted_or_split(tmp_path: Path) -> None:
    document = extract_text(tmp_path, '"a,b,c,d";x\n"1,2";3\n')

    assert document.units[0].text == "a,b,c,d: 1,2 | x: 3"


def test_a_quoted_field_may_hold_a_line_break(tmp_path: Path) -> None:
    document = extract_text(tmp_path, 'id;note\n1;"first line\nsecond line"\n2;plain\n')

    assert [unit.address for unit in document.units] == ["row 2", "row 3"]
    assert document.units[0].text == "id: 1 | note: first line second line"


def test_blank_rows_are_skipped_but_record_numbers_are_kept(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "a;b\n\n1;2\n ; \n3;4\n")

    assert [(unit.address, unit.text) for unit in document.units] == [
        ("row 3", "a: 1 | b: 2"),
        ("row 5", "a: 3 | b: 4"),
    ]


def test_empty_cells_are_left_out_of_the_text(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "a;b;c\n1;;3\n")

    assert document.units[0].text == "a: 1 | c: 3"


def test_utf8_bom_is_removed(tmp_path: Path) -> None:
    document = extract_bytes(tmp_path, b"\xef\xbb\xbfsite;value\nNorth;1\n")

    assert document.units[0].text == "site: North | value: 1"


def test_windows_1252_file(tmp_path: Path) -> None:
    document = extract_bytes(tmp_path, "site;énergie\nGent;12\n".encode("cp1252"))

    assert document.units[0].text == "site: Gent | énergie: 12"


def test_windows_1252_bytes_that_are_undefined_still_decode(tmp_path: Path) -> None:
    document = extract_bytes(tmp_path, b"site;note\nGent;a\x81b\n")

    assert len(document.units) == 1


def test_utf16_with_a_byte_order_mark(tmp_path: Path) -> None:
    document = extract_bytes(tmp_path, "site;waarde\nGent;12\n".encode("utf-16"))

    assert document.units[0].text == "site: Gent | waarde: 12"


def test_header_only_file_has_no_units_and_no_error(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "a;b")

    assert document.units == ()


def test_a_file_of_only_blank_lines_has_no_units(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "\n\n;;\n")

    assert document.units == ()


def test_rows_longer_than_the_header_get_numbered_columns(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "a;b\n1;2;3;4\n")

    assert document.units[0].text == "a: 1 | b: 2 | column 3: 3 | column 4: 4"


def test_an_empty_header_name_becomes_a_numbered_column(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "a;;c\n1;2;3\n")

    assert document.units[0].text == "a: 1 | column 2: 2 | c: 3"


def test_values_are_trimmed_and_inner_whitespace_collapsed(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "a;b\n  x   y ; 1 \n")

    assert document.units[0].text == "a: x y | b: 1"


@pytest.mark.parametrize("newline", ["\r\n", "\r", "\n"])
def test_every_line_ending_gives_the_same_rows(tmp_path: Path, newline: str) -> None:
    document = extract_text(tmp_path, f"a;b{newline}1;2{newline}3;4{newline}")

    assert [(unit.address, unit.text) for unit in document.units] == [
        ("row 2", "a: 1 | b: 2"),
        ("row 3", "a: 3 | b: 4"),
    ]


def test_a_single_column_file(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "comment\nfirst\nsecond\n")

    assert [unit.text for unit in document.units] == ["comment: first", "comment: second"]


def test_a_very_long_field_is_not_an_error(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "a;b\n" + "x" * 500_000 + ";1\n")

    assert len(document.units[0].text) > 500_000


def test_a_csv_is_counted_in_the_report(tmp_path: Path) -> None:
    (tmp_path / "a.csv").write_bytes(b"a;b\n1;2\n")
    (tmp_path / "B.CSV").write_bytes(b"a;b\n3;4\n")

    result = extract_dataroom(tmp_path, Settings(), logging.getLogger("test-csv"))

    assert [document.path for document in result.documents] == ["B.CSV", "a.csv"]
    assert result.report.unsupported == ()
    assert "csv 2" in result.report.summary_line()


def test_the_same_file_always_gives_the_same_units(tmp_path: Path) -> None:
    data = b"site;kwh\nNorth;1\nSouth;2\n"
    first = extract_bytes(tmp_path, data)
    second = extract_bytes(tmp_path, data)

    assert first == second


def test_the_header_is_the_first_non_blank_line(tmp_path: Path) -> None:
    document = extract_text(tmp_path, "\n;;\na;b\n1;2\n")

    assert [(unit.address, unit.text) for unit in document.units] == [("row 4", "a: 1 | b: 2")]


def test_an_unclosed_quote_reads_to_the_end_of_the_file(tmp_path: Path) -> None:
    document = extract_text(tmp_path, 'a;b\n1;"2\n3;4\n')

    assert len(document.units) == 1
    assert document.units[0].text.startswith("a: 1 | b: 2")


@pytest.mark.parametrize("delimiter", [",", "\t"])
def test_the_delimiter_comes_from_the_header_even_after_blank_lines(
    tmp_path: Path, delimiter: str
) -> None:
    document = extract_text(tmp_path, f"\n \na{delimiter}b\n1{delimiter}2\n")

    assert [(unit.address, unit.text) for unit in document.units] == [("row 4", "a: 1 | b: 2")]


@pytest.mark.parametrize(
    "content",
    [
        b"\x89PNG\r\n\x1a\n" + b"\x00" * 20,
        b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n",
        b"PK\x03\x04" + b"\x00" * 20,
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 20,
        b"a;b\x00\x00\x00\n1;2\n",
    ],
)
def test_a_file_that_is_not_text_is_an_error(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "a.csv").write_bytes(content)

    result = extract_dataroom(tmp_path, Settings(), logging.getLogger("test-csv"))

    assert result.documents == ()
    assert [(error.path, error.cause) for error in result.report.errors] == [
        ("a.csv", "not a text file")
    ]


def test_utf32_with_a_byte_order_mark_is_read_as_utf32(tmp_path: Path) -> None:
    document = extract_bytes(tmp_path, "site;waarde\nGent;12\n".encode("utf-32"))

    assert document.units[0].text == "site: Gent | waarde: 12"
