"""The outline of a table document, built by code from the extracted units."""

import logging
from pathlib import Path

from openpyxl import Workbook
from xlsx import save

from esgcheck.catalogue.outline import SheetOutline, build_outline
from esgcheck.documents import HIDDEN_SHEET, Document, Unit
from esgcheck.extract import extract_dataroom
from esgcheck.settings import Settings


def cell(
    address: str, text: str = "x", business_id: str | None = None, hidden: bool = False
) -> Unit:
    flags = frozenset({HIDDEN_SHEET}) if hidden else frozenset()
    return Unit(address, text, "cell", business_id=business_id, flags=flags)


def document(kind: str, units: list[Unit]) -> Document:
    return Document("a." + kind, "0" * 64, kind, tuple(units))  # type: ignore[arg-type]


def test_workbook_outline_from_a_real_workbook(tmp_path: Path) -> None:
    workbook = Workbook()
    main = workbook.active
    assert main is not None
    main.title = "Main"
    for row in range(1, 41):
        main.cell(row=row, column=2, value=f"line {row}")
    main["A1"] = "0.1"
    main["A40"] = "4.2.7"
    notes = workbook.create_sheet("Notes")
    for row in range(1, 4):
        notes.cell(row=row, column=1, value=f"note {row}")
    notes.sheet_state = "hidden"
    save(workbook, tmp_path / "room" / "data.xlsx")

    [loaded] = extract_dataroom(tmp_path / "room", Settings(), logging.getLogger("t")).documents

    assert build_outline(loaded) == (
        SheetOutline("Main", 40, False, "0.1", "4.2.7"),
        SheetOutline("Notes", 3, True, None, None),
    )


def test_first_and_last_business_number_follow_the_order_of_the_rows() -> None:
    units = [cell("S!1", business_id="4.1"), cell("S!2"), cell("S!3", business_id="0.2")]

    assert build_outline(document("xlsx", units)) == (SheetOutline("S", 3, False, "4.1", "0.2"),)


def test_a_sheet_without_business_numbers_has_none() -> None:
    assert build_outline(document("xlsx", [cell("S!1"), cell("S!2")])) == (
        SheetOutline("S", 2, False, None, None),
    )


def test_a_single_business_number_is_both_first_and_last() -> None:
    assert build_outline(document("xlsx", [cell("S!1"), cell("S!2", business_id="T.3")])) == (
        SheetOutline("S", 2, False, "T.3", "T.3"),
    )


def test_sheets_keep_their_order_and_a_hidden_flag_marks_the_sheet() -> None:
    units = [cell("B!1"), cell("A!1", hidden=True), cell("A!2", hidden=True), cell("B!2")]

    assert build_outline(document("xlsx", units)) == (
        SheetOutline("B", 2, False, None, None),
        SheetOutline("A", 2, True, None, None),
    )


def test_a_sheet_name_with_an_exclamation_mark_is_kept_whole() -> None:
    assert build_outline(document("xlsx", [cell("Q1!draft!7")])) == (
        SheetOutline("Q1!draft", 1, False, None, None),
    )


def test_a_sheet_with_no_rows_is_not_in_the_outline(tmp_path: Path) -> None:
    workbook = Workbook()
    main = workbook.active
    assert main is not None
    main.title = "Full"
    main["A1"] = "text"
    workbook.create_sheet("Empty")
    save(workbook, tmp_path / "room" / "data.xlsx")

    [loaded] = extract_dataroom(tmp_path / "room", Settings(), logging.getLogger("t")).documents

    assert build_outline(loaded) == (SheetOutline("Full", 1, False, None, None),)


def test_a_csv_file_has_one_entry_for_all_its_rows() -> None:
    units = [Unit(f"row {number}", "a: 1", "csv_row") for number in range(1, 6)]

    assert build_outline(document("csv", units)) == (SheetOutline("rows", 5, False, None, None),)


def test_a_pdf_has_no_outline() -> None:
    assert build_outline(document("pdf", [Unit("page 1", "text", "text_layer")])) is None


def test_a_table_without_rows_has_an_empty_outline() -> None:
    assert build_outline(document("csv", [])) == ()
