"""The perimeter of the company: which documents are sent, the request, and its assembly."""

import logging
from collections.abc import Sequence
from datetime import date
from typing import Any

from esgcheck.catalogue.card import Card
from esgcheck.catalogue.company import normalize
from esgcheck.catalogue.text import document_text
from esgcheck.documents import Document, Unit
from esgcheck.log import log_cause
from esgcheck.model.client import JsonAnswer, ModelClient
from esgcheck.model.prompts import load_prompt
from esgcheck.perimeter.answer import PERIMETER_SCHEMA, check_perimeter
from esgcheck.perimeter.model import ControlledEntity, DeclaredStatement, Event, Perimeter
from esgcheck.perimeter.years import find_discrepancies
from esgcheck.quotes import date_in_text, find_quote_unit
from esgcheck.settings import Settings

SEPARATOR = "\n\n"
_WHOLE = 2**62  # a limit no document reaches: the perimeter sees documents whole


def full_text(document: Document) -> str:
    return document_text(document, _WHOLE).text


def _joined_size(sizes: Sequence[int]) -> int:
    return sum(sizes) + len(SEPARATOR) * max(len(sizes) - 1, 0)


def select_documents(
    cards: Sequence[Card], documents: Sequence[Document], limit: int, logger: logging.Logger
) -> list[Document]:
    """The own structure documents, in card order, fitted to `limit` by leaving out the largest.

    A document is left out whole, never shortened: half a deed could hide the closing date.
    """
    by_path = {document.path: document for document in documents}
    chosen = [
        by_path[card.path]
        for card in cards
        if card.company == "own"
        and card.status == "ok"
        and card.describes_structure
        and card.path in by_path
    ]
    sizes = {document.path: len(full_text(document)) for document in chosen}
    while chosen and _joined_size([sizes[d.path] for d in chosen]) > limit:
        largest = max(reversed(chosen), key=lambda document: sizes[document.path])
        chosen.remove(largest)
        logger.warning(
            "%s: left out of the perimeter request, it does not fit the limit of %d characters",
            largest.path,
            limit,
        )
    return chosen


def _when(value: object) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) else None


class _Assembly:
    """Turns a checked answer into a perimeter: quotes checked, dates derived, flags set."""

    def __init__(
        self, sent: Sequence[Document], cards: Sequence[Card], logger: logging.Logger
    ) -> None:
        self.documents = {document.path: document for document in sent}
        self.reliability = {card.path: card.reliability for card in cards}
        self.logger = logger
        self.discarded = 0

    def _located(self, item: dict[str, Any], what: str) -> Unit | None:
        """The unit that holds a quote, or None (and a warning) when it cannot be kept."""
        path, address = str(item["path"]), str(item["address"])
        document = self.documents.get(path)
        if document is None:
            self.logger.warning(
                "%s at %s: %s discarded, the document was not sent", path, address, what
            )
        else:
            unit = find_quote_unit(document, address, str(item["quote"]))
            if unit is not None:
                return unit
            self.logger.warning(
                "%s at %s: %s discarded, its quote is not in the document", path, address, what
            )
        self.discarded += 1
        return None

    def _event(self, name: str, item: dict[str, Any]) -> Event | None:
        unit = self._located(item, f"event of {name}")
        if unit is None:
            return None
        role = item["role"]
        when = _when(item["date"])
        if when is not None:
            iso = when.isoformat()
            if not (date_in_text(iso, item["quote"]) or date_in_text(iso, unit.text)):
                if role != "context":
                    self.logger.warning(
                        "%s: the date %s is not in the source %s at %s; it fixes no control date",
                        name,
                        iso,
                        item["path"],
                        unit.address,
                    )
                role = "context"
        return Event(item["type"], role, when, item["path"], unit.address, item["quote"])

    def _bound(self, name: str, events: list[Event], role: str, latest: bool) -> date | None:
        dates = sorted({e.date for e in events if e.role == role and e.date is not None})
        if len(dates) > 1:
            self.logger.warning(
                "%s: kept %s events have different dates (%s); the widest period is taken",
                name,
                role,
                ", ".join(d.isoformat() for d in dates),
            )
        if not dates:
            return None
        return dates[-1] if latest else dates[0]

    def _self_declared(self, events: list[Event]) -> bool:
        """True when the events that fix a control date (else all kept events) are self-declared."""
        basis = [e for e in events if e.role != "context" and e.date is not None] or events
        return all(self.reliability.get(e.path) == "self_declared" for e in basis)

    def entities(self, items: list[dict[str, Any]]) -> tuple[ControlledEntity, ...]:
        merged: dict[str, tuple[dict[str, Any], list[Event]]] = {}
        for item in items:
            name = " ".join(str(item["name"]).split())
            events = [e for e in (self._event(name, raw) for raw in item["events"]) if e]
            _, kept = merged.setdefault(normalize(name), (item | {"name": name}, []))
            kept.extend(events)
        result: list[ControlledEntity] = []
        for item, events in merged.values():
            if not events:
                continue
            name = item["name"]
            start = self._bound(name, events, "control_start", latest=False)
            end = self._bound(name, events, "control_end", latest=True)
            if start is not None and end is not None and start > end:
                self.logger.warning(
                    "%s: control starts after it ends (%s, %s); one period cannot show a sale "
                    "and a later return, so it is under control in no year",
                    name,
                    start.isoformat(),
                    end.isoformat(),
                )
            result.append(
                ControlledEntity(
                    name=name,
                    kind=item["kind"],
                    parent=item["parent"],
                    start=start,
                    end=end,
                    events=tuple(events),
                    self_declared_basis=self._self_declared(events),
                )
            )
        return tuple(result)

    def declared(self, items: list[dict[str, Any]]) -> tuple[DeclaredStatement, ...]:
        result: list[DeclaredStatement] = []
        for item in items:
            name = " ".join(str(item["entity"]).split())
            unit = self._located(item, f"declared statement on {name}")
            if unit is not None:
                result.append(
                    DeclaredStatement(
                        name,
                        tuple(item["years"]),
                        item["status"],
                        item["path"],
                        unit.address,
                        item["quote"],
                    )
                )
        return tuple(result)


def _report(perimeter: Perimeter) -> str:
    return (
        f"perimeter: entities {len(perimeter.entities)} | declared {len(perimeter.declared)} | "
        f"discarded {perimeter.discarded} | discrepancies {len(perimeter.discrepancies)}"
    )


def build_perimeter(
    cards: Sequence[Card],
    documents: Sequence[Document],
    settings: Settings,
    model: ModelClient,
    logger: logging.Logger,
) -> Perimeter:
    """The perimeter from the own structure documents; empty (with a warning) when it fails."""
    perimeter = _build(cards, documents, settings, model, logger)
    logger.info(_report(perimeter))
    return perimeter


def _build(
    cards: Sequence[Card],
    documents: Sequence[Document],
    settings: Settings,
    model: ModelClient,
    logger: logging.Logger,
) -> Perimeter:
    if settings.anthropic_api_key is None:
        logger.warning("the perimeter was not built: there is no Anthropic key")
        return Perimeter()
    limit = settings.perimeter_max_input_chars
    sent = select_documents(cards, documents, limit, logger)
    if not sent:
        if select_documents(cards, documents, _WHOLE, logger):
            logger.warning(
                "the perimeter is empty: there are structure documents, but none of them fits "
                "the limit of %d characters",
                limit,
            )
        else:
            logger.warning("the perimeter is empty: no document describes the company structure")
        return Perimeter()
    prompt = load_prompt(settings.perimeter_prompt_version)
    text = SEPARATOR.join(full_text(document) for document in sent)
    result = model.ask_json(prompt, text, PERIMETER_SCHEMA, check_perimeter)
    if not isinstance(result, JsonAnswer):
        log_cause(logger, result.reason, "the perimeter was not built (%s)", result.reason)
        return Perimeter()
    answer = result.value
    assert isinstance(answer, dict)  # the check has accepted it
    assembly = _Assembly(sent, cards, logger)
    entities = assembly.entities(answer["entities"])
    statements = assembly.declared(answer["declared"])
    return Perimeter(
        entities=entities,
        declared=statements,
        discrepancies=find_discrepancies(entities, statements, logger),
        discarded=assembly.discarded,
    )
