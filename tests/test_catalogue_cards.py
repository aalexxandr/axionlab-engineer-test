"""Document cards from recorded model answers."""

from pathlib import Path
from typing import Any

from catalogue_fakes import (
    PerDocumentTransport,
    card_answer,
    make_model,
    pdf_document,
    settings_for,
)
from fakes import capture_logger

from esgcheck.catalogue.card import Card, Section
from esgcheck.catalogue.cards import build_cards
from esgcheck.catalogue.outline import SheetOutline
from esgcheck.documents import NOT_RECOGNIZED, Document, Unit
from esgcheck.model.client import KeyRejectedError, ModelClient, ModelError

PATH = "report.pdf"


def cards_for(
    tmp_path: Path, answers: list[str], text: str = "Brimlow NV annual waste report 2025"
) -> tuple[tuple[Card, ...], PerDocumentTransport, list[str]]:
    settings = settings_for(tmp_path)
    transport = PerDocumentTransport({PATH: list(answers)})
    model, _ = make_model(settings, transport)
    logger, handler = capture_logger("test-cards")
    cards = build_cards([pdf_document(PATH, text)], settings, model, logger)
    return cards, transport, handler.lines


def test_a_card_from_a_recorded_answer(tmp_path: Path) -> None:
    cards, _, _ = cards_for(tmp_path, [card_answer(topics=["waste"], languages=["en"])])

    [card] = cards
    assert card.path == PATH
    assert card.status == "ok"
    assert card.basis == "text"
    assert card.subject_entities == ("Brimlow NV",)
    assert card.issuer == "Brimlow NV"
    assert card.reliability == "primary_record"
    assert card.document_date == "2026-02-10"
    assert (card.period_start, card.period_end) == ("2025-01-01", "2025-12-31")
    assert card.languages == ("en",)
    assert card.topics == ("waste",)
    assert card.describes_structure is False
    assert card.outline is None
    assert card.truncated is False


def test_an_unknown_reliability_is_corrected_by_one_retry(tmp_path: Path) -> None:
    cards, transport, _ = cards_for(
        tmp_path, [card_answer(reliability="audited"), card_answer(reliability="third_party")]
    )

    [card] = cards
    assert len(transport.requests) == 2
    assert card.reliability == "third_party"
    assert card.status == "ok"


def test_the_document_date_and_the_period_are_separate_fields(tmp_path: Path) -> None:
    cards, _, _ = cards_for(
        tmp_path,
        [
            card_answer(
                document_date="2026-03-01", period_start="2024-01-01", period_end="2024-12-31"
            )
        ],
    )

    [card] = cards
    assert card.document_date == "2026-03-01"
    assert card.period_end == "2024-12-31"


def test_an_unknown_document_date_is_fine(tmp_path: Path) -> None:
    cards, _, _ = cards_for(tmp_path, [card_answer(document_date=None)])

    [card] = cards
    assert card.document_date is None
    assert card.status == "ok"


def test_a_period_in_the_wrong_order_is_retried_and_may_become_unknown(tmp_path: Path) -> None:
    cards, transport, _ = cards_for(
        tmp_path,
        [
            card_answer(period_start="2025-12-31", period_end="2025-01-01"),
            card_answer(period_start=None, period_end=None),
        ],
    )

    [card] = cards
    assert len(transport.requests) == 2
    assert (card.period_start, card.period_end) == (None, None)
    assert card.status == "ok"


def test_a_period_with_only_one_end_is_accepted(tmp_path: Path) -> None:
    cards, _, _ = cards_for(tmp_path, [card_answer(period_start="2025-01-01", period_end=None)])

    assert (cards[0].period_start, cards[0].period_end) == ("2025-01-01", None)


def test_a_date_that_is_not_a_date_twice_makes_the_card_unavailable(tmp_path: Path) -> None:
    cards, _, _ = cards_for(tmp_path, [card_answer(document_date="31/02/2025")])

    [card] = cards
    assert card.status == "unavailable"
    assert card.cause == "the model answer did not pass the check"


def test_dates_must_be_written_year_month_day_and_exist(tmp_path: Path) -> None:
    for number, bad in enumerate(["2025-1-5", "2025-02-30", "20250105", "yesterday", ""]):
        cards, _, _ = cards_for(tmp_path / f"case{number}", [card_answer(document_date=bad)])

        assert cards[0].status == "unavailable", bad


def test_names_are_stripped_and_repeated_names_are_listed_once(tmp_path: Path) -> None:
    cards, _, _ = cards_for(
        tmp_path,
        [
            card_answer(
                subject_entities=[" Brimlow NV ", "Brimlow NV", "", "Ostrava Paints AG"],
                languages=["EN", "nl"],
                topics=["Waste", "waste"],
            )
        ],
    )

    [card] = cards
    assert card.subject_entities == ("Brimlow NV", "Ostrava Paints AG")
    assert card.languages == ("en", "nl")
    assert card.topics == ("waste",)


def test_a_section_at_a_real_address_is_kept(tmp_path: Path) -> None:
    cards, _, _ = cards_for(
        tmp_path, [card_answer(sections=[{"title": "Intro", "address": "page 1"}])]
    )

    assert cards[0].sections == (Section("Intro", "page 1"),)


def test_a_section_at_an_address_that_does_not_exist_is_dropped_with_a_warning(
    tmp_path: Path,
) -> None:
    cards, _, lines = cards_for(
        tmp_path, [card_answer(sections=[{"title": "Ghost", "address": "page 999"}])]
    )

    [card] = cards
    assert card.sections == ()
    assert card.status == "ok"
    assert any(
        line.startswith("warning:") and "page 999" in line and PATH in line for line in lines
    )


def run(
    tmp_path: Path,
    documents: list[Document],
    script: dict[str, list[str | Exception]],
    **overrides: Any,
) -> tuple[tuple[Card, ...], PerDocumentTransport, list[str], ModelClient]:
    settings = settings_for(tmp_path, **overrides)
    transport = PerDocumentTransport(script)
    model, _ = make_model(settings, transport)
    logger, handler = capture_logger("test-cards-many")
    cards = build_cards(documents, settings, model, logger)
    return cards, transport, handler.lines, model


def test_every_document_gets_the_card_recorded_for_its_own_path(tmp_path: Path) -> None:
    paths = [f"doc{number}.pdf" for number in range(8)]
    script: dict[str, list[str | Exception]] = {
        path: [card_answer(summary=f"about {path}")] for path in paths
    }

    cards, _, _, _ = run(tmp_path, [pdf_document(path) for path in paths], script)

    assert [card.path for card in cards] == paths
    assert [card.summary for card in cards] == [f"about {path}" for path in paths]


def test_an_answer_that_is_not_json_is_retried_once(tmp_path: Path) -> None:
    cards, transport, _, _ = run(
        tmp_path, [pdf_document(PATH)], {PATH: ["sorry, here it is:", card_answer()]}
    )

    assert cards[0].status == "ok"
    assert len(transport.requests) == 2


def test_a_card_that_fails_twice_is_unavailable_and_the_others_are_fine(tmp_path: Path) -> None:
    cards, _, lines, _ = run(
        tmp_path,
        [pdf_document("bad.pdf"), pdf_document("good.pdf")],
        {"bad.pdf": ["no"], "good.pdf": [card_answer()]},
    )

    bad, good = cards
    assert (bad.status, good.status) == ("unavailable", "ok")
    assert bad.cause == "the model answer did not pass the check"
    assert any(line.startswith("warning:") and "bad.pdf" in line for line in lines)
    assert not any("good.pdf" in line for line in lines if line.startswith("warning:"))


def test_a_transport_failure_gives_an_unavailable_card_with_the_cause(tmp_path: Path) -> None:
    cards, _, _, _ = run(
        tmp_path, [pdf_document(PATH)], {PATH: [ModelError("request failed (HTTP 400)")]}
    )

    assert cards[0].status == "unavailable"
    assert cards[0].cause == "request failed (HTTP 400)"


def test_a_rejected_key_makes_every_card_unavailable_after_one_request(tmp_path: Path) -> None:
    documents = [pdf_document(f"d{number}.pdf") for number in range(3)]
    script: dict[str, list[str | Exception]] = {
        document.path: [KeyRejectedError("HTTP 401")] for document in documents
    }

    cards, transport, _, _ = run(tmp_path, documents, script, max_parallel_requests=1)

    assert len(transport.requests) == 1
    assert [card.status for card in cards] == ["unavailable"] * 3
    assert {card.cause for card in cards} == {"the Anthropic API key was rejected"}


def test_a_scan_with_some_unrecognised_pages_lists_them(tmp_path: Path) -> None:
    document = Document(
        "scan.pdf",
        "0" * 64,
        "pdf",
        (
            Unit("page 1", "Certificate text", "ocr"),
            Unit("page 2", "", "ocr", flags=frozenset({NOT_RECOGNIZED})),
        ),
    )

    cards, _, _, _ = run(tmp_path, [document], {"scan.pdf": [card_answer()]})

    [card] = cards
    assert card.status == "ok"
    assert card.basis == "text"
    assert card.unrecognised_pages == ("page 2",)


def test_a_document_without_any_recognised_text_gets_no_model_card_here(tmp_path: Path) -> None:
    unread = Document(
        "unread.pdf",
        "0" * 64,
        "pdf",
        (Unit("page 1", "", "ocr", flags=frozenset({NOT_RECOGNIZED})),),
    )
    empty = Document("empty.csv", "0" * 64, "csv", ())

    cards, transport, _, _ = run(
        tmp_path, [unread, empty, pdf_document(PATH)], {PATH: [card_answer()]}
    )

    assert [card.path for card in cards] == [PATH]
    assert len(transport.requests) == 1


def test_a_workbook_card_has_the_outline_and_the_sections_from_the_model(tmp_path: Path) -> None:
    units = tuple(
        Unit(f"Main!{row}", f"A{row}: line {row}", "cell", business_id="1.1" if row == 1 else None)
        for row in range(1, 21)
    )
    document = Document("book.xlsx", "0" * 64, "xlsx", units)

    cards, transport, _, _ = run(
        tmp_path,
        [document],
        {"book.xlsx": [card_answer(sections=[{"title": "Social", "address": "Main!12"}])]},
    )

    [card] = cards
    assert card.outline == (SheetOutline("Main", 20, False, "1.1", "1.1"),)
    assert card.sections == (Section("Social", "Main!12"),)
    assert "[Main!1] (1.1) A1: line 1" in transport.requests[0].input_text


def test_a_long_document_is_sent_shortened_and_the_card_says_so(tmp_path: Path) -> None:
    units = tuple(Unit(f"row {n}", f"item: value {n}", "csv_row") for n in range(1, 501))
    document = Document("big.csv", "0" * 64, "csv", units)

    cards, transport, _, _ = run(
        tmp_path, [document], {"big.csv": [card_answer()]}, catalogue_max_input_chars=2000
    )

    assert cards[0].truncated is True
    assert len(transport.requests[0].input_text) <= 2000


def test_a_second_run_over_the_same_documents_makes_no_call(tmp_path: Path) -> None:
    documents = [pdf_document(f"d{number}.pdf") for number in range(3)]
    script: dict[str, list[str | Exception]] = {
        document.path: [card_answer(summary=document.path)] for document in documents
    }
    first, _, _, _ = run(tmp_path, documents, script)

    second, transport, _, model = run(tmp_path, documents, script)

    assert second == first
    assert transport.requests == []
    assert (model.calls, model.cached) == (0, 3)


def run_without_key(
    tmp_path: Path, documents: list[Document]
) -> tuple[tuple[Card, ...], list[str], PerDocumentTransport]:
    settings = settings_for(tmp_path, key=None)
    transport = PerDocumentTransport({})
    model, _ = make_model(settings, None)
    logger, handler = capture_logger("test-cards-nokey")
    return build_cards(documents, settings, model, logger), handler.lines, transport


def test_without_a_key_every_document_gets_a_code_only_card(tmp_path: Path) -> None:
    units = tuple(Unit(f"Main!{row}", f"A{row}: x", "cell") for row in range(1, 4))
    book = Document("book.xlsx", "0" * 64, "xlsx", units)

    cards, _, transport = run_without_key(tmp_path, [book, pdf_document(PATH)])

    assert transport.requests == []
    book_card, pdf_card = cards
    assert book_card.status == "code_only"
    assert book_card.outline == (SheetOutline("Main", 3, False, None, None),)
    assert book_card.reliability == "unknown"
    assert book_card.company == "unknown"
    assert book_card.subject_entities == ()
    assert pdf_card.status == "code_only"
    assert pdf_card.outline is None


def test_without_a_key_there_is_one_warning_however_many_documents(tmp_path: Path) -> None:
    documents = [pdf_document(f"d{number}.pdf") for number in range(4)]

    _, lines, _ = run_without_key(tmp_path, documents)

    warnings = [line for line in lines if line.startswith("warning:")]
    assert len(warnings) == 1
    assert "no model data" in warnings[0]


def test_without_a_key_a_data_room_without_documents_has_no_warning(tmp_path: Path) -> None:
    cards, lines, _ = run_without_key(tmp_path, [])

    assert cards == ()
    assert lines == []


def test_without_a_key_a_partly_recognised_scan_still_lists_its_lost_pages(tmp_path: Path) -> None:
    document = Document(
        "scan.pdf",
        "0" * 64,
        "pdf",
        (
            Unit("page 1", "text", "ocr"),
            Unit("page 2", "", "ocr", flags=frozenset({NOT_RECOGNIZED})),
        ),
    )

    cards, _, _ = run_without_key(tmp_path, [document])

    assert cards[0].unrecognised_pages == ("page 2",)


def test_names_that_differ_only_in_inner_spaces_are_one_name(tmp_path: Path) -> None:
    cards, _, _ = cards_for(
        tmp_path, [card_answer(subject_entities=["Brimlow  NV", "Brimlow NV", "Ostrava Paints AG"])]
    )

    assert cards[0].subject_entities == ("Brimlow NV", "Ostrava Paints AG")


def test_a_section_without_a_title_is_dropped_for_that_reason(tmp_path: Path) -> None:
    cards, _, lines = cards_for(
        tmp_path, [card_answer(sections=[{"title": " ", "address": "page 1"}])]
    )

    assert cards[0].sections == ()
    [warning] = [line for line in lines if line.startswith("warning:")]
    assert "no title" in warning
    assert "does not exist" not in warning
