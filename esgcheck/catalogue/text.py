"""The text of one document as it is sent to the model: a header, the outline, the units."""

from dataclasses import dataclass

from esgcheck.catalogue.outline import CSV_NAME, SheetOutline, build_outline
from esgcheck.documents import NOT_RECOGNIZED, Document, Unit


@dataclass(frozen=True)
class DocumentText:
    text: str
    truncated: bool


def _count(rows: int) -> str:
    return f"{rows} row" if rows == 1 else f"{rows} rows"


def _outline_line(sheet: SheetOutline) -> str:
    name = "Table" if sheet.name == CSV_NAME else f'Sheet "{sheet.name}"'
    line = f"{name}: {_count(sheet.rows)}"
    if sheet.first_business_id is not None:
        line += (
            f", first business number {sheet.first_business_id}"
            f", last business number {sheet.last_business_id}"
        )
    if sheet.hidden:
        line += ", hidden"
    return line


def _unit_line(unit: Unit) -> str:
    if NOT_RECOGNIZED in unit.flags:
        return f"[{unit.address}] (this page could not be read)"
    business = f"({unit.business_id}) " if unit.business_id is not None else ""
    return f"[{unit.address}] {business}{unit.text}"


def _group_name(document: Document, unit: Unit) -> str:
    """The sheet of a unit; a PDF or a CSV file is one group."""
    if document.kind == "xlsx":
        return unit.address.rsplit("!", 1)[0]
    return ""


def _shares(sizes: dict[str, int], budget: int) -> dict[str, int]:
    """Split `budget` between the groups: the smallest groups first, each at most its own size.

    What a small group does not use goes to the larger ones, so a short sheet is shown whole
    and a long one takes the rest.
    """
    shares: dict[str, int] = {}
    remaining = budget
    for position, name in enumerate(sorted(sizes, key=lambda group: sizes[group])):
        share = min(sizes[name], remaining // (len(sizes) - position))
        shares[name] = share
        remaining -= share
    return shares


def _shortened(document: Document, header: str, lines: list[str], limit: int) -> str:
    total = len(lines)
    marker = f"[truncated: showing {total} of {total} units]"
    budget = limit - len(header) - 1 - (len(marker) + 1)
    if budget <= 0:
        return header + "\n" + marker  # `document_text` cuts it to the limit
    groups = [_group_name(document, unit) for unit in document.units]
    sizes: dict[str, int] = {}
    for name, line in zip(groups, lines, strict=True):
        sizes[name] = sizes.get(name, 0) + len(line) + 1
    shares = _shares(sizes, budget)
    used: dict[str, int] = {}
    chosen: list[str] = []
    for name, line in zip(groups, lines, strict=True):
        room = shares[name] - used.get(name, 0)
        if len(line) + 1 <= room:
            chosen.append(line)
            used[name] = used.get(name, 0) + len(line) + 1
        elif used.get(name, 0) == 0 and room > 2:
            chosen.append(line[: room - 2] + "…")  # the first unit alone is over the share
            used[name] = room
        else:
            shares[name] = used.get(name, 0)  # nothing more of this group fits
    shown = f"[truncated: showing {len(chosen)} of {total} units]"
    return header + "\n" + "\n".join([*chosen, shown])


def document_text(document: Document, limit: int) -> DocumentText:
    """The document with its outline; shortened to `limit` characters when it is longer."""
    header = [f"Document: {document.path}", f"Kind: {document.kind}"]
    outline = build_outline(document)
    if outline is not None:
        header.extend(_outline_line(sheet) for sheet in outline)
    lines = [_unit_line(unit) for unit in document.units]
    head = "\n".join(header) + "\n"
    text = head + ("\n" + "\n".join(lines) if lines else "")
    if len(text) <= limit:
        return DocumentText(text, False)
    return DocumentText(_shortened(document, head, lines, limit)[:limit], True)
