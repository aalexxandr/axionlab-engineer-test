"""Cards of files that could not be read, from their paths."""

import json
from pathlib import Path
from typing import Any

from catalogue_fakes import FILE_NAMES, PerDocumentTransport, make_model, settings_for
from fakes import capture_logger

from esgcheck.catalogue.card import Card
from esgcheck.catalogue.file_cards import build_file_name_cards, unreadable_paths
from esgcheck.documents import (
    NOT_RECOGNIZED,
    Document,
    ExtractionReport,
    FileError,
    Unit,
)
from esgcheck.model.client import ModelError


def entry(path: str, *subjects: str, topics: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"path": path, "subject_entities": list(subjects), "topics": list(topics)}


def files_answer(*entries: dict[str, Any]) -> str:
    return json.dumps({"files": list(entries)})


def build(
    tmp_path: Path,
    paths: list[str],
    script: list[str | Exception] | None,
    *,
    key: str | None = "test-key-123",
    **overrides: Any,
) -> tuple[tuple[Card, ...], PerDocumentTransport, list[str]]:
    settings = settings_for(tmp_path, key=key, **overrides)
    transport = PerDocumentTransport({FILE_NAMES: script or ["unused"]})
    model, _ = make_model(settings, transport)
    logger, handler = capture_logger("test-file-cards")
    return build_file_name_cards(paths, settings, model, logger), transport, handler.lines


def test_an_unsupported_file_gets_a_card_from_its_path(tmp_path: Path) -> None:
    path = "notes/minutes 2025.docx"

    cards, _, _ = build(
        tmp_path, [path], [files_answer(entry(path, "Brimlow", topics=("minutes",)))]
    )

    [card] = cards
    assert card.path == path
    assert card.basis == "file_name"
    assert card.status == "ok"
    assert card.subject_entities == ("Brimlow",)
    assert card.topics == ("minutes",)
    assert card.relevance == "possible"
    assert card.company == "unknown"


def test_the_request_has_one_path_per_line_and_nothing_else(tmp_path: Path) -> None:
    paths = ["a/one.docx", "two.tif"]

    _, transport, _ = build(tmp_path, paths, [files_answer(entry(paths[0]), entry(paths[1]))])

    [request] = transport.requests
    assert request.input_text == "a/one.docx\ntwo.tif"


def test_a_path_the_model_skipped_gets_an_unavailable_card(tmp_path: Path) -> None:
    cards, _, _ = build(tmp_path, ["a.docx", "b.docx"], [files_answer(entry("a.docx", "X"))])

    a, b = cards
    assert a.status == "ok"
    assert b.status == "unavailable"
    assert b.cause == "the model gave no entry for this file"


def test_an_entry_for_a_path_that_was_not_sent_is_ignored(tmp_path: Path) -> None:
    cards, _, _ = build(
        tmp_path, ["a.docx"], [files_answer(entry("a.docx"), entry("invented.docx", "Y"))]
    )

    assert [card.path for card in cards] == ["a.docx"]


def test_the_same_path_twice_gets_one_card(tmp_path: Path) -> None:
    cards, transport, _ = build(tmp_path, ["a.docx", "a.docx"], [files_answer(entry("a.docx"))])

    assert [card.path for card in cards] == ["a.docx"]
    assert transport.requests[0].input_text == "a.docx"


def test_many_paths_are_split_into_requests_that_each_fit_the_limit(tmp_path: Path) -> None:
    paths = [f"folder/file_{number:03d}.docx" for number in range(40)]
    everything = files_answer(*(entry(path) for path in paths))

    cards, transport, _ = build(tmp_path, paths, [everything], catalogue_max_input_chars=100)

    assert len(transport.requests) > 1
    assert all(len(request.input_text) <= 100 for request in transport.requests)
    sent = [line for request in transport.requests for line in request.input_text.splitlines()]
    assert sorted(sent) == paths
    assert [card.path for card in cards] == paths


def test_one_path_longer_than_the_limit_is_sent_alone(tmp_path: Path) -> None:
    long = "x" * 300 + ".docx"

    cards, transport, _ = build(
        tmp_path,
        [long, "b.docx"],
        [files_answer(entry(long), entry("b.docx"))],
        catalogue_max_input_chars=100,
    )

    assert sorted(request.input_text for request in transport.requests) == sorted([long, "b.docx"])
    assert len(cards) == 2


def test_without_a_key_the_cards_are_code_only_and_nothing_is_sent(tmp_path: Path) -> None:
    cards, transport, _ = build(tmp_path, ["a.docx"], None, key=None)

    assert transport.requests == []
    [card] = cards
    assert (card.status, card.basis, card.relevance) == ("code_only", "file_name", "possible")
    assert card.subject_entities == ()


def test_a_failed_request_gives_unavailable_cards_and_one_warning(tmp_path: Path) -> None:
    cards, _, lines = build(
        tmp_path, ["a.docx", "b.docx"], [ModelError("request failed (HTTP 400)")]
    )

    assert [card.status for card in cards] == ["unavailable", "unavailable"]
    assert {card.cause for card in cards} == {"request failed (HTTP 400)"}
    assert len([line for line in lines if line.startswith("warning:")]) == 1


def test_an_answer_that_is_not_json_twice_gives_unavailable_cards(tmp_path: Path) -> None:
    cards, transport, _ = build(tmp_path, ["a.docx"], ["no"])

    assert cards[0].status == "unavailable"
    assert len(transport.requests) == 2


def test_no_paths_means_no_request(tmp_path: Path) -> None:
    cards, transport, lines = build(tmp_path, [], None)

    assert cards == ()
    assert transport.requests == []
    assert lines == []


def scan(path: str, *flags: bool) -> Document:
    units = tuple(
        Unit(
            f"page {n}",
            "" if lost else "text",
            "ocr",
            flags=frozenset({NOT_RECOGNIZED}) if lost else frozenset(),
        )
        for n, lost in enumerate(flags, start=1)
    )
    return Document(path, "0" * 64, "pdf", units)


def test_the_unreadable_files_are_the_unsupported_the_broken_and_the_unread(tmp_path: Path) -> None:
    report = ExtractionReport(
        documents=(
            Document("readable.pdf", "0" * 64, "pdf", (Unit("page 1", "text", "text_layer"),)),
            scan("unread.pdf", True, True),
            scan("partly.pdf", False, True),
            Document("empty.csv", "0" * 64, "csv", ()),
        ),
        unsupported=("z/notes.docx", "a.tif"),
        errors=(FileError("broken.pdf", "damaged file"),),
    )

    assert unreadable_paths(report) == [
        "a.tif",
        "broken.pdf",
        "empty.csv",
        "unread.pdf",
        "z/notes.docx",
    ]
