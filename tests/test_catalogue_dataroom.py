"""The whole catalogue of a data room: cards, company, unreadable files, report line."""

import json
from pathlib import Path

from catalogue_fakes import (
    COMPANY,
    FILE_NAMES,
    PerDocumentTransport,
    card_answer,
    make_model,
    pdf_document,
    settings_for,
)
from fakes import capture_logger

from esgcheck.catalogue.card import Card
from esgcheck.catalogue.dataroom import catalogue_dataroom
from esgcheck.documents import Document, ExtractionReport
from esgcheck.model.client import ModelClient


def run(
    tmp_path: Path,
    report: ExtractionReport,
    script: dict[str, list[str | Exception]],
    *,
    key: str | None = "test-key-123",
) -> tuple[tuple[Card, ...], PerDocumentTransport, list[str], ModelClient]:
    settings = settings_for(tmp_path, key=key)
    transport = PerDocumentTransport(script)
    model, _ = make_model(settings, transport)
    logger, handler = capture_logger("test-dataroom")
    cards = catalogue_dataroom(report, settings, model, logger)
    return cards, transport, handler.lines, model


def room() -> tuple[ExtractionReport, dict[str, list[str | Exception]]]:
    report = ExtractionReport(
        documents=(pdf_document("a.pdf"), pdf_document("b.pdf"), pdf_document("c.pdf")),
        unsupported=("notes/minutes.docx",),
    )
    script: dict[str, list[str | Exception]] = {
        "a.pdf": [card_answer(subject_entities=["Brimlow NV"], reliability="self_declared")],
        "b.pdf": [card_answer(subject_entities=["Brimlow NV"], reliability="primary_record")],
        "c.pdf": [card_answer(subject_entities=["Ostrava Paints AG"], reliability="third_party")],
        COMPANY: [json.dumps({"group_name": "Brimlow", "members": ["Brimlow NV"]})],
        FILE_NAMES: [
            json.dumps(
                {
                    "files": [
                        {
                            "path": "notes/minutes.docx",
                            "subject_entities": [],
                            "topics": ["minutes"],
                        }
                    ]
                }
            )
        ],
    }
    return report, script


def test_cards_are_the_documents_then_the_unreadable_files_marked_by_company(
    tmp_path: Path,
) -> None:
    report, script = room()

    cards, _, _, _ = run(tmp_path, report, script)

    assert [(c.path, c.basis, c.company) for c in cards] == [
        ("a.pdf", "text", "own"),
        ("b.pdf", "text", "own"),
        ("c.pdf", "text", "other"),
        ("notes/minutes.docx", "file_name", "unknown"),
    ]


def test_the_report_line_counts_cards_companies_and_reliability(tmp_path: Path) -> None:
    report, script = room()
    report = ExtractionReport(documents=report.documents)

    _, _, lines, _ = run(tmp_path, report, script)

    [line] = [x for x in lines if x.startswith("info:") and "catalogue:" in x]
    for part in (
        "catalogue: cards 3",
        "own 2",
        "other 1",
        "self_declared 1",
        "primary_record 1",
        "third_party 1",
    ):
        assert part in line


def test_the_report_line_counts_file_name_cards_and_unavailable_ones(tmp_path: Path) -> None:
    report, script = room()
    script["b.pdf"] = ["no"]

    _, _, lines, _ = run(tmp_path, report, script)

    [line] = [x for x in lines if "catalogue:" in x]
    assert "cards 4" in line
    assert "file_name 1" in line
    assert "unavailable 1" in line


def test_the_second_run_is_served_from_the_cache_with_the_same_cards(tmp_path: Path) -> None:
    report, script = room()
    first, _, _, _ = run(tmp_path, report, script)

    second, transport, lines, _ = run(tmp_path, report, script)

    assert second == first
    assert transport.requests == []
    [line] = [x for x in lines if "catalogue:" in x]
    assert "calls 0" in line
    assert "cached 5" in line


def test_the_line_counts_only_the_calls_of_the_catalogue(tmp_path: Path) -> None:
    report, script = room()
    settings = settings_for(tmp_path)
    transport = PerDocumentTransport(script)
    model, _ = make_model(settings, transport)
    model.calls = 7  # calls of the extraction made earlier with the same client
    logger, handler = capture_logger("test-delta")

    catalogue_dataroom(report, settings, model, logger)

    [line] = [x for x in handler.lines if "catalogue:" in x]
    assert "calls 5" in line


def test_without_a_key_every_card_is_code_only_and_unknown(tmp_path: Path) -> None:
    report, script = room()
    unread = Document("scan.pdf", "1" * 64, "pdf", ())
    report = ExtractionReport(documents=(*report.documents, unread), unsupported=report.unsupported)

    cards, transport, lines, _ = run(tmp_path, report, script, key=None)

    assert transport.requests == []
    assert {c.status for c in cards} == {"code_only"}
    assert {c.company for c in cards} == {"unknown"}
    scan = next(c for c in cards if c.path == "scan.pdf")
    assert (scan.basis, scan.relevance) == ("file_name", "possible")
    assert sum("no model data" in line for line in lines) == 1


def test_an_unread_scan_gets_a_file_name_card(tmp_path: Path) -> None:
    report, script = room()
    unread = Document("scan.pdf", "1" * 64, "pdf", ())
    report = ExtractionReport(documents=(*report.documents, unread), unsupported=report.unsupported)
    script[FILE_NAMES] = [
        json.dumps(
            {
                "files": [
                    {"path": "notes/minutes.docx", "subject_entities": [], "topics": []},
                    {"path": "scan.pdf", "subject_entities": [], "topics": []},
                ]
            }
        )
    ]

    cards, _, _, _ = run(tmp_path, report, script)

    assert [c.path for c in cards if c.basis == "file_name"] == ["notes/minutes.docx", "scan.pdf"]


def test_an_empty_data_room_gives_no_cards_and_no_request(tmp_path: Path) -> None:
    cards, transport, _, _ = run(tmp_path, ExtractionReport(), {})

    assert cards == ()
    assert transport.requests == []


def test_without_a_key_the_warning_is_given_even_when_nothing_is_readable(
    tmp_path: Path,
) -> None:
    report = ExtractionReport(unsupported=("a.docx",))

    _, _, lines, _ = run(tmp_path, report, {}, key=None)

    assert sum("no model data" in line for line in lines) == 1
