"""Building the perimeter from recorded answers: selection, quote check, dates, report line."""

from datetime import date
from pathlib import Path
from typing import Any

from catalogue_fakes import PERIMETER, PerDocumentTransport, make_model, settings_for
from fakes import capture_logger
from perimeter_fakes import declared, entity, event, perimeter_answer

from esgcheck.catalogue.card import Card
from esgcheck.documents import Document, Unit
from esgcheck.model.client import ModelError
from esgcheck.perimeter.build import build_perimeter
from esgcheck.perimeter.model import Discrepancy, Perimeter

SALE = "The transfer of the Kessel site to Varno BV closed on 14 May 2024."
CLOSURE = "Production at the Kessel site stopped on 30 November 2023."
EXCLUDED = "The Kessel site is excluded from the reporting boundary for 2024 and 2025."


def pdf(path: str, *pages: str) -> Document:
    units = tuple(Unit(f"page {n}", text, "text_layer") for n, text in enumerate(pages, start=1))
    return Document(path, "0" * 64, "pdf", units)


def card(
    path: str,
    *,
    company: str = "own",
    structure: bool = True,
    reliability: str = "primary_record",
) -> Card:
    return Card(
        path=path,
        status="ok",
        company=company,  # type: ignore[arg-type]
        describes_structure=structure,
        reliability=reliability,
    )


DOCUMENTS = [
    pdf("sale.pdf", "Share purchase agreement.", f"{CLOSURE} {SALE}"),
    pdf("report.pdf", EXCLUDED),
]
CARDS = [card("sale.pdf"), card("report.pdf", reliability="self_declared")]


def build(
    tmp_path: Path,
    answers: list[str | Exception] | None,
    *,
    cards: list[Card] | None = None,
    documents: list[Document] | None = None,
    key: str | None = "test-key-123",
    **overrides: Any,
) -> tuple[Perimeter, PerDocumentTransport, list[str]]:
    settings = settings_for(tmp_path, key=key, **overrides)
    transport = PerDocumentTransport({PERIMETER: answers or ["unused"]})
    model, _ = make_model(settings, transport)
    logger, handler = capture_logger("test-perimeter")
    perimeter = build_perimeter(
        CARDS if cards is None else cards,
        DOCUMENTS if documents is None else documents,
        settings,
        model,
        logger,
    )
    return perimeter, transport, handler.lines


def warnings(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith("warning:")]


SOLD = entity("Kessel site", event(SALE, address="page 2"))


# Selection


def test_only_own_structure_documents_are_sent(tmp_path: Path) -> None:
    cards = [
        card("sale.pdf"),
        card("waste.xlsx", structure=False),
        card("other.pdf", company="other"),
    ]
    documents = [pdf("sale.pdf", SALE), pdf("waste.xlsx", "waste"), pdf("other.pdf", "other")]

    _, transport, _ = build(tmp_path, [perimeter_answer([])], cards=cards, documents=documents)

    [request] = transport.requests
    assert "Document: sale.pdf" in request.input_text
    assert SALE in request.input_text
    assert "waste.xlsx" not in request.input_text
    assert "other.pdf" not in request.input_text


def test_no_structure_documents_means_no_request_and_an_empty_perimeter(tmp_path: Path) -> None:
    perimeter, transport, lines = build(tmp_path, None, cards=[card("sale.pdf", structure=False)])

    assert transport.requests == []
    assert perimeter == Perimeter()
    assert any("no document describes the company structure" in w for w in warnings(lines))


def test_too_many_structure_documents_leaves_the_largest_out(tmp_path: Path) -> None:
    documents = [pdf("small.pdf", "s" * 900), pdf("big.xlsx", "b" * 8000)]
    cards = [card("small.pdf"), card("big.xlsx")]

    _, transport, lines = build(
        tmp_path,
        [perimeter_answer([])],
        cards=cards,
        documents=documents,
        perimeter_max_input_chars=5000,
    )

    [request] = transport.requests
    assert "small.pdf" in request.input_text
    assert "big.xlsx" not in request.input_text
    assert any("big.xlsx" in w for w in warnings(lines))


# Control periods


def test_a_site_sold_during_a_year(tmp_path: Path) -> None:
    perimeter, _, _ = build(tmp_path, [perimeter_answer([SOLD])])

    [kessel] = perimeter.entities
    assert kessel.name == "Kessel site"
    assert (kessel.start, kessel.end) == (None, date(2024, 5, 14))
    [sale] = kessel.events
    assert (sale.type, sale.role, sale.path, sale.address) == (
        "sale",
        "control_end",
        "sale.pdf",
        "page 2",
    )


def test_a_closure_of_operations_is_not_the_end_of_control(tmp_path: Path) -> None:
    site = entity(
        "Kessel site",
        event(CLOSURE, type="closure", role="context", date="2023-11-30", address="page 2"),
        event(SALE, address="page 2"),
    )

    perimeter, _, _ = build(tmp_path, [perimeter_answer([site])])

    [kessel] = perimeter.entities
    assert kessel.end == date(2024, 5, 14)
    assert [e.type for e in kessel.events] == ["closure", "sale"]


def test_two_end_dates_give_the_later_one_and_a_warning(tmp_path: Path) -> None:
    earlier = "Closing date: 01.03.2024."
    documents = [pdf("sale.pdf", earlier, SALE)]
    site = entity(
        "Kessel site",
        event(earlier, date="2024-03-01", address="page 1"),
        event(SALE, address="page 2"),
    )

    perimeter, _, lines = build(
        tmp_path, [perimeter_answer([site])], cards=[card("sale.pdf")], documents=documents
    )

    assert perimeter.entities[0].end == date(2024, 5, 14)
    assert any("Kessel site" in w for w in warnings(lines))


def test_two_start_dates_give_the_earlier_one(tmp_path: Path) -> None:
    documents = [pdf("deed.pdf", "Acquired on 1 July 2025.", "Completed on 3 July 2025.")]
    site = entity(
        "Lindau plant",
        event(
            "Acquired on 1 July 2025.",
            type="acquisition",
            role="control_start",
            date="2025-07-01",
            path="deed.pdf",
        ),
        event(
            "Completed on 3 July 2025.",
            type="acquisition",
            role="control_start",
            date="2025-07-03",
            path="deed.pdf",
            address="page 2",
        ),
    )

    perimeter, _, _ = build(
        tmp_path, [perimeter_answer([site])], cards=[card("deed.pdf")], documents=documents
    )

    assert perimeter.entities[0].start == date(2025, 7, 1)


def test_a_period_only_from_a_self_declared_document_is_flagged(tmp_path: Path) -> None:
    documents = [pdf("questionnaire.pdf", "The Lindau plant was acquired on 1 July 2025.")]
    site = entity(
        "Lindau plant",
        event(
            "The Lindau plant was acquired on 1 July 2025.",
            type="acquisition",
            role="control_start",
            date="2025-07-01",
            path="questionnaire.pdf",
        ),
    )

    perimeter, _, _ = build(
        tmp_path,
        [perimeter_answer([site])],
        cards=[card("questionnaire.pdf", reliability="self_declared")],
        documents=documents,
    )

    [lindau] = perimeter.entities
    assert lindau.self_declared_basis
    assert lindau.start == date(2025, 7, 1)


def test_a_period_with_a_primary_record_is_not_flagged(tmp_path: Path) -> None:
    perimeter, _, _ = build(tmp_path, [perimeter_answer([SOLD])])

    assert not perimeter.entities[0].self_declared_basis


# Quote check


def test_a_quote_with_different_spacing_and_case_is_kept(tmp_path: Path) -> None:
    documents = [pdf("sale.pdf", "Sale  closed on\n14 May 2024")]
    site = entity("Kessel site", event("sale closed on 14 May 2024"))

    perimeter, _, _ = build(
        tmp_path, [perimeter_answer([site])], cards=[card("sale.pdf")], documents=documents
    )

    assert len(perimeter.entities[0].events) == 1


def test_an_invented_quote_is_discarded_with_a_warning(tmp_path: Path) -> None:
    site = entity(
        "Kessel site",
        event("The site was sold in March 2024.", date=None),
        event(SALE, address="page 2"),
    )

    perimeter, _, lines = build(tmp_path, [perimeter_answer([site])])

    assert len(perimeter.entities[0].events) == 1
    assert perimeter.discarded == 1
    assert any("sale.pdf" in w and "page 1" in w for w in warnings(lines))


def test_an_entity_left_without_events_is_dropped(tmp_path: Path) -> None:
    site = entity("Kessel site", event("The site was sold in March 2024.", date=None))

    perimeter, _, _ = build(tmp_path, [perimeter_answer([site])])

    assert perimeter.entities == ()
    assert perimeter.discarded == 1


def test_a_quote_at_the_wrong_address_is_kept_with_the_address_corrected(tmp_path: Path) -> None:
    perimeter, _, _ = build(
        tmp_path, [perimeter_answer([entity("Kessel site", event(SALE, address="page 1"))])]
    )

    assert perimeter.entities[0].events[0].address == "page 2"


def test_an_event_citing_a_document_that_was_not_sent_is_discarded(tmp_path: Path) -> None:
    site = entity("Kessel site", event(SALE, path="invented.pdf"), event(SALE, address="page 2"))

    perimeter, _, lines = build(tmp_path, [perimeter_answer([site])])

    assert len(perimeter.entities[0].events) == 1
    assert any("invented.pdf" in w for w in warnings(lines))


def test_a_lost_end_event_makes_the_end_unknown(tmp_path: Path) -> None:
    site = entity(
        "Kessel site",
        event(CLOSURE, type="closure", role="context", date="2023-11-30", address="page 2"),
        event("Sold on 14 May 2024.", address="page 2"),
    )

    perimeter, _, _ = build(tmp_path, [perimeter_answer([site])])

    assert perimeter.entities[0].end is None


# The date is in its source


def test_a_date_written_differently_in_the_quote_is_kept(tmp_path: Path) -> None:
    text = "Closing date: 14.05.2024. The Kessel site was transferred to Varno BV."
    site = entity("Kessel site", event(text))

    perimeter, _, _ = build(
        tmp_path,
        [perimeter_answer([site])],
        cards=[card("sale.pdf")],
        documents=[pdf("sale.pdf", text)],
    )

    assert perimeter.entities[0].end == date(2024, 5, 14)


def test_a_date_elsewhere_in_the_cited_unit_is_kept(tmp_path: Path) -> None:
    text = "Deed of 14 May 2024. The Kessel site was transferred to Varno BV."
    site = entity("Kessel site", event("The Kessel site was transferred to Varno BV."))

    perimeter, _, _ = build(
        tmp_path,
        [perimeter_answer([site])],
        cards=[card("sale.pdf")],
        documents=[pdf("sale.pdf", text)],
    )

    assert perimeter.entities[0].end == date(2024, 5, 14)


def test_a_date_not_in_the_source_turns_the_event_into_context(tmp_path: Path) -> None:
    text = "The Kessel site was transferred to Varno BV."
    site = entity("Kessel site", event(text))

    perimeter, _, lines = build(
        tmp_path,
        [perimeter_answer([site])],
        cards=[card("sale.pdf")],
        documents=[pdf("sale.pdf", text)],
    )

    [kessel] = perimeter.entities
    assert kessel.end is None
    assert kessel.events[0].role == "context"
    assert any("Kessel site" in w and "sale.pdf" in w for w in warnings(lines))


# Declared boundary and discrepancies


def test_a_declared_exclusion_does_not_shorten_control_and_is_kept(tmp_path: Path) -> None:
    statement = declared("Kessel site", [2024, 2025], "excluded", EXCLUDED)

    perimeter, _, _ = build(tmp_path, [perimeter_answer([SOLD], [statement])])

    assert perimeter.entities[0].end == date(2024, 5, 14)
    [kept] = perimeter.declared
    assert (kept.entity, kept.years, kept.status, kept.path, kept.address) == (
        "Kessel site",
        (2024, 2025),
        "excluded",
        "report.pdf",
        "page 1",
    )
    assert perimeter.discrepancies == (
        Discrepancy("Kessel site", 2024, "excluded", (date(2024, 1, 1), date(2024, 5, 14))),
    )


def test_a_declared_statement_with_an_invented_quote_is_discarded(tmp_path: Path) -> None:
    statement = declared("Kessel site", [2024], "excluded", "Kessel is out of scope.")

    perimeter, _, _ = build(tmp_path, [perimeter_answer([SOLD], [statement])])

    assert perimeter.declared == ()
    assert perimeter.discrepancies == ()
    assert perimeter.discarded == 1


# Failures and the report line


def test_without_a_key_nothing_is_sent_and_the_perimeter_is_empty(tmp_path: Path) -> None:
    perimeter, transport, lines = build(tmp_path, None, key=None)

    assert transport.requests == []
    assert perimeter == Perimeter()
    assert any("perimeter was not built" in w for w in warnings(lines))
    assert len(warnings(lines)) == 1


def test_an_invalid_answer_twice_gives_an_empty_perimeter(tmp_path: Path) -> None:
    perimeter, transport, lines = build(tmp_path, ["[]"])

    assert len(transport.requests) == 2
    assert perimeter == Perimeter()
    assert any("did not pass the check" in w for w in warnings(lines))


def test_a_failed_request_gives_an_empty_perimeter_with_its_cause(tmp_path: Path) -> None:
    perimeter, _, lines = build(tmp_path, [ModelError("request failed (HTTP 400)")])

    assert perimeter == Perimeter()
    assert any("HTTP 400" in w for w in warnings(lines))


def test_the_report_line(tmp_path: Path) -> None:
    lindau = entity(
        "Lindau plant",
        event(
            "Acquired on 1 July 2025.",
            type="acquisition",
            role="control_start",
            date="2025-07-01",
            path="deed.pdf",
        ),
    )
    site = entity("Kessel site", event(SALE, address="page 2"), event("Invented.", date=None))
    documents = [*DOCUMENTS, pdf("deed.pdf", "Acquired on 1 July 2025.")]
    statement = declared("Kessel site", [2024], "excluded", EXCLUDED)

    _, _, lines = build(
        tmp_path,
        [perimeter_answer([site, lindau], [statement])],
        cards=[*CARDS, card("deed.pdf")],
        documents=documents,
    )

    [line] = [x for x in lines if x.startswith("info:") and "perimeter:" in x]
    for part in ("perimeter: entities 2", "declared 1", "discarded 1", "discrepancies 1"):
        assert part in line


def test_the_report_line_is_logged_for_an_empty_perimeter(tmp_path: Path) -> None:
    _, _, lines = build(tmp_path, None, key=None)

    assert any("perimeter: entities 0" in line for line in lines)


def test_a_second_build_is_served_from_the_cache(tmp_path: Path) -> None:
    first, _, _ = build(tmp_path, [perimeter_answer([SOLD])])

    second, transport, _ = build(tmp_path, [perimeter_answer([SOLD])])

    assert second == first
    assert transport.requests == []


def test_a_context_event_from_a_primary_record_does_not_lift_the_flag(tmp_path: Path) -> None:
    acquired = "The Lindau plant was acquired on 1 July 2025."
    renamed = "The Lindau plant was renamed."
    documents = [pdf("questionnaire.pdf", acquired), pdf("registry.pdf", renamed)]
    site = entity(
        "Lindau plant",
        event(
            acquired,
            type="acquisition",
            role="control_start",
            date="2025-07-01",
            path="questionnaire.pdf",
        ),
        event(renamed, type="other", role="context", date=None, path="registry.pdf"),
    )

    perimeter, _, _ = build(
        tmp_path,
        [perimeter_answer([site])],
        cards=[card("questionnaire.pdf", reliability="self_declared"), card("registry.pdf")],
        documents=documents,
    )

    assert perimeter.entities[0].self_declared_basis


def test_a_start_after_the_end_is_kept_with_a_warning(tmp_path: Path) -> None:
    sold = "The Kessel site was sold on 1 March 2023."
    bought = "The Kessel site was bought back on 1 July 2025."
    site = entity(
        "Kessel site",
        event(sold, date="2023-03-01", path="deed.pdf"),
        event(
            bought,
            type="acquisition",
            role="control_start",
            date="2025-07-01",
            path="deed.pdf",
            address="page 2",
        ),
    )

    perimeter, _, lines = build(
        tmp_path,
        [perimeter_answer([site])],
        cards=[card("deed.pdf")],
        documents=[pdf("deed.pdf", sold, bought)],
    )

    [kessel] = perimeter.entities
    assert (kessel.start, kessel.end) == (date(2025, 7, 1), date(2023, 3, 1))
    assert any("Kessel site" in w and "starts after it ends" in w for w in warnings(lines))


def test_when_every_structure_document_is_too_big_the_warning_says_so(tmp_path: Path) -> None:
    perimeter, transport, lines = build(
        tmp_path,
        None,
        cards=[card("big.pdf")],
        documents=[pdf("big.pdf", "b" * 9000)],
        perimeter_max_input_chars=5000,
    )

    assert transport.requests == []
    assert perimeter == Perimeter()
    assert any("none of them fits" in w for w in warnings(lines))
    assert not any("no document describes" in w for w in warnings(lines))
