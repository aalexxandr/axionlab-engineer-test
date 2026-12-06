"""The catalogue of a whole data room: cards, the company, unreadable files, the report line."""

import logging
from collections import Counter

from esgcheck.catalogue.card import RELIABILITY_TYPES, Card
from esgcheck.catalogue.cards import build_cards, is_unread
from esgcheck.catalogue.company import identify_company, mark_cards
from esgcheck.catalogue.file_cards import build_file_name_cards, unreadable_paths
from esgcheck.documents import ExtractionReport
from esgcheck.model.client import ModelClient
from esgcheck.settings import Settings


def catalogue_dataroom(
    report: ExtractionReport, settings: Settings, model: ModelClient, logger: logging.Logger
) -> tuple[Card, ...]:
    """Cards of all documents (in order), then cards of the unreadable files, marked by company.

    The company is found from the cards made from document text only; the guessed subjects of
    file names are compared with it afterwards.
    """
    calls, cached = model.calls, model.cached
    readable = [document for document in report.documents if not is_unread(document)]
    text_cards = build_cards(readable, settings, model, logger)
    names = unreadable_paths(report)
    if settings.anthropic_api_key is None and names and not readable:
        logger.warning("the catalogue has no model data: there is no Anthropic key")
    group = identify_company(text_cards, settings, model, logger)
    name_cards = build_file_name_cards(names, settings, model, logger)
    cards = mark_cards([*text_cards, *name_cards], group)
    logger.info(_line(cards, model.calls - calls, model.cached - cached))
    return cards


def _line(cards: tuple[Card, ...], calls: int, cached: int) -> str:
    company = Counter(card.company for card in cards)
    reliability = Counter(card.reliability for card in cards)
    kinds = (*RELIABILITY_TYPES, "unknown")
    return (
        f"catalogue: cards {len(cards)} | "
        + " ".join(f"{name} {company[name]}" for name in ("own", "other", "unknown"))
        + " | "
        + " ".join(f"{name} {reliability[name]}" for name in kinds)
        + f" | file_name {sum(card.basis == 'file_name' for card in cards)}"
        + f" | unavailable {sum(card.status == 'unavailable' for card in cards)}"
        + f" | calls {calls} | cached {cached}"
    )
