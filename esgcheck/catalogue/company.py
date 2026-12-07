"""The company a data room belongs to: found by the model from the names, marked by code."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace

from esgcheck.catalogue.card import Card
from esgcheck.log import log_cause
from esgcheck.model.client import JsonAnswer, ModelClient
from esgcheck.model.prompts import load_prompt
from esgcheck.settings import Settings

COMPANY_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "group_name": {"type": "string"},
        "members": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["group_name", "members"],
    "additionalProperties": False,
}

_LEGAL_FORMS = frozenset(
    {"nv", "bv", "bvba", "cv", "vzw", "ag", "gmbh", "ltd", "plc", "inc", "llc", "sa", "sarl"}
    | {"sas", "spa", "srl", "ab", "as", "oy", "kg"}
)


@dataclass(frozen=True)
class CompanyGroup:
    name: str
    members: tuple[str, ...]


def normalize(name: str) -> str:
    """A name without case and without runs of spaces: how names are compared."""
    return " ".join(name.split()).casefold()


def check_company(value: object) -> list[str]:
    if not isinstance(value, dict):
        return ["the answer must be one JSON object"]
    problems: list[str] = []
    if not isinstance(value.get("group_name"), str):
        problems.append("`group_name` must be a text")
    members = value.get("members")
    if not isinstance(members, list) or not all(isinstance(item, str) for item in members):
        problems.append("`members` must be a list of texts")
    return problems


def _document_counts(cards: Sequence[Card]) -> dict[str, tuple[str, int]]:
    """For each name (by its normal form): its first spelling and the number of text cards."""
    counts: dict[str, tuple[str, int]] = {}
    for card in cards:
        if card.basis != "text":
            continue
        for key in {normalize(name) for name in card.subject_entities}:
            spelling = next(n for n in card.subject_entities if normalize(n) == key)
            shown, number = counts.get(key, (" ".join(spelling.split()), 0))
            counts[key] = (shown, number + 1)
    return counts


def _request_text(counts: dict[str, tuple[str, int]]) -> str:
    ordered = sorted(counts.items(), key=lambda item: (-item[1][1], item[0]))
    lines = []
    for _key, (shown, number) in ordered:
        noun = "document" if number == 1 else "documents"
        lines.append(f"- {shown} ({number} {noun})")
    return "\n".join(lines)


def identify_company(
    cards: Sequence[Card], settings: Settings, model: ModelClient, logger: logging.Logger
) -> CompanyGroup | None:
    """The group the data room belongs to, or None when it cannot be told.

    The names come from cards made from document text only; a guess from a file name is a weak
    witness and does not count. Without a key nothing is asked (the card step already warned).
    """
    if settings.anthropic_api_key is None:
        return None
    counts = _document_counts(cards)
    if not counts:
        logger.info("company: not identified, no document names a subject")
        return None
    prompt = load_prompt(settings.catalogue_company_prompt_version)
    result = model.ask_json(prompt, _request_text(counts), COMPANY_SCHEMA, check_company)
    if not isinstance(result, JsonAnswer):
        log_cause(
            logger,
            result.reason,
            "the company of the data room could not be identified (%s)",
            result.reason,
        )
        return None
    answer = result.value
    assert isinstance(answer, dict)  # the check has accepted it
    members: list[str] = []
    for name in answer["members"]:
        key = normalize(name)
        if key in counts:
            if counts[key][0] not in members:
                members.append(counts[key][0])
        else:
            logger.warning("company member %r ignored: it is not one of the names sent", name)
    if not members:
        logger.warning("the company of the data room could not be identified (no member named)")
        return None
    group = CompanyGroup(str(answer["group_name"]).strip(), tuple(members))
    logger.info(
        "company: %s (members: %s)", group.name or "unnamed group", ", ".join(group.members)
    )
    return group


def _words(name: str) -> tuple[str, ...]:
    """The words of a name in normal form, without a legal form at the end."""
    words = [word.replace(".", "") for word in normalize(name).split()]
    while words and words[-1] in _LEGAL_FORMS:
        words.pop()
    return tuple(word for word in words if word)


def _guess_matches(guess: str, group: CompanyGroup) -> bool:
    """A guess from a file name is own when it starts a member name or the group name."""
    wanted = _words(guess)
    if not wanted:
        return False
    named = _words(group.name)
    if named and wanted[: len(named)] == named:
        return True
    return any(_words(member)[: len(wanted)] == wanted for member in group.members)


def _marked(card: Card, group: CompanyGroup) -> Card:
    if not card.subject_entities:
        return card
    if card.basis == "file_name":
        guesses = [name for name in card.subject_entities if _words(name)]
        if not guesses:  # a legal form alone names nobody
            return card
        own = any(_guess_matches(name, group) for name in guesses)
    else:
        members = {normalize(member) for member in group.members}
        own = any(normalize(name) in members for name in card.subject_entities)
    if own:
        return replace(card, company="own")
    relevance = "not_relevant" if card.basis == "file_name" else card.relevance
    return replace(card, company="other", relevance=relevance)


def mark_cards(cards: Sequence[Card], group: CompanyGroup | None) -> tuple[Card, ...]:
    """Each card marked `own`, `other` or `unknown`; without a group every card is unknown."""
    if group is None:
        return tuple(replace(card, company="unknown") for card in cards)
    return tuple(_marked(card, group) for card in cards)
