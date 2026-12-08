"""Documents suggested from the catalogue: the search path that does not depend on words."""

import logging
from collections.abc import Sequence
from typing import Any

from esgcheck.catalogue.card import Card
from esgcheck.documents import NO_KEY
from esgcheck.evidence.model import Candidate
from esgcheck.evidence.request import catalogue_text
from esgcheck.evidence.room import DataRoom
from esgcheck.log import log_cause, stage_logger
from esgcheck.model.client import ModelClient, Unavailable
from esgcheck.model.prompts import Prompt
from esgcheck.objectives.model import Objective, Parse

SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "suggestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "target": {"type": "string"},
                    "documents": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["target", "documents"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["suggestions"],
    "additionalProperties": False,
}


def _check(value: object) -> list[str]:
    """Only the shape: a document or target that does not exist is dropped, not asked again."""
    entries = value.get("suggestions") if isinstance(value, dict) else None
    if not isinstance(entries, list) or not all(
        isinstance(entry, dict)
        and isinstance(entry.get("target"), str)
        and isinstance(entry.get("documents"), list)
        and all(isinstance(name, str) for name in entry["documents"])
        for entry in entries
    ):
        return ["`suggestions` must be a list of objects with a `target` and `documents`"]
    return []


def _by_condition(parse: Parse, room: DataRoom, value: Any) -> dict[str, tuple[Candidate, ...]]:
    """A suggestion for an evidence item goes to the conditions that ask for it; to all of
    them when none does.
    """
    found: dict[str, dict[Candidate, None]] = {c.id: {} for c in parse.conditions}
    items = {item.id for item in parse.evidence_items}
    for entry in value["suggestions"]:
        target = entry["target"]
        if target in items:
            asking = [c.id for c in parse.conditions if target in c.evidence_items]
            targets = asking or list(found)
        else:
            targets = [target] if target in found else []
        for name in entry["documents"]:
            if name in room.documents:
                for condition in targets:
                    found[condition][Candidate(room.documents[name].path)] = None
    return {condition: tuple(candidates) for condition, candidates in found.items()}


def suggest_documents(
    objective: Objective,
    room: DataRoom,
    cards: Sequence[Card],
    prompt: Prompt,
    model: ModelClient,
    logger: logging.Logger,
) -> dict[str, tuple[Candidate, ...]]:
    """The documents suggested for each condition; none when the request gives no answer."""
    assert objective.parse is not None
    text = catalogue_text(objective.parse, room, cards)
    result = model.ask_json(prompt, text, SCHEMA, _check)
    if isinstance(result, Unavailable):
        if result.reason != NO_KEY:  # said once for the whole search
            log_cause(
                stage_logger(logger, objective=objective.number),
                result.reason,
                "no documents suggested from the catalogue: %s",
                result.reason,
            )
        return {}
    return _by_condition(objective.parse, room, result.value)
