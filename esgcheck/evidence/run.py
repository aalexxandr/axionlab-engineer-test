"""The whole evidence search of a run: extraction, then the absence check."""

import logging
from collections.abc import Sequence

from esgcheck.catalogue.card import Card
from esgcheck.documents import Document
from esgcheck.evidence.absence import check_absence
from esgcheck.evidence.model import Evidence
from esgcheck.evidence.search import find_evidence
from esgcheck.jev.client import JevClient
from esgcheck.model.client import ModelClient
from esgcheck.objectives.model import ObjectivesFile
from esgcheck.perimeter.model import Perimeter
from esgcheck.settings import Settings


def search_evidence(
    file: ObjectivesFile,
    documents: Sequence[Document],
    cards: Sequence[Card],
    perimeter: Perimeter,
    unread: Sequence[str],
    settings: Settings,
    model: ModelClient,
    jev: JevClient,
    logger: logging.Logger,
) -> Evidence:
    """The evidence of every objective, in the order of the file, and what nobody could read."""
    found = find_evidence(file, documents, cards, perimeter, settings, model, logger)
    checked = check_absence(found, file, documents, cards, perimeter, settings, model, jev, logger)
    return Evidence(checked, tuple(unread))
