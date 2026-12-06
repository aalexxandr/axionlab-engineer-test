"""The text of a document as it is sent to the model, and its shortening."""

from esgcheck.catalogue.text import DocumentText, document_text
from esgcheck.documents import HIDDEN_SHEET, NOT_RECOGNIZED, Document, Unit

BIG = 10_000_000


def cell(address: str, text: str, business_id: str | None = None, hidden: bool = False) -> Unit:
    flags = frozenset({HIDDEN_SHEET}) if hidden else frozenset()
    return Unit(address, text, "cell", business_id=business_id, flags=flags)


def sheet_document() -> Document:
    return Document(
        "data/report.xlsx",
        "0" * 64,
        "xlsx",
        (
            cell("S!3", "A3: Intro"),
            cell("S!4", "A4: 2.1.3 | B4: Waste", business_id="2.1.3"),
            cell("Hidden!1", "A1: secret", hidden=True),
        ),
    )


def test_the_text_has_the_path_the_kind_and_every_unit_with_its_address() -> None:
    result = document_text(sheet_document(), BIG)

    assert result.truncated is False
    lines = result.text.splitlines()
    assert lines[0] == "Document: data/report.xlsx"
    assert lines[1] == "Kind: xlsx"
    assert "[S!3] A3: Intro" in lines
    assert "[S!4] (2.1.3) A4: 2.1.3 | B4: Waste" in lines
    assert "[Hidden!1] A1: secret" in lines


def test_the_outline_comes_before_the_units() -> None:
    lines = document_text(sheet_document(), BIG).text.splitlines()

    assert 'Sheet "S": 2 rows, first business number 2.1.3, last business number 2.1.3' in lines
    assert 'Sheet "Hidden": 1 row, hidden' in lines
    assert lines.index(
        'Sheet "S": 2 rows, first business number 2.1.3, last business number 2.1.3'
    ) < lines.index("[S!3] A3: Intro")


def test_a_pdf_has_pages_and_no_outline() -> None:
    document = Document(
        "report.pdf",
        "0" * 64,
        "pdf",
        (Unit("page 1", "First page.", "text_layer"), Unit("page 2", "Second.", "text_layer")),
    )

    result = document_text(document, BIG)

    assert result == DocumentText(
        "Document: report.pdf\nKind: pdf\n\n[page 1] First page.\n[page 2] Second.", False
    )


def test_a_unit_without_a_business_number_has_no_brackets_after_the_address() -> None:
    document = Document("a.csv", "0" * 64, "csv", (Unit("row 1", "a: 1", "csv_row"),))

    assert "[row 1] a: 1" in document_text(document, BIG).text.splitlines()


def test_a_document_without_units_still_has_a_header() -> None:
    document = Document("empty.pdf", "0" * 64, "pdf", ())

    assert document_text(document, BIG) == DocumentText("Document: empty.pdf\nKind: pdf\n", False)


def csv_document(rows: int) -> Document:
    units = tuple(
        Unit(f"row {number}", f"item: value {number}", "csv_row") for number in range(1, rows + 1)
    )
    return Document("big.csv", "0" * 64, "csv", units)


def test_a_document_that_fits_exactly_is_sent_whole() -> None:
    document = csv_document(20)
    full = document_text(document, BIG)

    exact = document_text(document, len(full.text))

    assert exact == full
    assert document_text(document, len(full.text) - 1).truncated is True


def test_a_long_csv_is_cut_to_the_limit_and_flagged() -> None:
    result = document_text(csv_document(500), 2000)

    assert len(result.text) <= 2000
    assert result.truncated is True
    lines = result.text.splitlines()
    assert lines[:3] == ["Document: big.csv", "Kind: csv", "Table: 500 rows"]
    assert "[row 1] item: value 1" in lines
    assert "[row 500] item: value 500" not in lines
    assert lines[-1].startswith("[truncated: showing ")
    assert lines[-1].endswith(" of 500 units]")


def test_the_shown_rows_are_the_first_ones_in_their_original_order() -> None:
    lines = document_text(csv_document(500), 2000).text.splitlines()

    rows = [line for line in lines if line.startswith("[row ")]
    numbers = [int(line.split("]")[0].removeprefix("[row ")) for line in rows]
    assert numbers == list(range(1, len(numbers) + 1))
    assert f"showing {len(numbers)} of 500 units" in lines[-1]


def test_every_sheet_gets_a_share_and_a_small_sheet_is_shown_whole() -> None:
    units = tuple(cell(f"Small!{n}", f"A{n}: small {n}") for n in range(1, 4)) + tuple(
        cell(f"Large!{n}", f"A{n}: large line {n}") for n in range(1, 301)
    )
    document = Document("two.xlsx", "0" * 64, "xlsx", units)

    result = document_text(document, 1500)

    lines = result.text.splitlines()
    assert len(result.text) <= 1500
    assert [line for line in lines if line.startswith("[Small!")] == [
        "[Small!1] A1: small 1",
        "[Small!2] A2: small 2",
        "[Small!3] A3: small 3",
    ]
    assert "[Large!1] A1: large line 1" in lines
    assert "[Large!300] A300: large line 300" not in lines


def test_two_large_sheets_each_show_their_beginning() -> None:
    units = tuple(cell(f"One!{n}", f"A{n}: first {n}") for n in range(1, 200)) + tuple(
        cell(f"Two!{n}", f"A{n}: second {n}") for n in range(1, 200)
    )
    document = Document("two.xlsx", "0" * 64, "xlsx", units)

    lines = document_text(document, 3000).text.splitlines()

    assert "[One!1] A1: first 1" in lines
    assert "[Two!1] A1: second 1" in lines


def test_the_first_pages_of_a_long_pdf_are_kept() -> None:
    units = tuple(
        Unit(f"page {n}", f"Text of page {n}. " * 20, "text_layer") for n in range(1, 101)
    )
    document = Document("long.pdf", "0" * 64, "pdf", units)

    result = document_text(document, 3000)

    assert len(result.text) <= 3000
    assert result.truncated is True
    assert "[page 1] " in result.text
    assert "[page 100] " not in result.text


def test_one_unit_longer_than_the_whole_budget_is_cut_inside() -> None:
    document = Document("one.pdf", "0" * 64, "pdf", (Unit("page 1", "word " * 5000, "text_layer"),))

    result = document_text(document, 1000)

    assert len(result.text) <= 1000
    assert result.truncated is True
    assert "[page 1] word word" in result.text
    assert "…" in result.text


def test_a_limit_smaller_than_the_header_still_gives_a_text_within_the_limit() -> None:
    result = document_text(csv_document(500), 20)

    assert len(result.text) <= 20
    assert result.truncated is True


def test_a_page_that_was_not_recognised_is_marked_so_in_the_text() -> None:
    document = Document(
        "scan.pdf",
        "0" * 64,
        "pdf",
        (
            Unit("page 1", "Certificate text", "ocr"),
            Unit("page 2", "", "ocr", flags=frozenset({NOT_RECOGNIZED})),
        ),
    )

    lines = document_text(document, BIG).text.splitlines()

    assert "[page 2] (this page could not be read)" in lines
