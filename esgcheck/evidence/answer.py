"""The JSON schema of an extraction answer and the check of its shape.

The schema is the same for every objective, because the model provider's prompt cache depends
on it; the identifiers an answer may use are checked by code. What fails here costs a second
request over the whole data room, so it is only what makes an answer unreadable. A single fact
that does not hold up is dropped later, without a retry.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import get_args

from esgcheck.evidence.model import Base, Concern, Producer, Role, Stance

STANCES = get_args(Stance)
CONCERNS = get_args(Concern)
PRODUCERS = get_args(Producer)
ROLES = get_args(Role)
BASES = get_args(Base)


def _object(properties: dict[str, object]) -> dict[str, object]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _list(items: object) -> dict[str, object]:
    return {"type": "array", "items": items}


def _choice(values: tuple[str, ...]) -> dict[str, object]:
    return {"type": "string", "enum": list(values)}


_TEXT: dict[str, object] = {"type": "string"}
_NULLABLE_TEXT: dict[str, object] = {"type": ["string", "null"]}
_BOOLEAN: dict[str, object] = {"type": "boolean"}

_NUMBER = _object(
    {
        "value": _TEXT,
        "unit": _TEXT,
        "role": _choice(ROLES),
        "base": {"anyOf": [_choice(BASES), {"type": "null"}]},
        "base_reason": _NULLABLE_TEXT,
    }
)
_FACT = _object(
    {
        "id": _TEXT,
        "condition": _TEXT,
        "year": {"type": "integer"},
        "elements": _list(_TEXT),
        "statement": _TEXT,
        "document": _TEXT,
        "address": _TEXT,
        "quote": _TEXT,
        "stance": _choice(STANCES),
        "matches_evidence": _BOOLEAN,
        "match_reason": _TEXT,
        "company": _choice(CONCERNS),
        "producer": _choice(PRODUCERS),
        "event_date": _NULLABLE_TEXT,
        "external_norm": _NULLABLE_TEXT,
        "estimate": _BOOLEAN,
        "number": {"anyOf": [_NUMBER, {"type": "null"}]},
    }
)
ANSWER_SCHEMA: dict[str, object] = _object(
    {
        "facts": _list(_FACT),
        "contradictions": _list(_object({"facts": _list(_TEXT), "description": _TEXT})),
        "rejected": _list(_object({"candidate": _TEXT, "reason": _TEXT})),
    }
)

_TEXTS = ("id", "condition", "statement", "document", "address", "quote", "match_reason")
_CHOICES = (("stance", STANCES), ("company", CONCERNS), ("producer", PRODUCERS))
_BOOLEANS = ("matches_evidence", "estimate")
_NULLABLE = ("event_date", "external_norm")


@dataclass(frozen=True)
class Known:
    """The identifiers one request named, so that its answer may use them."""

    conditions: frozenset[str]
    elements: frozenset[str]
    years: frozenset[int]
    documents: frozenset[str]
    candidates: frozenset[str]


def check_answer(value: object, known: Known) -> list[str]:
    """The problems of an extraction answer; an empty list means it can be read."""
    if not isinstance(value, dict):
        return ["the answer must be one JSON object"]
    lists = ("facts", "contradictions", "rejected")
    missing = [name for name in lists if not isinstance(value.get(name), list)]
    if missing:
        return [f"`{name}` must be a list" for name in missing]
    problems: list[str] = []
    identifiers: list[str] = []
    for number, fact in enumerate(value["facts"], start=1):
        problems += [f"fact {number}: {problem}" for problem in _fact_problems(fact, known)]
        if isinstance(fact, dict) and isinstance(fact.get("id"), str):
            identifiers.append(fact["id"])
    repeated = sorted({name for name in identifiers if identifiers.count(name) > 1})
    problems += [f"two facts have the id `{name}`" for name in repeated]
    for entry in value["contradictions"]:
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("description"), str)
            and _is_texts(entry.get("facts"))
        ):
            problems.append("a contradiction needs `facts` (fact ids) and a `description`")
            continue
        problems += _unknown("fact id of a contradiction", entry["facts"], set(identifiers))
    for entry in value["rejected"]:
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("candidate"), str)
            and isinstance(entry.get("reason"), str)
        ):
            problems.append("a rejection needs a `candidate` and a `reason`")
            continue
        problems += _unknown("candidate", [entry["candidate"]], known.candidates)
    return problems


def _is_texts(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _unknown(what: str, used: Iterable[str], known: frozenset[str] | set[str]) -> list[str]:
    return [f"unknown {what} `{name}`" for name in used if name not in known]


def _fact_problems(fact: object, known: Known) -> list[str]:
    if not isinstance(fact, dict):
        return ["a fact must be an object"]
    required = _FACT["required"]
    assert isinstance(required, list)
    missing = [f"the field `{name}` is missing" for name in required if name not in fact]
    if missing:
        return missing
    problems = [f"`{name}` must be a text" for name in _TEXTS if not isinstance(fact[name], str)]
    problems += [
        f"`{name}` must be one of {', '.join(allowed)}"
        for name, allowed in _CHOICES
        if fact[name] not in allowed
    ]
    problems += [
        f"`{name}` must be true or false" for name in _BOOLEANS if not isinstance(fact[name], bool)
    ]
    problems += [
        f"`{name}` must be a text or null"
        for name in _NULLABLE
        if fact[name] is not None and not isinstance(fact[name], str)
    ]
    if not _is_texts(fact["elements"]):
        problems.append("`elements` must be a list of element ids")
    else:
        problems += _unknown("element", fact["elements"], known.elements)
    year = fact["year"]
    if type(year) is not int:
        problems.append("`year` must be a whole number")
    elif year not in known.years:
        problems.append(f"unknown year `{year}`")
    if isinstance(fact["condition"], str):
        problems += _unknown("condition", [fact["condition"]], known.conditions)
    if isinstance(fact["document"], str):
        problems += _unknown("document", [fact["document"]], known.documents)
    return problems + _number_problems(fact["number"])


def _number_problems(number: object) -> list[str]:
    if number is None:
        return []
    if not (
        isinstance(number, dict)
        and isinstance(number.get("value"), str)
        and isinstance(number.get("unit"), str)
    ):
        return ["`number` must be null or an object with a text `value` and `unit`"]
    if number.get("role") not in ROLES:
        return [f"the `role` of a number must be one of {', '.join(ROLES)}"]
    return []
