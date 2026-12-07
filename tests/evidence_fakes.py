"""Synthetic documents and parsed objectives for the evidence tests."""

from esgcheck.documents import Document, Unit
from esgcheck.objectives.model import (
    Condition,
    Element,
    EvidenceItem,
    Logic,
    Objective,
    Parse,
    Quote,
    ReadingRule,
    ReferenceCode,
)

QUOTE = Quote("objective", "the rule")


def rows(path: str, *texts: str, ids: tuple[str | None, ...] = ()) -> Document:
    """A CSV document with one unit per text, at the addresses `row 1`, `row 2`, …"""
    units = tuple(
        Unit(f"row {number}", text, "csv_row", business_id=ids[number - 1] if ids else None)
        for number, text in enumerate(texts, start=1)
    )
    return Document(path, "0" * 64, "csv", units)


def condition(identifier: str, *keywords: str, **other: tuple[str, ...]) -> Condition:
    """A condition whose `keywords` are English; `nl=` and `fr=` give those of other languages."""
    return Condition(
        identifier,
        "semantic",
        "the statement",
        QUOTE,
        None,
        None,
        ("e1",),
        (),
        (),
        {"en": keywords, **other},
    )


def objective(
    *conditions: Condition,
    text: str = "### 7. Water reuse",
    codes: tuple[str, ...] = (),
) -> Objective:
    parse = Parse(
        ReadingRule("period", None, None, None, QUOTE),
        conditions,
        Logic("all", tuple(item.id for item in conditions)),
        QUOTE,
        (EvidenceItem("e1", "meter report", (Element("e1.1", "reuse meter"),)),),
        (),
        tuple(ReferenceCode(code, QUOTE) for code in codes),
        (),
    )
    return Objective("7", "Water reuse", text, "parsed", "", parse)
