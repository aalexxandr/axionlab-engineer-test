"""What code checks in each fact a model returned, and what it adds from its own sources.

A fact stands only when its quote is in the document it names and its number is in that quote.
An event date that the source does not write is removed. Estimate marks and reliability come
from the text and the catalogue, whatever the model answered.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any, cast

from esgcheck.catalogue.card import Card, is_iso_date
from esgcheck.documents import Document, Unit
from esgcheck.evidence.answer import BASES
from esgcheck.evidence.model import (
    COMPANY_CONFLICT,
    DATE_NOT_IN_SOURCE,
    Base,
    Contradiction,
    Discarded,
    Fact,
    Number,
)
from esgcheck.evidence.words import fold, word_pattern
from esgcheck.quotes import date_in_text, find_quote_unit, normalise, quote_span, quoted_values
from esgcheck.settings import Settings
from esgcheck.values import find_values

QUOTE_NOT_FOUND = "the quote is not in the document"
NUMBER_NOT_IN_QUOTE = "the number is not in the quote"


@dataclass(frozen=True)
class Checked:
    facts: tuple[Fact, ...] = ()
    discarded: tuple[Discarded, ...] = ()
    contradictions: tuple[Contradiction, ...] = ()


def _readings(text: str) -> tuple[Decimal, ...]:
    """What a model's `value` can mean, written plainly or as in a document.

    `670.000` has two readings, and neither is chosen: a thousands figure read as a decimal
    would be a thousand times too small.
    """
    plain = text.replace("%", "").strip().removeprefix("+")
    found = find_values(plain)
    if (
        len(found) != 1
        or found[0].kind == "date"
        or (found[0].start, found[0].end)
        != (
            0,
            len(plain),
        )
    ):
        return ()
    return tuple(Decimal(reading) for reading in found[0].readings)


def _numbers_quoted(quote: str, unit: Unit) -> set[Decimal]:
    """Every reading of every number and percentage in the part of the unit that is quoted.

    They are read from the source, not from the quote: a model that closes up the gap between
    two columns would otherwise make one number of them.
    """
    return {
        Decimal(reading.rstrip("%"))
        for found in quoted_values(quote, unit.text)
        if found.kind != "date"
        for reading in found.readings
    }


def _base(raw: Mapping[str, Any]) -> Base | None:
    """What a denominator says of its base; `unknown` when it does not say it usably."""
    if raw["role"] != "denominator":
        return None
    answered = raw.get("base")
    return cast(Base, answered) if answered in BASES else "unknown"


def _number(raw: Mapping[str, Any] | None) -> Number | None:
    if raw is None:
        return None
    reason = raw.get("base_reason")
    return Number(
        raw["value"],
        _readings(raw["value"]),
        raw["unit"],
        raw["role"],
        _base(raw),
        reason if isinstance(reason, str) else "",
    )


def _as_claimed(raw: Mapping[str, Any], path: str, reliability: str) -> Fact:
    """The fact as the model gave it, before any check."""
    return Fact(
        condition=raw["condition"],
        year=raw["year"],
        elements=tuple(dict.fromkeys(raw["elements"])),
        statement=raw["statement"],
        path=path,
        address=raw["address"],
        quote=raw["quote"],
        stance=raw["stance"],
        matches_evidence=raw["matches_evidence"],
        match_reason=raw["match_reason"],
        company=raw["company"],
        producer=raw["producer"],
        reliability=reliability,
        event_date=raw["event_date"],
        external_norm=raw["external_norm"],
        number=_number(raw["number"]),
        estimate=raw["estimate"],
    )


def _near_estimate_word(unit: Unit, quote: str, settings: Settings) -> bool:
    """A marker anywhere in the row of the quote, or near the quote on a page."""
    text = normalise(unit.text)
    if unit.source in ("text_layer", "ocr"):
        span = quote_span(quote, unit.text)
        if span is not None:
            window = settings.estimate_window_chars
            text = text[max(span[0] - window, 0) : span[1] + window]
    folded = fold(text)
    return any(word_pattern(fold(word)).search(folded) for word in settings.estimate_markers)


def _check(claimed: Fact, document: Document, card: Card | None, settings: Settings) -> Fact | str:
    """The fact with what code adds to it, or the reason it is discarded."""
    unit = None
    if any(char.isalnum() for char in claimed.quote):  # `;` is everywhere and proves nothing
        unit = find_quote_unit(document, claimed.address, claimed.quote)
    if unit is None:
        return QUOTE_NOT_FOUND
    number = claimed.number
    if number is not None and not _numbers_quoted(claimed.quote, unit).intersection(
        number.readings
    ):
        return NUMBER_NOT_IN_QUOTE
    marks = set()
    event_date = claimed.event_date
    if event_date is not None and not (
        is_iso_date(event_date) and date_in_text(event_date, unit.text)
    ):
        event_date = None
        marks.add(DATE_NOT_IN_SOURCE)
    if card is not None and card.company == "other" and claimed.company == "yes":
        marks.add(COMPANY_CONFLICT)
    return replace(
        claimed,
        address=unit.address,
        event_date=event_date,
        estimate=claimed.estimate or _near_estimate_word(unit, claimed.quote, settings),
        marks=frozenset(marks),
    )


def check_facts(
    value: Any,
    documents: Mapping[str, Document],
    cards: Sequence[Card],
    settings: Settings,
) -> Checked:
    """The facts of an answer that passed `check_answer`, checked against their documents."""
    by_path = {card.path: card for card in cards}
    kept: dict[str, Fact] = {}  # by the id the answer gave
    discarded: list[Discarded] = []
    for raw in value["facts"]:
        document = documents[raw["document"]]
        card = by_path.get(document.path)
        claimed = _as_claimed(raw, document.path, card.reliability if card else "unknown")
        result = _check(claimed, document, card, settings)
        if isinstance(result, str):
            discarded.append(Discarded(claimed, result))
        else:
            kept[raw["id"]] = result
    contradictions = []
    for entry in value["contradictions"]:
        joined = tuple(kept[name] for name in dict.fromkeys(entry["facts"]) if name in kept)
        if len(joined) > 1:  # with one side gone there is nothing left to compare
            contradictions.append(Contradiction(joined, entry["description"]))
    return Checked(tuple(kept.values()), tuple(discarded), tuple(contradictions))
