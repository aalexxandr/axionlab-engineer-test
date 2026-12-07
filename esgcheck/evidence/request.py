"""The own part of the requests about one objective: what is asked, as text."""

from collections.abc import Sequence

from esgcheck.catalogue.card import Card
from esgcheck.evidence.model import Candidate
from esgcheck.evidence.room import DataRoom, card_line
from esgcheck.objectives.dates import dates_for
from esgcheck.objectives.model import Condition, Objective, Parse
from esgcheck.perimeter.model import Perimeter
from esgcheck.perimeter.years import control_in_year

# A candidate of a request, under its identifier, with the conditions it may matter for.
Entry = tuple[str, Candidate, tuple[str, ...]]


def _condition(condition: Condition) -> list[str]:
    lines = [
        f"{condition.id} ({condition.kind}): {condition.statement}",
        f'  as written: "{condition.quote.text}"',
    ]
    number = condition.numeric
    if number is not None:
        lines.append(
            f"  {number.quantity} ({number.kind}) {number.comparator} {number.threshold_text} "
            f"(unit: {number.unit}); numerator: {number.numerator}; "
            f"denominator: {number.denominator or 'none'}"
        )
    if condition.evidence_items:
        lines.append(f"  evidence items: {', '.join(condition.evidence_items)}")
    lines += [f"  definition: {definition}" for definition in condition.definitions]
    lines += [
        f"  external norm: {norm.name} ({norm.used_for})" for norm in condition.external_norms
    ]
    return lines


def asked_text(parse: Parse) -> list[str]:
    """The conditions and the evidence items, each under its identifier."""
    lines = ["## Conditions"]
    for condition in parse.conditions:
        lines += _condition(condition)
    lines.append("## Evidence items")
    for item in parse.evidence_items:
        lines.append(f"{item.id}: {item.document_type}")
        lines += [f"  {element.id}: {element.text}" for element in item.elements]
    return lines


def _years(parse: Parse, years: Sequence[int]) -> list[str]:
    lines = ["## Data years"]
    for year in years:
        dates = dates_for(parse, year)
        parts = [
            f"reading date {dates.reading_date.isoformat()}",
            f"period {dates.period_start.isoformat()} to {dates.period_end.isoformat()}",
        ]
        parts += [f"deadline of {key}: {day.isoformat()}" for key, day in dates.deadlines.items()]
        lines.append(f"{year}: {'; '.join(parts)}")
    return lines


def _perimeter(perimeter: Perimeter, years: Sequence[int]) -> list[str]:
    lines = ["## Companies and sites that count"]
    if not perimeter.entities:
        lines.append("None was identified.")
    for entity in perimeter.entities:
        control = []
        for year in years:
            days = control_in_year(entity, year)
            if days is None:
                control.append(f"{year} not under control")
            else:
                control.append(f"{year} from {days[0].isoformat()} to {days[1].isoformat()}")
        owner = f", of {entity.parent}" if entity.parent else ""
        lines.append(f"- {entity.name} ({entity.kind}{owner}): {'; '.join(control)}")
    for said in perimeter.declared:
        named = ", ".join(str(year) for year in said.years)
        lines.append(f"- declared in {said.path}: {said.entity} {said.status} in {named}")
    return lines


def extraction_text(
    objective: Objective,
    parse: Parse,
    years: Sequence[int],
    perimeter: Perimeter,
    room: DataRoom,
    listed: Sequence[Entry],
    *,
    follow_up: bool = False,
    look_for: Sequence[str] = (),
) -> str:
    """The task about one objective.

    `follow_up` asks only about the candidates listed; `look_for` names the gaps for which the
    documents are read again.
    """
    lines = [f"## Objective {objective.number}", objective.text]
    lines += asked_text(parse)
    lines += _years(parse, years)
    lines += _perimeter(perimeter, years)
    if follow_up:
        lines += [
            "## Answer only about the candidates below",
            "An earlier answer passed them over. Give the facts they hold and reject each one "
            "that holds none. Give no other facts.",
        ]
    if look_for:
        lines += [
            "## Look again for",
            "The documents above may hold what is still missing. Give the facts they hold about "
            "these gaps, and reject each candidate that holds none.",
        ]
        lines += [f"- {gap}" for gap in look_for]
    lines.append("## Candidates")
    for name, candidate, conditions in listed:
        where = candidate.address or "whole document"
        document = room.identifier(candidate.path)
        lines.append(f"{name}: {document}, {where} (for {', '.join(conditions)})")
    if not listed:
        lines.append("None.")
    return "\n".join(lines)


def catalogue_text(parse: Parse, room: DataRoom, cards: Sequence[Card]) -> str:
    """What a suggestion of documents is made from: the questions and the document cards."""
    by_path = {card.path: card for card in cards}
    lines = asked_text(parse)
    lines.append("## Catalogue")
    for key, document in room.documents.items():
        card = by_path.get(document.path)
        lines.append(f"{key} | {card_line(document, card)}")
        if card is None:
            continue
        if card.summary:
            lines.append(f"  summary: {card.summary}")
        if card.topics:
            lines.append(f"  topics: {', '.join(card.topics)}")
        if card.sections:
            titles = "; ".join(f"{part.title} ({part.address})" for part in card.sections)
            lines.append(f"  sections: {titles}")
    return "\n".join(lines)
