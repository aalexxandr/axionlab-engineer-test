"""The perimeter answer of the model: its JSON schema and its check."""

from esgcheck.catalogue.card import is_iso_date
from esgcheck.settings import FIRST_YEAR, LAST_YEAR

EVENT_TYPES = (
    "acquisition",
    "incorporation",
    "opening",
    "sale",
    "closure",
    "transfer_of_control",
    "other",
)
EVENT_ROLES = ("control_start", "control_end", "context")
ENTITY_KINDS = ("legal_entity", "site")
DECLARED_STATUSES = ("included", "excluded")

_TEXT = {"type": "string"}
_SOURCE = {"path": _TEXT, "address": _TEXT, "quote": _TEXT}

_EVENT = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": list(EVENT_TYPES)},
        "role": {"type": "string", "enum": list(EVENT_ROLES)},
        "date": {"type": ["string", "null"]},
        **_SOURCE,
    },
    "required": ["type", "role", "date", "path", "address", "quote"],
    "additionalProperties": False,
}
_ENTITY = {
    "type": "object",
    "properties": {
        "name": _TEXT,
        "kind": {"type": "string", "enum": list(ENTITY_KINDS)},
        "parent": {"type": ["string", "null"]},
        "events": {"type": "array", "items": _EVENT},
    },
    "required": ["name", "kind", "parent", "events"],
    "additionalProperties": False,
}
_DECLARED = {
    "type": "object",
    "properties": {
        "entity": _TEXT,
        "years": {"type": "array", "items": {"type": "integer"}},
        "status": {"type": "string", "enum": list(DECLARED_STATUSES)},
        **_SOURCE,
    },
    "required": ["entity", "years", "status", "path", "address", "quote"],
    "additionalProperties": False,
}
PERIMETER_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "entities": {"type": "array", "items": _ENTITY},
        "declared": {"type": "array", "items": _DECLARED},
    },
    "required": ["entities", "declared"],
    "additionalProperties": False,
}


def _filled(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _source_problems(item: dict[str, object], where: str) -> list[str]:
    return [
        f"{where}: `{name}` must be a non-empty text"
        for name in ("path", "address", "quote")
        if not _filled(item.get(name))
    ]


def _event_problems(item: object, where: str) -> list[str]:
    if not isinstance(item, dict):
        return [f"{where} must be an object"]
    problems = _source_problems(item, where)
    if item.get("type") not in EVENT_TYPES:
        problems.append(f"{where}: `type` must be one of {', '.join(EVENT_TYPES)}")
    if item.get("role") not in EVENT_ROLES:
        problems.append(f"{where}: `role` must be one of {', '.join(EVENT_ROLES)}")
    if item.get("date") is not None and not is_iso_date(item.get("date")):
        problems.append(f"{where}: `date` must be a real date written YYYY-MM-DD, or null")
    return problems


def _entity_problems(item: object, where: str) -> list[str]:
    if not isinstance(item, dict):
        return [f"{where} must be an object"]
    problems: list[str] = []
    if not _filled(item.get("name")):
        problems.append(f"{where}: `name` must be a non-empty text")
    if item.get("kind") not in ENTITY_KINDS:
        problems.append(f"{where}: `kind` must be one of {', '.join(ENTITY_KINDS)}")
    if item.get("parent") is not None and not isinstance(item.get("parent"), str):
        problems.append(f"{where}: `parent` must be a text or null")
    events = item.get("events")
    if not isinstance(events, list):
        return [*problems, f"{where}: `events` must be a list"]
    for number, event in enumerate(events, start=1):
        problems.extend(_event_problems(event, f"{where}, event {number}"))
    return problems


def _is_year(value: object) -> bool:
    return type(value) is int and FIRST_YEAR <= value <= LAST_YEAR


def _declared_problems(item: object, where: str) -> list[str]:
    if not isinstance(item, dict):
        return [f"{where} must be an object"]
    problems = _source_problems(item, where)
    if not _filled(item.get("entity")):
        problems.append(f"{where}: `entity` must be a non-empty text")
    if item.get("status") not in DECLARED_STATUSES:
        problems.append(f"{where}: `status` must be one of {', '.join(DECLARED_STATUSES)}")
    years = item.get("years")
    if not isinstance(years, list) or not years or not all(_is_year(y) for y in years):
        problems.append(f"{where}: `years` must be a non-empty list of years such as 2024")
    return problems


def check_perimeter(value: object) -> list[str]:
    """The problems of a perimeter answer; an empty list means it is usable."""
    if not isinstance(value, dict):
        return ["the answer must be one JSON object"]
    entities, statements = value.get("entities"), value.get("declared")
    if not isinstance(entities, list) or not isinstance(statements, list):
        return ["the answer must have the lists `entities` and `declared`"]
    problems: list[str] = []
    for number, item in enumerate(entities, start=1):
        problems.extend(_entity_problems(item, f"entity {number}"))
    for number, item in enumerate(statements, start=1):
        problems.extend(_declared_problems(item, f"declared statement {number}"))
    return problems
