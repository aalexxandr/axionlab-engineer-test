"""Cards of files that could not be read: described by their path alone."""

import logging
from collections.abc import Sequence

from esgcheck.catalogue.card import Card
from esgcheck.catalogue.cards import clean_lower, clean_texts, is_unread
from esgcheck.documents import ExtractionReport
from esgcheck.log import log_cause
from esgcheck.model.client import JsonAnswer, ModelClient
from esgcheck.model.prompts import load_prompt
from esgcheck.settings import Settings

FILE_NAME_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "files": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "subject_entities": {"type": "array", "items": {"type": "string"}},
                    "topics": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["path", "subject_entities", "topics"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["files"],
    "additionalProperties": False,
}


def unreadable_paths(report: ExtractionReport) -> list[str]:
    """Paths of unsupported files, files with a read error and documents with no readable text."""
    paths = {
        *report.unsupported,
        *(error.path for error in report.errors),
        *(document.path for document in report.documents if is_unread(document)),
    }
    return sorted(paths)


def check_files(value: object) -> list[str]:
    if not isinstance(value, dict) or not isinstance(value.get("files"), list):
        return ["the answer must be one JSON object with a list `files`"]
    problems: list[str] = []
    for position, item in enumerate(value["files"], start=1):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            problems.append(f"entry {position} must be an object with a text `path`")
            continue
        for field in ("subject_entities", "topics"):
            entries = item.get(field)
            if not isinstance(entries, list) or not all(isinstance(e, str) for e in entries):
                problems.append(f"entry {position}: `{field}` must be a list of texts")
    return problems


def _batches(paths: Sequence[str], limit: int) -> list[list[str]]:
    """Paths grouped in order so that each request text fits the limit (a long path goes alone)."""
    batches: list[list[str]] = []
    size = 0
    for path in paths:
        if batches and size + 1 + len(path) <= limit:
            batches[-1].append(path)
            size += 1 + len(path)
        else:
            batches.append([path])
            size = len(path)
    return batches


def _failed(path: str, cause: str) -> Card:
    return Card(path=path, status="unavailable", basis="file_name", cause=cause)


def build_file_name_cards(
    paths: Sequence[str], settings: Settings, model: ModelClient, logger: logging.Logger
) -> tuple[Card, ...]:
    """One card per distinct path, in order, made from the path alone."""
    unique = list(dict.fromkeys(paths))
    if settings.anthropic_api_key is None:
        return tuple(Card(path=p, status="code_only", basis="file_name") for p in unique)
    prompt = load_prompt(settings.catalogue_file_name_prompt_version)

    def ask(batch: list[str]) -> list[Card]:
        result = model.ask_json(prompt, "\n".join(batch), FILE_NAME_SCHEMA, check_files)
        if not isinstance(result, JsonAnswer):
            log_cause(
                logger,
                result.reason,
                "%d files: no card from the model (%s)",
                len(batch),
                result.reason,
            )
            return [_failed(path, result.reason) for path in batch]
        answer = result.value
        assert isinstance(answer, dict)  # the check has accepted it
        entries = {item["path"]: item for item in answer["files"] if item["path"] in batch}
        cards: list[Card] = []
        for path in batch:
            item = entries.get(path)
            if item is None:
                cards.append(_failed(path, "the model gave no entry for this file"))
                continue
            cards.append(
                Card(
                    path=path,
                    status="ok",
                    basis="file_name",
                    subject_entities=clean_texts(item["subject_entities"]),
                    topics=clean_lower(item["topics"]),
                )
            )
        return cards

    batches = model.map_parallel(ask, _batches(unique, settings.catalogue_max_input_chars))
    return tuple(card for batch in batches for card in batch)
