"""The strict quote check: a quote is found in a unit of its document, by text and by value."""

import pytest

from esgcheck.documents import Document, Unit
from esgcheck.quotes import date_in_text, find_quote_unit, locate_quote, quote_in_markdown


def doc(*texts: str) -> Document:
    units = tuple(Unit(f"page {n}", text, "text_layer") for n, text in enumerate(texts, start=1))
    return Document("sale.pdf", "0" * 64, "pdf", units)


def test_a_quote_with_different_spacing_and_case_is_found() -> None:
    assert (
        locate_quote(doc("Sale  closed on\n14 May 2024"), "page 1", "sale closed on 14 May 2024")
        == "page 1"
    )


def test_a_date_written_differently_is_found() -> None:
    document = doc("The transfer closed on 14.05.2024 at noon.")

    assert (
        locate_quote(document, "page 1", "The transfer closed on 14 May 2024 at noon.") == "page 1"
    )


def test_a_number_written_differently_is_found() -> None:
    document = doc("The plant emitted 1 234,5 tonnes of CO2 in 2024.")

    assert locate_quote(document, "page 1", "emitted 1,234.5 tonnes of co2 in 2024") == "page 1"


def test_a_quote_inside_a_longer_unit_is_found() -> None:
    document = doc("Intro. The Kessel site was sold on 14 May 2024 to Varno BV. More text.")

    assert (
        locate_quote(document, "page 1", "Kessel site was sold on 14 May 2024 to Varno BV.")
        == "page 1"
    )


def test_an_invented_quote_is_not_found() -> None:
    document = doc("The transfer of the Kessel site closed on 14 May 2024.")

    assert locate_quote(document, "page 1", "The site was sold in March 2024.") is None


def test_a_quote_with_another_date_is_not_found() -> None:
    document = doc("The transfer closed on 14 May 2024.")

    assert locate_quote(document, "page 1", "The transfer closed on 15 May 2024.") is None


def test_a_quote_that_cuts_a_number_is_not_found() -> None:
    document = doc("Closed on 14 May 2024.")

    assert locate_quote(document, "page 1", "4 May 2024") is None


def test_a_quote_whose_words_around_a_date_differ_is_not_found() -> None:
    document = doc("Signed on 14 May 2024 in Ghent.")

    assert locate_quote(document, "page 1", "Closed on 14 May 2024 in Ghent.") is None
    assert locate_quote(document, "page 1", "Signed on 14 May 2024 in Paris.") is None


def test_a_quote_at_the_wrong_address_is_found_at_the_right_one() -> None:
    document = doc("The transfer closed on 14 May 2024.", "Unrelated page.")

    assert locate_quote(document, "page 2", "The transfer closed on 14 May 2024.") == "page 1"


def test_a_quote_at_an_address_that_does_not_exist_is_searched_in_the_document() -> None:
    document = doc("The transfer closed on 14 May 2024.")

    assert locate_quote(document, "page 9", "transfer closed") == "page 1"


def test_the_cited_unit_wins_when_the_quote_is_in_several() -> None:
    document = doc("Closed.", "Closed.")

    assert locate_quote(document, "page 2", "closed.") == "page 2"


def test_an_empty_quote_is_never_found() -> None:
    assert locate_quote(doc("Anything"), "page 1", "   ") is None


def test_a_quote_split_across_two_units_is_not_found() -> None:
    document = doc("The transfer closed", "on 14 May 2024.")

    assert locate_quote(document, "page 1", "The transfer closed on 14 May 2024.") is None


def test_a_date_is_found_in_a_text_written_any_way() -> None:
    assert date_in_text("2024-05-14", "Closing date: 14.05.2024.")
    assert date_in_text("2024-05-14", "deed of 14 May 2024")
    assert date_in_text("2024-05-14", "on 2024-05-14")


def test_a_date_not_in_the_text_is_not_found() -> None:
    assert not date_in_text("2024-05-14", "The site was transferred to Varno BV.")
    assert not date_in_text("2024-05-14", "on 15 May 2024")
    assert not date_in_text("2024-05-14", "May 2024")


def test_the_unit_that_holds_the_quote_is_given_even_when_an_address_repeats() -> None:
    units = (
        Unit("page 1", "Cover.", "text_layer"),
        Unit("page 1", "Closed on 14 May 2024.", "text_layer"),
    )
    document = Document("sale.pdf", "0" * 64, "pdf", units)

    unit = find_quote_unit(document, "page 1", "closed on 14 may 2024.")

    assert unit is units[1]


@pytest.mark.parametrize(
    ("quoted", "expected"),
    [
        ("PROOF: the water meter report", True),
        ("The `water` meter_report", False),  # `_` is removed, so two words become one
        ("proof:  The water\nmeter report", True),
        ("the water meter report of 14.05.2024", True),
        ("the water meter bill", False),
        ("", False),
        ("**", False),
    ],
)
def test_a_quote_is_found_in_markdown_text(quoted: str, expected: bool) -> None:
    text = "- **Proof:** The water meter report of 14 May 2024, with mains"

    assert quote_in_markdown(quoted, text) is expected
