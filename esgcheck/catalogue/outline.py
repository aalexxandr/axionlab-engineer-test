"""The outline of a table document (workbook or CSV), counted by code from the units."""

from dataclasses import dataclass

from esgcheck.documents import HIDDEN_SHEET, Document

CSV_NAME = "rows"


@dataclass(frozen=True)
class SheetOutline:
    name: str
    rows: int
    hidden: bool
    first_business_id: str | None
    last_business_id: str | None


def _sheet_name(document: Document, address: str) -> str:
    if document.kind == "csv":
        return CSV_NAME
    return address.rsplit("!", 1)[0]


def build_outline(document: Document) -> tuple[SheetOutline, ...] | None:
    """One entry per sheet that has rows, in order of appearance; None for a PDF.

    A sheet without a single non-empty row has no unit and so no entry.
    """
    if document.kind == "pdf":
        return None
    order: list[str] = []
    rows: dict[str, int] = {}
    hidden: dict[str, bool] = {}
    first: dict[str, str | None] = {}
    last: dict[str, str | None] = {}
    for unit in document.units:
        name = _sheet_name(document, unit.address)
        if name not in rows:
            order.append(name)
            rows[name] = 0
            hidden[name] = False
            first[name] = last[name] = None
        rows[name] += 1
        hidden[name] = hidden[name] or HIDDEN_SHEET in unit.flags
        if unit.business_id is not None:
            first[name] = first[name] or unit.business_id
            last[name] = unit.business_id
    return tuple(
        SheetOutline(name, rows[name], hidden[name], first[name], last[name]) for name in order
    )
