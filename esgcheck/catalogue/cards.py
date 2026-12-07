"""Cards of the documents of a data room: one model request per document, checked by code."""

import logging
from collections.abc import Sequence

from esgcheck.catalogue.card import CARD_SCHEMA, Card, Section, check_card
from esgcheck.catalogue.outline import build_outline
from esgcheck.catalogue.text import document_text
from esgcheck.documents import NOT_RECOGNIZED, Document
from esgcheck.log import log_cause
from esgcheck.model.client import JsonAnswer, ModelClient
from esgcheck.model.prompts import Prompt, load_prompt
from esgcheck.settings import Settings


def clean_texts(value: object) -> tuple[str, ...]:
    """Stripped texts of a list, without empty ones and repeats (the first spelling is kept)."""
    result: list[str] = []
    seen: set[str] = set()
    for item in value if isinstance(value, list) else []:
        text = " ".join(str(item).split())  # strips, and joins runs of spaces (also no-break)
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            result.append(text)
    return tuple(result)


def clean_lower(value: object) -> tuple[str, ...]:
    return clean_texts([str(item).lower() for item in value] if isinstance(value, list) else [])


def _sections(document: Document, value: object, logger: logging.Logger) -> tuple[Section, ...]:
    known = {unit.address for unit in document.units}
    sections: list[Section] = []
    for item in value if isinstance(value, list) else []:
        title, address = str(item["title"]).strip(), str(item["address"]).strip()
        if not title:
            logger.warning("%s: section at %s dropped, it has no title", document.path, address)
        elif address not in known:
            logger.warning(
                "%s: section %r dropped, the address %s does not exist",
                document.path,
                title,
                address,
            )
        else:
            sections.append(Section(title, address))
    return tuple(sections)


def _card(document: Document, answer: JsonAnswer, truncated: bool, logger: logging.Logger) -> Card:
    value = answer.value
    assert isinstance(value, dict)  # the check has accepted it
    return Card(
        path=document.path,
        status="ok",
        subject_entities=clean_texts(value["subject_entities"]),
        issuer=(str(value["issuer"]).strip() or None) if value["issuer"] is not None else None,
        reliability=str(value["reliability"]),
        document_date=value["document_date"],
        period_start=value["period_start"],
        period_end=value["period_end"],
        languages=clean_lower(value["languages"]),
        summary=str(value["summary"]).strip(),
        topics=clean_lower(value["topics"]),
        describes_structure=bool(value["describes_structure"]),
        sections=_sections(document, value["sections"], logger),
        outline=build_outline(document),
        truncated=truncated,
        unrecognised_pages=_unrecognised(document),
    )


def _unrecognised(document: Document) -> tuple[str, ...]:
    return tuple(unit.address for unit in document.units if NOT_RECOGNIZED in unit.flags)


def _code_only(document: Document) -> Card:
    """What code alone knows about a document: its outline and its lost pages."""
    return Card(
        path=document.path,
        status="code_only",
        outline=build_outline(document),
        unrecognised_pages=_unrecognised(document),
    )


def _catalogue_one(
    document: Document,
    prompt: Prompt,
    settings: Settings,
    model: ModelClient,
    logger: logging.Logger,
) -> Card:
    text = document_text(document, settings.catalogue_max_input_chars)
    result = model.ask_json(prompt, text.text, CARD_SCHEMA, check_card)
    if isinstance(result, JsonAnswer):
        return _card(document, result, text.truncated, logger)
    return Card(
        path=document.path,
        status="unavailable",
        outline=build_outline(document),
        truncated=text.truncated,
        unrecognised_pages=_unrecognised(document),
        cause=result.reason,
    )


def is_unread(document: Document) -> bool:
    """True when no unit of the document has recognised text (nothing, or only lost pages)."""
    return all(NOT_RECOGNIZED in unit.flags for unit in document.units)


def build_cards(
    documents: Sequence[Document],
    settings: Settings,
    model: ModelClient,
    logger: logging.Logger,
) -> tuple[Card, ...]:
    """One card per readable document, in the order of `documents`.

    A document without any recognised text gets no card here; it is described by its file name.
    """
    prompt = load_prompt(settings.catalogue_card_prompt_version)
    readable = [document for document in documents if not is_unread(document)]
    if settings.anthropic_api_key is None:
        if readable:
            logger.warning("the catalogue has no model data: there is no Anthropic key")
        return tuple(_code_only(document) for document in readable)
    cards = model.map_parallel(
        lambda document: _catalogue_one(document, prompt, settings, model, logger), readable
    )
    for card in cards:
        if card.status == "unavailable":
            log_cause(logger, card.cause, "%s: no card from the model (%s)", card.path, card.cause)
    return tuple(cards)
