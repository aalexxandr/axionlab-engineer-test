import datetime
import logging
import time
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from openpyxl.comments import Comment
from xlsx import replace_member, save, store_empty_text_result, store_formula_values

from esgcheck.documents import FORMULA_RECOMPUTED, FORMULA_UNRESOLVED, HIDDEN_SHEET, Document
from esgcheck.extract import extract_dataroom
from esgcheck.settings import Settings


def extract_one(root: Path) -> Document:
    result = extract_dataroom(root, Settings(), logging.getLogger("test-xlsx"))
    assert result.report.errors == ()
    [document] = result.documents
    return document


def test_row_text_and_address(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "Data"
    sheet["A4"] = "Waste"
    sheet["C4"] = 1250
    save(workbook, tmp_path / "a.xlsx")

    document = extract_one(tmp_path)

    assert document.kind == "xlsx"
    [unit] = document.units
    assert unit.address == "Data!4"
    assert unit.text == "A4: Waste | C4: 1250"
    assert unit.source == "cell"
    assert unit.flags == frozenset()


def test_empty_rows_are_skipped(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = "first"
    sheet["A3"] = "third"
    sheet["B2"] = None
    save(workbook, tmp_path / "a.xlsx")

    document = extract_one(tmp_path)

    assert [unit.address for unit in document.units] == ["Sheet!1", "Sheet!3"]


def test_every_sheet_is_read_in_order_and_hidden_sheets_are_flagged(tmp_path: Path) -> None:
    workbook = Workbook()
    main = workbook.active
    assert main is not None
    main.title = "Main"
    main["A1"] = "visible row"
    extra = workbook.create_sheet("Extra")
    extra["A1"] = "hidden row"
    extra.sheet_state = "hidden"
    deep = workbook.create_sheet("Deep")
    deep["A1"] = "very hidden row"
    deep.sheet_state = "veryHidden"
    save(workbook, tmp_path / "a.xlsx")

    document = extract_one(tmp_path)

    assert [unit.address for unit in document.units] == ["Main!1", "Extra!1", "Deep!1"]
    assert document.units[0].flags == frozenset()
    assert document.units[1].flags == frozenset({HIDDEN_SHEET})
    assert document.units[2].flags == frozenset({HIDDEN_SHEET})


def test_sheet_with_no_cells_gives_no_units(tmp_path: Path) -> None:
    workbook = Workbook()
    save(workbook, tmp_path / "a.xlsx")

    assert extract_one(tmp_path).units == ()


def test_cells_come_in_column_order(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["C2"] = "third"
    sheet["A2"] = "first"
    sheet["AA2"] = "far"
    save(workbook, tmp_path / "a.xlsx")

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A2: first | C2: third | AA2: far"


def one_row_text(tmp_path: Path, **cells: Any) -> str:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for coordinate, value in cells.items():
        sheet[coordinate] = value
    save(workbook, tmp_path / "a.xlsx")
    [unit] = extract_one(tmp_path).units
    return unit.text


def test_whole_numbers_have_no_decimal_part(tmp_path: Path) -> None:
    text = one_row_text(tmp_path, A1=1250, B1=1250.0, C1=-3, D1=0)

    assert text == "A1: 1250 | B1: 1250 | C1: -3 | D1: 0"


def test_decimals_use_a_dot_and_no_grouping(tmp_path: Path) -> None:
    text = one_row_text(tmp_path, A1=0.25, B1=1234567.891, C1=-0.5, D1=1e-07)

    assert text == "A1: 0.25 | B1: 1234567.891 | C1: -0.5 | D1: 0.0000001"


def test_large_whole_float_keeps_all_digits(tmp_path: Path) -> None:
    text = one_row_text(tmp_path, A1=8359426.0, B1=12345678901234.0, C1=1e16, D1=-2.5e20)

    assert (
        text
        == "A1: 8359426 | B1: 12345678901234 | C1: 10000000000000000 | D1: -250000000000000000000"
    )


def test_dates_are_iso_and_datetimes_keep_the_time(tmp_path: Path) -> None:
    text = one_row_text(
        tmp_path,
        C2=datetime.datetime(2024, 3, 31),
        D2=datetime.datetime(2024, 3, 31, 14, 5),
        E2=datetime.date(2025, 1, 2),
        F2=datetime.datetime(2024, 3, 31, 14, 5, 9),
    )

    assert text == (
        "C2: 2024-03-31 | D2: 2024-03-31 14:05 | E2: 2025-01-02 | F2: 2024-03-31 14:05:09"
    )


def test_booleans_are_upper_case_words(tmp_path: Path) -> None:
    assert one_row_text(tmp_path, A1=True, B1=False) == "A1: TRUE | B1: FALSE"


def test_text_is_trimmed_and_line_breaks_become_spaces(tmp_path: Path) -> None:
    text = one_row_text(tmp_path, A1="  Scope 1\nand  2 \r\n total ")

    assert text == "A1: Scope 1 and 2 total"


def test_blank_text_cells_count_as_empty(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = "   "
    sheet["B1"] = "\n"
    save(workbook, tmp_path / "a.xlsx")

    assert extract_one(tmp_path).units == ()


def test_error_values_are_kept_as_text(tmp_path: Path) -> None:
    assert one_row_text(tmp_path, A1="#DIV/0!") == "A1: #DIV/0!"


def test_comment_is_added_after_its_cell(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A5"] = "Hours"
    sheet["B5"] = 12
    sheet["B5"].comment = Comment("estimated\nby HR", "author")
    sheet["C5"] = "next"
    save(workbook, tmp_path / "a.xlsx")

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A5: Hours | B5: 12 [comment B5: estimated by HR] | C5: next"


def test_comment_on_an_empty_cell_still_gives_a_unit(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["D9"].comment = Comment("see note", "author")
    save(workbook, tmp_path / "a.xlsx")

    [unit] = extract_one(tmp_path).units

    assert unit.address == "Sheet!9"
    assert unit.text == "[comment D9: see note]"


def formula_workbook(tmp_path: Path) -> Path:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = 10
    sheet["B1"] = 20
    sheet["C1"] = "=A1+B1"
    return save(workbook, tmp_path / "a.xlsx")


def test_stored_formula_value_is_used_and_not_flagged(tmp_path: Path) -> None:
    path = formula_workbook(tmp_path)
    store_formula_values(path, 1, {"C1": 30})

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A1: 10 | B1: 20 | C1: 30"
    assert unit.flags == frozenset()


def test_stored_value_wins_over_what_the_formula_would_give(tmp_path: Path) -> None:
    path = formula_workbook(tmp_path)
    store_formula_values(path, 1, {"C1": 31.5})

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A1: 10 | B1: 20 | C1: 31.5"


def recompute_text(tmp_path: Path, formula: str, **cells: Any) -> tuple[str, frozenset[str]]:
    """Row 2 holds the formula in C2; A1, B1 are 10 and 20; `Other data`!A1 is 7."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = 10
    sheet["B1"] = 20
    sheet["C2"] = formula
    for coordinate, value in cells.items():
        sheet[coordinate] = value
    other = workbook.create_sheet("Other data")
    other["A1"] = 7
    save(workbook, tmp_path / "a.xlsx")
    units = extract_one(tmp_path).units
    [unit] = [unit for unit in units if unit.address == "Sheet!2"]
    return unit.text.split("C2: ", 1)[1], unit.flags


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("=SUM(A1:B1)", "30"),
        ("=A1+B1*2", "50"),
        ("=(A1+B1)*2", "60"),
        ("=-A1+B1", "10"),
        ("=A1/4", "2.5"),
        ("=B1/A1", "2"),
        ("=AVERAGE(A1:B1)", "15"),
        ("=MIN(A1,B1,5)", "5"),
        ("=MAX(A1:B1)", "20"),
        ("=SUM(A1:B1)/2", "15"),
        ("=$A$1+B1", "30"),
        ("=SUM(A1:B1,MAX(A1,B1))", "50"),
        ("=1.5+2", "3.5"),
        ("=A1-B1-3", "-13"),
        ("=8/4/2", "1"),
        ("='Other data'!A1+1", "8"),
        ("=SUM('Other data'!A1:A1,A1)", "17"),
        ("=A1+Z9", "10"),
        ("=SUM(A1:B2)", "30"),
    ],
)
def test_formula_without_a_stored_value_is_recomputed(
    tmp_path: Path, formula: str, expected: str
) -> None:
    text, flags = recompute_text(tmp_path, formula)

    assert text == expected
    assert flags == frozenset({FORMULA_RECOMPUTED})


def test_text_in_a_range_is_ignored_by_sum_but_not_by_arithmetic(tmp_path: Path) -> None:
    text, flags = recompute_text(tmp_path, "=SUM(A1:B1)", B1="n/a")
    assert (text, flags) == ("10", frozenset({FORMULA_RECOMPUTED}))

    text, flags = recompute_text(tmp_path, "=A1+B1", B1="n/a")
    assert (text, flags) == ("=A1+B1", frozenset({FORMULA_UNRESOLVED}))


@pytest.mark.parametrize(
    "formula",
    [
        "=VLOOKUP(A1,D1:E9,2)",
        "=IF(A1>5,1,2)",
        "=A1^2",
        "=A1/0",
        "=A1/(B1-20)",
        "=A1+",
        "=SUM(A1:B1",
        "=A1&B1",
        "=NOSUCH(A1)",
        "=AVERAGE(D5:D6)",
        "=Missing!A1+1",
        "=C2+1",
    ],
)
def test_formula_that_cannot_be_recomputed_stays_unresolved(tmp_path: Path, formula: str) -> None:
    text, flags = recompute_text(tmp_path, formula)

    assert text == formula
    assert flags == frozenset({FORMULA_UNRESOLVED})


def test_chains_of_formulas_are_recomputed_and_stored_values_are_trusted(
    tmp_path: Path,
) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = 10
    sheet["B1"] = 20
    sheet["C1"] = "=A1+B1"
    sheet["D1"] = "=C1*2"
    sheet["E1"] = "=D1+1"
    save(workbook, tmp_path / "a.xlsx")
    store_formula_values(tmp_path / "a.xlsx", 1, {"D1": 1000})

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A1: 10 | B1: 20 | C1: 30 | D1: 1000 | E1: 1001"
    assert unit.flags == frozenset({FORMULA_RECOMPUTED})


def test_two_formulas_that_refer_to_each_other_are_unresolved(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = "=B1"
    sheet["B1"] = "=A1"
    save(workbook, tmp_path / "a.xlsx")

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A1: =B1 | B1: =A1"
    assert unit.flags == frozenset({FORMULA_UNRESOLVED})


def business_id(tmp_path: Path, **cells: Any) -> str | None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for coordinate, value in cells.items():
        sheet[coordinate] = value
    save(workbook, tmp_path / "a.xlsx")
    [unit] = extract_one(tmp_path).units
    return unit.business_id


def test_identifier_alone_in_the_first_cell(tmp_path: Path) -> None:
    assert business_id(tmp_path, A7="2.3.1", B7="Scope 1 emissions") == "2.3.1"


def test_identifier_with_a_letter_prefix(tmp_path: Path) -> None:
    assert business_id(tmp_path, A9="T.4") == "T.4"
    assert business_id(tmp_path, A9="T.4", B9="x") == "T.4"


def test_identifier_followed_by_a_label_in_the_same_cell(tmp_path: Path) -> None:
    assert business_id(tmp_path, A3="1.2.5 Board composition") == "1.2.5"
    assert business_id(tmp_path, A3="T.3 supplementary table") == "T.3"


def test_numbers_and_short_numeric_labels_are_not_identifiers(tmp_path: Path) -> None:
    assert business_id(tmp_path, A2=1.5, B2="1.5 kg") is None
    assert business_id(tmp_path, A2=1.5) is None
    assert business_id(tmp_path, A2="1.5 kg") is None


def test_identifier_in_the_second_non_empty_cell_counts(tmp_path: Path) -> None:
    assert business_id(tmp_path, B4="4.1.2", C4="Female directors") == "4.1.2"
    assert business_id(tmp_path, A4="Section", B4="4.1.2") == "4.1.2"
    assert business_id(tmp_path, A4=7, B4="4.1.2") == "4.1.2"


def test_identifier_in_the_third_non_empty_cell_does_not_count(tmp_path: Path) -> None:
    assert business_id(tmp_path, A4="Section", B4="Total", C4="4.1.2") is None


def test_text_that_only_looks_like_a_date_or_a_code_is_not_an_identifier(tmp_path: Path) -> None:
    assert business_id(tmp_path, A1="12.03.2024 signed") is None
    assert business_id(tmp_path, A1="Q3 results") is None
    assert business_id(tmp_path, A1="ISO 14001") is None
    assert business_id(tmp_path, A1="v2.1.0.5.7") is None
    assert business_id(tmp_path, A1="1.2.3.4.5") == "1.2.3.4.5"


def test_dotted_text_without_a_following_space_is_not_a_prefix(tmp_path: Path) -> None:
    assert business_id(tmp_path, A1="4.1.2.Female directors") is None


def test_a_formula_result_is_not_an_identifier(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = '="4.1.2"'
    save(workbook, tmp_path / "a.xlsx")

    [unit] = extract_one(tmp_path).units

    assert unit.business_id is None


def test_rows_without_an_identifier_have_none(tmp_path: Path) -> None:
    assert business_id(tmp_path, A1="Waste", B1=12) is None


def test_deep_chain_of_formulas_without_stored_values_is_recomputed(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for row in range(1, 400):
        sheet[f"A{row}"] = f"=A{row + 1}+1"
    sheet["A400"] = 1
    save(workbook, tmp_path / "a.xlsx")

    document = extract_one(tmp_path)

    assert len(document.units) == 400
    assert document.units[0].text == "A1: 400"
    assert document.units[398].text == "A399: 2"
    assert document.units[0].flags == frozenset({FORMULA_RECOMPUTED})


def test_a_formula_chain_that_cannot_be_unwound_never_loses_the_workbook(
    tmp_path: Path,
) -> None:
    # Cells depend on each other in an order that zigzags across the sheet.
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    order = [row for pair in zip(range(1, 101), range(200, 100, -1), strict=True) for row in pair]
    for current, following in zip(order, order[1:], strict=False):
        sheet[f"A{current}"] = f"=A{following}+1"
    sheet[f"A{order[-1]}"] = 1
    save(workbook, tmp_path / "a.xlsx")

    document = extract_one(tmp_path)

    assert len(document.units) == 200
    for unit in document.units:
        assert unit.flags in (
            frozenset({FORMULA_RECOMPUTED}),
            frozenset({FORMULA_UNRESOLVED}),
            frozenset(),
        )


def test_a_huge_range_is_limited_to_the_used_area_of_the_sheet(tmp_path: Path) -> None:
    workbook = Workbook()
    data = workbook.active
    assert data is not None
    data.title = "Data"
    data["A1"] = 10
    data["B2"] = 20
    calc = workbook.create_sheet("Calc")
    calc["A1"] = "=SUM(Data!A1:XFD1048576)"
    calc["A2"] = "=MAX(Data!A1:A1048576)"
    save(workbook, tmp_path / "a.xlsx")

    started = time.monotonic()
    document = extract_one(tmp_path)

    assert time.monotonic() - started < 5.0
    assert [unit.text for unit in document.units if unit.address.startswith("Calc")] == [
        "A1: 30",
        "A2: 10",
    ]


def test_identifier_is_looked_for_in_the_first_two_text_cells(tmp_path: Path) -> None:
    assert business_id(tmp_path, A4=2024, B4="Total", C4="4.1.2") == "4.1.2"
    assert business_id(tmp_path, A4=2024, B4=7, C4="4.1.2") == "4.1.2"
    assert business_id(tmp_path, A4="Total", B4="Sum", C4="4.1.2") is None


def test_sparse_cells_far_apart_do_not_make_the_sheet_huge(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = "x"
    sheet["T1048576"] = 1
    sheet["XFD500000"] = 2
    save(workbook, tmp_path / "a.xlsx")

    started = time.monotonic()
    document = extract_one(tmp_path)

    assert time.monotonic() - started < 10.0
    assert [unit.address for unit in document.units] == ["Sheet!1", "Sheet!500000", "Sheet!1048576"]


def test_a_formula_with_a_stored_empty_result_uses_that_result(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = 1
    sheet["B1"] = '=IF(A1=1,"","x")'
    sheet["C1"] = "=A1+1"
    save(workbook, tmp_path / "a.xlsx")
    store_empty_text_result(tmp_path / "a.xlsx", 1, "B1")

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A1: 1 | C1: 2"
    assert unit.flags == frozenset({FORMULA_RECOMPUTED})


def formula_next_to_values(tmp_path: Path, formula: str) -> Document:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = 5
    sheet["B1"] = 7
    sheet["A2"] = "row two"
    sheet["C1"] = formula
    save(workbook, tmp_path / "a.xlsx")
    return extract_one(tmp_path)


@pytest.mark.parametrize(
    "formula",
    [
        "=" + "(" * 300 + "1" + ")" * 300,
        "=" + "-" * 3000 + "B1",
        "=" + "SUM(" * 400 + "1" + ")" * 400,
        "=" + "1+" * 5000 + "1",
    ],
)
def test_a_pathologically_nested_formula_only_loses_itself(tmp_path: Path, formula: str) -> None:
    document = formula_next_to_values(tmp_path, formula)

    assert [unit.address for unit in document.units] == ["Sheet!1", "Sheet!2"]
    assert document.units[0].text.startswith("A1: 5 | B1: 7 | C1: ")
    assert document.units[1].text == "A2: row two"


def test_damaged_xml_inside_a_valid_archive_is_a_damaged_file(tmp_path: Path) -> None:
    for name, member, data in [
        ("sheet", "xl/worksheets/sheet1.xml", b"<worksheet><sheetData><row"),
        ("book", "xl/workbook.xml", b"this is not xml"),
        ("styles", "xl/styles.xml", b"<styleSheet"),
    ]:
        folder = tmp_path / name
        workbook = Workbook()
        workbook.active["A1"] = "text"  # type: ignore[index]
        path = save(workbook, folder / "a.xlsx")
        replace_member(path, member, data)

        result = extract_dataroom(folder, Settings(), logging.getLogger("test-xlsx"))

        assert [(e.path, e.cause) for e in result.report.errors] == [("a.xlsx", "damaged file")], (
            name
        )


def test_a_sum_over_ten_thousand_rows_without_stored_values_is_fast(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for row in range(1, 10001):
        sheet[f"A{row}"] = row
    sheet["C1"] = "=SUM(A1:A10000)"
    sheet["C2"] = "=SUM(A1:A5000)"
    save(workbook, tmp_path / "a.xlsx")

    started = time.monotonic()
    document = extract_one(tmp_path)

    assert time.monotonic() - started < 10.0
    assert document.units[0].text == "A1: 1 | C1: 50005000"
    assert document.units[1].text == "A2: 2 | C2: 12502500"


def test_one_formula_per_row_over_eight_thousand_rows_is_fast(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    for row in range(1, 8001):
        sheet[f"A{row}"] = row
        sheet[f"B{row}"] = f"=A{row}*2"
    save(workbook, tmp_path / "a.xlsx")

    started = time.monotonic()
    document = extract_one(tmp_path)

    assert time.monotonic() - started < 10.0
    assert document.units[7999].text == "A8000: 8000 | B8000: 16000"


def test_a_reversed_range_is_the_same_range(tmp_path: Path) -> None:
    text, _ = recompute_text(tmp_path, "=SUM(B1:A1)")

    assert text == "30"


@pytest.mark.parametrize("formula", ["=1e308*10", "=1e999", "=A1*1e308*1e308"])
def test_a_result_that_overflows_is_unresolved(tmp_path: Path, formula: str) -> None:
    text, flags = recompute_text(tmp_path, formula)

    assert text == formula
    assert flags == frozenset({FORMULA_UNRESOLVED})


def test_very_large_whole_floats_show_their_shortest_decimal_form(tmp_path: Path) -> None:
    assert (
        one_row_text(tmp_path, A1=1e30, B1=2.5e-9)
        == "A1: 1000000000000000000000000000000 | B1: 0.0000000025"
    )


def test_an_empty_comment_adds_nothing(tmp_path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = 3
    sheet["A1"].comment = Comment("  \n ", "author")
    sheet["B1"] = 4
    sheet["B1"].comment = Comment("", "author")
    save(workbook, tmp_path / "a.xlsx")

    [unit] = extract_one(tmp_path).units

    assert unit.text == "A1: 3 | B1: 4"


def test_non_ascii_digits_are_not_identifiers(tmp_path: Path) -> None:
    assert business_id(tmp_path, A1="\u0664.\u0661") is None
    assert business_id(tmp_path, A1="\uff14.\uff11.\uff12 label") is None


def test_office_lock_files_are_skipped_like_hidden_files(tmp_path: Path) -> None:
    workbook = Workbook()
    workbook.active["A1"] = "x"  # type: ignore[index]
    save(workbook, tmp_path / "real.xlsx")
    (tmp_path / "~$real.xlsx").write_bytes(b"\x00" * 165)

    result = extract_dataroom(tmp_path, Settings(), logging.getLogger("test-xlsx"))

    assert [document.path for document in result.documents] == ["real.xlsx"]
    assert result.report.errors == ()
    assert result.report.unsupported == ()


def test_identifier_followed_by_a_non_breaking_space_is_still_an_identifier(tmp_path: Path) -> None:
    assert business_id(tmp_path, A1="1.2.3\u00a0Total") == "1.2.3"
    assert business_id(tmp_path, A1="1.2.3\u202fTotal") == "1.2.3"
