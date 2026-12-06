"""Excel extraction with openpyxl: one unit per non-empty row."""

import datetime
import io
import re
from decimal import Decimal

from openpyxl import Workbook, load_workbook
from openpyxl.cell import Cell, MergedCell
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.worksheet.worksheet import Worksheet

from esgcheck.documents import (
    FORMULA_RECOMPUTED,
    FORMULA_UNRESOLVED,
    HIDDEN_SHEET,
    ExtractionError,
    Unit,
)
from esgcheck.extract.formulas import FormulaError, evaluate
from esgcheck.settings import Settings

# An encrypted workbook is an OLE2 compound file, not a ZIP archive like a normal .xlsx.
_OLE2_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")

# Each part of a business number is at most three characters; this keeps dates such as
# `12.03.2024` from being taken for one.
_IDENTIFIER = r"(?:[A-Za-z]{1,3}|\d{1,3})(?:\.\d{1,3})+"
_WHOLE_CELL = re.compile(_IDENTIFIER, re.ASCII)
_LEADING = re.compile(rf"({_IDENTIFIER})[\s\u00a0\u202f]", re.ASCII)

# A chain of formulas that refer to later formulas is followed this deep at most; deeper
# chains are left unresolved instead of exhausting the Python stack.
_MAX_DEPTH = 40


class _TooDeep(FormulaError):
    """A chain of formulas is too long to follow from this cell."""


def _render(value: object) -> str:
    """One written form for every kind of cell value; an empty text means an empty cell."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if value == 0:
            return "0"
        return format(Decimal(repr(value)).normalize(), "f")
    if isinstance(value, datetime.datetime):
        if value.time() == datetime.time(0):
            return value.date().isoformat()
        return value.strftime("%Y-%m-%d %H:%M:%S" if value.second else "%Y-%m-%d %H:%M")
    if isinstance(value, datetime.date | datetime.time):
        return value.isoformat()
    return " ".join(str(value).split())


def _business_id(texts: list[str]) -> str | None:
    """The identifier (`4.1.2`, `T.3`) that labels a row, looked for in its first two texts.

    A text qualifies when it is an identifier, or starts with one and a space; in the second
    case the identifier needs two dots or a letter prefix (so `1.5 kg` does not qualify).
    """
    for text in texts[:2]:
        if _WHOLE_CELL.fullmatch(text):
            return text
        leading = _LEADING.match(text)
        if leading and (leading.group(1).count(".") >= 2 or leading.group(1)[0].isalpha()):
            return leading.group(1)
    return None


def _formula_text(value: object) -> str:
    """The text of a formula cell value (`=A1+B1`), also for array formulas."""
    return value if isinstance(value, str) else str(getattr(value, "text", ""))


def _cell_at(sheet: Worksheet, coordinate: str) -> Cell | MergedCell | None:
    """The cell at a coordinate if it exists; looking at an empty cell does not create it."""
    return sheet._cells.get(coordinate_to_tuple(coordinate))


def _filled_rows(sheet: Worksheet) -> list[tuple[Cell | MergedCell, ...]]:
    """The rows of the cells that exist in a sheet, in order.

    `iter_rows` visits every position up to the last used row and column, so a single stray
    cell far away would make it build millions of empty cells.
    """
    rows: dict[int, list[tuple[int, Cell | MergedCell]]] = {}
    for (row, column), cell in sheet._cells.items():
        rows.setdefault(row, []).append((column, cell))
    return [
        tuple(cell for _, cell in sorted(rows[row], key=lambda item: item[0]))
        for row in sorted(rows)
    ]


class _Workbook:
    """Cell values of one workbook: stored results first, recomputed ones where missing."""

    def __init__(self, formulas: Workbook, stored: Workbook) -> None:
        self._formulas = formulas
        self._stored = stored
        self._active: set[tuple[str, str]] = set()
        self._done: dict[tuple[str, str], float | None] = {}

    def _sheet(self, sheet: str) -> Worksheet:
        if sheet not in self._formulas.sheetnames:
            raise FormulaError(f"no sheet {sheet!r}")
        worksheet = self._formulas[sheet]
        assert isinstance(worksheet, Worksheet)
        return worksheet

    def existing(self, sheet: str, left: int, top: int, right: int, bottom: int) -> list[str]:
        cells = self._sheet(sheet)._cells  # the cells that exist, keyed by (row, column)
        if (right - left + 1) * (bottom - top + 1) <= len(cells):
            keys = [
                (row, column)
                for row in range(top, bottom + 1)
                for column in range(left, right + 1)
                if (row, column) in cells
            ]
        else:
            keys = [key for key in cells if top <= key[0] <= bottom and left <= key[1] <= right]
        return [f"{get_column_letter(column)}{row}" for row, column in sorted(keys)]

    def value(self, sheet: str, coordinate: str) -> object:
        """The value of a cell as a formula would see it."""
        cell = _cell_at(self._sheet(sheet), coordinate)
        if cell is None:
            return None
        if cell.data_type != "f":
            return cell.value
        stored = self.stored(sheet, coordinate)
        if stored is not None:
            return stored
        result = self._resolve(sheet, coordinate)
        if result is None:
            raise FormulaError("unresolved formula")
        return result

    def stored(self, sheet: str, coordinate: str) -> object:
        """The result stored in the file for a formula cell, or None when none was stored.

        Excel stores the result of a formula that gives an empty text as an empty string value,
        which reads as None; it is told apart from "no result" by the cell's data type.
        """
        cell = _cell_at(self._stored[sheet], coordinate)
        if cell is None:
            return None
        if cell.value is None and cell.data_type in ("s", "str"):
            return ""
        return cell.value

    def recompute(self, sheet: str, coordinate: str) -> float | None:
        """The recomputed result of a formula cell, or None when it cannot be recomputed."""
        try:
            return self._resolve(sheet, coordinate)
        except _TooDeep:
            return None

    def warm_up(self) -> None:
        """Resolve formulas from the end of each sheet, so that chains that refer to later
        cells are already known when an earlier cell needs them."""
        for name in reversed(self._formulas.sheetnames):
            for row in reversed(_filled_rows(self._sheet(name))):
                for cell in reversed(row):
                    if cell.data_type == "f" and self.stored(name, cell.coordinate) is None:
                        self.recompute(name, cell.coordinate)

    def _resolve(self, sheet: str, coordinate: str) -> float | None:
        key = (sheet, coordinate)
        if key in self._done:
            return self._done[key]
        if key in self._active:
            raise FormulaError("formulas that refer to each other")
        if len(self._active) >= _MAX_DEPTH:
            raise _TooDeep("chain of formulas too long")
        self._active.add(key)
        try:
            formula = _formula_text(self._formulas[sheet][coordinate].value)
            result: float | None = evaluate(formula, sheet, self)
        except _TooDeep:
            raise
        except RecursionError:
            raise _TooDeep("formula too deeply nested") from None
        except FormulaError:
            result = None
        finally:
            self._active.discard(key)
        self._done[key] = result
        return result


def _cell_part(
    cell: Cell | MergedCell, sheet: str, workbook: _Workbook
) -> tuple[str, frozenset[str]]:
    """The text of one cell with its comment, and the flags it puts on the row."""
    if isinstance(cell, MergedCell):
        return "", frozenset()
    flags: frozenset[str] = frozenset()
    if cell.data_type == "f":
        stored = workbook.stored(sheet, cell.coordinate)
        if stored is not None:
            text = _render(stored)
        else:
            result = workbook.recompute(sheet, cell.coordinate)
            if result is None:
                text, flags = _formula_text(cell.value), frozenset({FORMULA_UNRESOLVED})
            else:
                text, flags = _render(result), frozenset({FORMULA_RECOMPUTED})
    else:
        text = _render(cell.value)
    part = f"{cell.coordinate}: {text}" if text else ""
    comment = " ".join(cell.comment.text.split()) if cell.comment is not None else ""
    if comment:
        note = f"[comment {cell.coordinate}: {comment}]"
        part = f"{part} {note}" if part else note
    return part, flags


def _row_unit(
    sheet: str, row: tuple[Cell | MergedCell, ...], workbook: _Workbook, base: frozenset[str]
) -> Unit | None:
    parts: list[str] = []
    texts: list[str] = []
    flags = base
    for cell in row:
        part, cell_flags = _cell_part(cell, sheet, workbook)
        if not part:
            continue
        parts.append(part)
        flags = flags | cell_flags
        is_text = isinstance(cell, Cell) and cell.data_type != "f" and isinstance(cell.value, str)
        if is_text and str(cell.value).strip():
            texts.append(str(cell.value).strip())
    if not parts:
        return None
    return Unit(
        f"{sheet}!{row[0].row}",
        " | ".join(parts),
        "cell",
        business_id=_business_id(texts),
        flags=flags,
    )


def extract_xlsx(data: bytes, settings: Settings) -> tuple[Unit, ...]:
    if data.startswith(_OLE2_SIGNATURE):
        raise ExtractionError("password protected or old xls format")
    try:
        formulas = load_workbook(io.BytesIO(data))
        stored = load_workbook(io.BytesIO(data), data_only=True)
    except Exception:  # whatever the parser raises on a file it cannot read means a damaged file
        raise ExtractionError("damaged file") from None
    workbook = _Workbook(formulas, stored)
    workbook.warm_up()
    units: list[Unit] = []
    for sheet in formulas.worksheets:
        hidden = frozenset() if sheet.sheet_state == "visible" else frozenset({HIDDEN_SHEET})
        for row in _filled_rows(sheet):
            unit = _row_unit(sheet.title, row, workbook, hidden)
            if unit is not None:
                units.append(unit)
    return tuple(units)
