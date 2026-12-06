"""Which documents the perimeter request is built from."""

from catalogue_fakes import pdf_document
from fakes import capture_logger

from esgcheck.catalogue.card import Card
from esgcheck.catalogue.text import document_text
from esgcheck.documents import Document
from esgcheck.perimeter.build import full_text, select_documents

LIMIT = 5000


def card(path: str, company: str = "own", structure: bool = True, status: str = "ok") -> Card:
    return Card(path=path, status=status, company=company, describes_structure=structure)  # type: ignore[arg-type]


def sized(path: str, size: int) -> Document:
    """A one-page document whose request text is exactly `size` characters long."""
    bare = len(document_text(pdf_document(path, ""), 10**9).text)
    return pdf_document(path, "x" * (size - bare))


def select(
    cards: list[Card], documents: list[Document], limit: int = LIMIT
) -> tuple[list[str], list[str]]:
    logger, handler = capture_logger("test-select")
    chosen = select_documents(cards, documents, limit, logger)
    return [document.path for document in chosen], handler.lines


def test_only_own_structure_documents_are_chosen() -> None:
    cards = [card("sale.pdf"), card("waste.xlsx", structure=False), card("other.pdf", "other")]
    documents = [pdf_document(c.path) for c in cards]

    paths, _ = select(cards, documents)

    assert paths == ["sale.pdf"]


def test_unknown_company_and_unavailable_cards_are_not_chosen() -> None:
    cards = [card("a.pdf", "unknown"), card("b.pdf", status="unavailable"), card("c.pdf")]
    documents = [pdf_document(c.path) for c in cards]

    paths, _ = select(cards, documents)

    assert paths == ["c.pdf"]


def test_a_card_whose_document_was_not_extracted_is_skipped() -> None:
    paths, _ = select([card("gone.pdf"), card("a.pdf")], [pdf_document("a.pdf")])

    assert paths == ["a.pdf"]


def test_no_structure_documents_gives_nothing() -> None:
    paths, lines = select([card("a.pdf", structure=False)], [pdf_document("a.pdf")])

    assert paths == []
    assert lines == []


def test_the_largest_documents_are_left_out_whole_until_the_rest_fits() -> None:
    documents = [sized("small.pdf", 1000), sized("big.xlsx", 8000)]

    paths, lines = select([card("small.pdf"), card("big.xlsx")], documents)

    assert paths == ["small.pdf"]
    [warning] = [line for line in lines if line.startswith("warning:")]
    assert "big.xlsx" in warning


def test_the_chosen_texts_with_their_separators_fit_the_limit() -> None:
    documents = [sized(f"d{n}.pdf", 1500) for n in range(5)]

    paths, lines = select([card(d.path) for d in documents], documents)

    texts = [full_text(d) for d in documents if d.path in paths]
    assert len("\n\n".join(texts)) <= LIMIT
    assert len(paths) == 3
    assert len([line for line in lines if line.startswith("warning:")]) == 2


def test_documents_of_equal_size_are_left_out_from_the_end_and_order_is_kept() -> None:
    documents = [sized("a.pdf", 2000), sized("b.pdf", 2000), sized("c.pdf", 2000)]

    paths, _ = select([card(d.path) for d in documents], documents)

    assert paths == ["a.pdf", "b.pdf"]


def test_a_document_alone_over_the_limit_is_left_out() -> None:
    paths, lines = select([card("huge.pdf")], [sized("huge.pdf", 9000)])

    assert paths == []
    assert any("huge.pdf" in line for line in lines)
