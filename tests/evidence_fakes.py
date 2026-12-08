"""Synthetic documents and parsed objectives for the evidence tests."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from esgcheck.documents import Document, Unit
from esgcheck.model.client import Request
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
    number: str = "7",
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
    return Objective(number, "Water reuse", text, "parsed", "", parse)


def pages(path: str, *texts: str) -> Document:
    """A PDF document with one page per text, addressed `page 1`, `page 2`, ..."""
    units = tuple(
        Unit(f"page {number}", text, "text_layer") for number, text in enumerate(texts, start=1)
    )
    return Document(path, "0" * 64, "pdf", units)


def fact(**changed: object) -> dict[str, object]:
    """One fact of an extraction answer: by default, that of the row `Water reused;310;m3`."""
    return {
        "id": "f1",
        "condition": "c1",
        "year": 2022,
        "elements": ["e1.1"],
        "statement": "310 m3 of water was reused",
        "document": "D1",
        "address": "row 1",
        "quote": "Water reused;310;m3",
        "stance": "supports",
        "matches_evidence": True,
        "match_reason": "a row of the water register",
        "company": "yes",
        "producer": "company",
        "event_date": None,
        "external_norm": None,
        "estimate": False,
        "number": None,
        **changed,
    }


def answer(
    *facts: dict[str, object],
    contradictions: list[dict[str, object]] | None = None,
    rejected: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "facts": list(facts),
        "contradictions": contradictions or [],
        "rejected": rejected or [],
    }


@dataclass
class AnsweringModel:
    """A transport whose answer depends on the request: `respond` gives a value or an error."""

    respond: Callable[[Request], object]
    requests: list[Request] = field(default_factory=list)

    def send(self, request: Request) -> str:
        self.requests.append(request)
        answered = self.respond(request)
        if isinstance(answered, Exception):
            raise answered
        return json.dumps(answered)

    def sent(self, prompt_name: str) -> list[Request]:
        return [r for r in self.requests if r.prompt.version.startswith(prompt_name)]
