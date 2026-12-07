"""Helpers for the catalogue tests: recorded model answers, documents, a per-document transport."""

import dataclasses
import json
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fakes import Sleeps, capture_logger, model_client

from esgcheck.documents import Document, Unit
from esgcheck.model.client import ModelClient, Request
from esgcheck.settings import Secret, Settings

CARD_DEFAULTS: dict[str, Any] = {
    "subject_entities": ["Brimlow NV"],
    "issuer": "Brimlow NV",
    "reliability": "primary_record",
    "document_date": "2026-02-10",
    "period_start": "2025-01-01",
    "period_end": "2025-12-31",
    "languages": ["en"],
    "summary": "A record of the company.",
    "topics": ["waste"],
    "describes_structure": False,
    "sections": [],
}


def card_answer(**overrides: Any) -> str:
    """A recorded model answer for a card, as JSON text."""
    return json.dumps({**CARD_DEFAULTS, **overrides})


def pdf_document(path: str, text: str = "Brimlow NV annual waste report 2025") -> Document:
    return Document(path, "0" * 64, "pdf", (Unit("page 1", text, "text_layer"),))


def settings_for(tmp_path: Path, *, key: str | None = "test-key-123", **overrides: Any) -> Settings:
    return dataclasses.replace(
        Settings(),
        cache_dir=tmp_path / "cache",
        anthropic_api_key=Secret(key) if key else None,
        **overrides,
    )


@dataclass
class PerDocumentTransport:
    """Answers each request from a script kept per document path (read from the request text).

    `script` maps a path to its answers in order; the last answer repeats. The company request
    uses the key `COMPANY` and the unreadable-file request the key `FILE_NAMES`.
    """

    script: dict[str, list[str | Exception]]
    requests: list[Request] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def send(self, request: Request) -> str:
        key = _route(request)
        with self.lock:
            self.requests.append(request)
            answers = self.script[key]
            item = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(item, Exception):
            raise item
        return item

    def requests_to(self, key: str) -> list[Request]:
        return [request for request in self.requests if _route(request) == key]


COMPANY = "__company__"
PERIMETER = "__perimeter__"
FILE_NAMES = "__file_names__"
SPLIT = "__split__"


def _route(request: Request) -> str:
    """The script key of a request: a document path, or one of the two batch keys."""
    if request.prompt.version.startswith("objectives_split"):
        return SPLIT
    if request.prompt.version.startswith("catalogue_company"):
        return COMPANY
    if request.prompt.version.startswith("catalogue_file_name"):
        return FILE_NAMES
    if request.prompt.version.startswith("perimeter"):
        return PERIMETER
    match = re.search(r"^Document: (.*)$", request.input_text, re.MULTILINE)
    return match.group(1) if match else ""


def make_model(
    settings: Settings, transport: Any, name: str = "test-catalogue"
) -> tuple[ModelClient, list[str]]:
    logger, handler = capture_logger(name)
    return model_client(settings, transport, logger, Sleeps()), handler.lines
