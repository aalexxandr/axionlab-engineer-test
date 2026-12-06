"""The card of a document: the JSON schema the model answers with, its check, and the card."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from esgcheck.catalogue.outline import SheetOutline

RELIABILITY_TYPES = ("third_party", "primary_record", "self_declared")
CARD_FIELDS = (
    "subject_entities",
    "issuer",
    "reliability",
    "document_date",
    "period_start",
    "period_end",
    "languages",
    "summary",
    "topics",
    "describes_structure",
    "sections",
)

_TEXT = {"type": "string"}
_NULLABLE_TEXT = {"type": ["string", "null"]}
_TEXT_LIST = {"type": "array", "items": _TEXT}

CARD_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "subject_entities": _TEXT_LIST,
        "issuer": _NULLABLE_TEXT,
        "reliability": {"type": "string", "enum": list(RELIABILITY_TYPES)},
        "document_date": _NULLABLE_TEXT,
        "period_start": _NULLABLE_TEXT,
        "period_end": _NULLABLE_TEXT,
        "languages": _TEXT_LIST,
        "summary": _TEXT,
        "topics": _TEXT_LIST,
        "describes_structure": {"type": "boolean"},
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": _TEXT, "address": _TEXT},
                "required": ["title", "address"],
                "additionalProperties": False,
            },
        },
    },
    "required": list(CARD_FIELDS),
    "additionalProperties": False,
}


_DATE = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_LISTS = ("subject_entities", "languages", "topics")
_DATES = ("document_date", "period_start", "period_end")


def is_iso_date(value: object) -> bool:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def check_card(value: object) -> list[str]:
    """The problems of a model answer for a card; an empty list means the answer is usable."""
    if not isinstance(value, dict):
        return ["the answer must be one JSON object"]
    problems = [f"the field `{name}` is missing" for name in CARD_FIELDS if name not in value]
    if problems:
        return problems
    for name in _LISTS:
        items = value[name]
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            problems.append(f"`{name}` must be a list of texts")
    if value["issuer"] is not None and not isinstance(value["issuer"], str):
        problems.append("`issuer` must be a text or null")
    if value["reliability"] not in RELIABILITY_TYPES:
        problems.append(f"`reliability` must be one of {', '.join(RELIABILITY_TYPES)}")
    if not isinstance(value["summary"], str):
        problems.append("`summary` must be a text")
    if not isinstance(value["describes_structure"], bool):
        problems.append("`describes_structure` must be true or false")
    for name in _DATES:
        if value[name] is not None and not is_iso_date(value[name]):
            problems.append(f"`{name}` must be a real date written YYYY-MM-DD, or null")
    start, end = value["period_start"], value["period_end"]
    if is_iso_date(start) and is_iso_date(end) and start > end:
        problems.append("`period_start` must not be after `period_end`")
    sections = value["sections"]
    if not isinstance(sections, list) or not all(
        isinstance(item, dict)
        and isinstance(item.get("title"), str)
        and isinstance(item.get("address"), str)
        for item in sections
    ):
        problems.append("`sections` must be a list of objects with a text `title` and `address`")
    return problems


@dataclass(frozen=True)
class Section:
    title: str
    address: str


CardStatus = Literal["ok", "unavailable", "code_only"]
Basis = Literal["text", "file_name"]
Company = Literal["own", "other", "unknown"]
Relevance = Literal["possible", "not_relevant"]


@dataclass(frozen=True)
class Card:
    """What is known about one document. `status` tells where the content came from."""

    path: str
    status: CardStatus
    basis: Basis = "text"
    subject_entities: tuple[str, ...] = ()
    issuer: str | None = None
    reliability: str = "unknown"
    document_date: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    languages: tuple[str, ...] = ()
    summary: str = ""
    topics: tuple[str, ...] = ()
    describes_structure: bool = False
    sections: tuple[Section, ...] = ()
    outline: tuple[SheetOutline, ...] | None = None
    truncated: bool = False
    unrecognised_pages: tuple[str, ...] = ()
    cause: str = ""
    company: Company = "unknown"
    relevance: Relevance = "possible"
