"""The checks code makes of each fact a model returned."""

from collections.abc import Sequence
from decimal import Decimal

import pytest
from evidence_fakes import answer, fact, pages, rows

from esgcheck.catalogue.card import Card
from esgcheck.documents import Document
from esgcheck.evidence.facts import Checked, check_facts
from esgcheck.settings import Settings

REGISTER = rows("water.csv", "Water reused;310;m3", "Water used;900;m3")
CARD = Card("water.csv", "ok", reliability="primary_record", company="own")


def checked(
    *facts: dict[str, object],
    document: Document = REGISTER,
    cards: Sequence[Card] = (CARD,),
    settings: Settings | None = None,
    contradictions: list[dict[str, object]] | None = None,
) -> Checked:
    value = answer(*facts, contradictions=contradictions)
    return check_facts(value, {"D1": document}, cards, settings or Settings())


def test_a_fact_is_kept_at_its_row_with_what_the_catalogue_says() -> None:
    [kept] = checked(fact()).facts

    assert (kept.condition, kept.year, kept.elements) == ("c1", 2022, ("e1.1",))
    assert (kept.path, kept.address, kept.quote) == ("water.csv", "row 1", "Water reused;310;m3")
    assert (kept.stance, kept.company, kept.producer) == ("supports", "yes", "company")
    assert (kept.reliability, kept.estimate, kept.marks) == ("primary_record", False, frozenset())


def test_an_invented_quote_is_discarded_with_the_reason() -> None:
    result = checked(fact(quote="Water reused;999;m3"))

    assert result.facts == ()
    [gone] = result.discarded
    assert gone.fact.quote == "Water reused;999;m3"
    assert gone.reason == "the quote is not in the document"


@pytest.mark.parametrize("quote", ["", "  ", ";"])
def test_a_quote_that_proves_nothing_is_discarded(quote: str) -> None:
    assert checked(fact(quote=quote)).facts == ()


def test_the_address_is_corrected_to_where_the_quote_is() -> None:
    report = pages("r.pdf", "Contents", "Introduction", "We reused 310 m3 of water.")

    [kept] = checked(
        fact(address="page 1", quote="We reused 310 m3 of water."), document=report
    ).facts

    assert kept.address == "page 3"


def number(value: str, role: str = "reported_value", **changed: object) -> dict[str, object]:
    return {
        "value": value,
        "unit": "m3",
        "role": role,
        "base": None,
        "base_reason": None,
        **changed,
    }


def test_a_number_written_differently_in_the_quote_is_found_by_value() -> None:
    sheet = rows("e.csv", "Electricity;2 468 135;kWh")

    [kept] = checked(
        fact(quote="2 468 135", number=number("2468135")), document=sheet, cards=()
    ).facts

    assert kept.number is not None and kept.number.value == Decimal("2468135")


@pytest.mark.parametrize(
    ("source", "value", "read"),
    [("Share;45 %;", "45", "45"), ("Share;12,5;", "12.5", "12.5"), ("Change;-3;", "-3", "-3")],
)
def test_percent_decimal_comma_and_sign_are_read(source: str, value: str, read: str) -> None:
    sheet = rows("s.csv", source)

    [kept] = checked(fact(quote=source, number=number(value)), document=sheet).facts

    assert kept.number is not None and kept.number.value == Decimal(read)


@pytest.mark.parametrize(
    ("written", "readings"),
    [("4,827", ("4827", "4.827")), ("670.000", ("670000", "670"))],
)
def test_a_number_that_can_be_read_two_ways_is_kept_without_choosing(
    written: str, readings: tuple[str, str]
) -> None:
    sheet = rows("s.csv", f"Total;{written};")

    [kept] = checked(fact(quote=f"Total;{written};", number=number(written)), document=sheet).facts

    assert kept.number is not None
    assert (kept.number.value, kept.number.readings) == (None, tuple(map(Decimal, readings)))


def test_a_plain_number_settles_what_the_quote_leaves_open() -> None:
    sheet = rows("s.csv", "Hours;670.000;")

    [kept] = checked(fact(quote="670.000", number=number("670000")), document=sheet).facts

    assert kept.number is not None and kept.number.value == Decimal("670000")


@pytest.mark.parametrize("value", ["400", "-310", "about three hundred", ""])
def test_a_number_that_is_not_in_the_quote_discards_the_fact(value: str) -> None:
    result = checked(fact(number=number(value)))

    assert result.facts == ()
    assert [gone.reason for gone in result.discarded] == ["the number is not in the quote"]


def test_a_denominator_keeps_its_base_answer_and_reason() -> None:
    sheet = rows("h.csv", "Hours;1000")
    given = number("1000", "denominator", base="no", base_reason="one site only")

    [kept] = checked(fact(quote="Hours;1000", number=given), document=sheet).facts

    assert kept.number is not None
    assert (kept.number.role, kept.number.value) == ("denominator", Decimal(1000))
    assert (kept.number.base, kept.number.base_reason) == ("no", "one site only")


@pytest.mark.parametrize("base", [None, "perhaps"])
def test_a_denominator_without_a_usable_base_answer_has_an_unknown_base(base: object) -> None:
    [kept] = checked(fact(number=number("310", "denominator", base=base))).facts

    assert kept.number is not None and kept.number.base == "unknown"


def test_a_date_written_in_the_source_is_kept() -> None:
    log = rows("log.csv", "Leak repaired;14.05.2022")

    [kept] = checked(fact(quote="Leak repaired", event_date="2022-05-14"), document=log).facts

    assert (kept.event_date, kept.marks) == ("2022-05-14", frozenset())


@pytest.mark.parametrize("event_date", ["2022-05-14", "2022-05", "May 2022"])
def test_a_date_that_the_source_does_not_write_is_removed(event_date: str) -> None:
    [kept] = checked(fact(event_date=event_date)).facts

    assert (kept.event_date, kept.marks) == (None, frozenset({"date_not_in_source"}))


@pytest.mark.parametrize(
    "row", ["Hours worked;670000;schatting", "Kosten;670000;Kostenraming", "Uren;670000;ESTIMÉ"]
)
def test_an_estimate_word_in_the_row_marks_the_fact(row: str) -> None:
    sheet = rows("h.csv", row)

    [kept] = checked(fact(quote=row.rsplit(";", 1)[0]), document=sheet).facts

    assert kept.estimate


def test_what_the_model_calls_an_estimate_is_one() -> None:
    [kept] = checked(fact(estimate=True)).facts

    assert kept.estimate


@pytest.mark.parametrize(("distance", "marked"), [(400, False), (20, True)])
def test_on_a_page_the_word_must_be_near_the_quote(distance: int, marked: bool) -> None:
    quote = "We reused 310 m3."
    report = pages("r.pdf", f"{quote} {'x' * distance} estimate")
    settings = Settings(estimate_window_chars=50)

    [kept] = checked(fact(quote=quote), document=report, settings=settings).facts

    assert kept.estimate is marked


def test_a_word_before_the_quote_on_a_page_counts_too() -> None:
    report = pages("r.pdf", "Estimate for the year:\n\nreused 310 m3.")

    [kept] = checked(fact(quote="reused 310 m3"), document=report).facts

    assert kept.estimate


def test_the_markers_of_the_settings_are_the_ones_used() -> None:
    sheet = rows("h.csv", "Hours;5;ruw geteld", "Hours;6;schatting")
    settings = Settings(estimate_markers=("ruw",))

    result = checked(
        fact(quote="Hours;5"), fact(id="f2", quote="Hours;6"), document=sheet, settings=settings
    )

    assert [kept.estimate for kept in result.facts] == [True, False]


def test_reliability_comes_from_the_catalogue_not_from_the_answer() -> None:
    card = Card("water.csv", "ok", reliability="self_declared")

    [kept] = checked(fact(reliability="third_party"), cards=(card,)).facts

    assert kept.reliability == "self_declared"


@pytest.mark.parametrize(
    ("card_company", "fact_company", "conflict"),
    [("other", "yes", True), ("other", "unclear", False), ("own", "yes", False)],
)
def test_a_card_of_another_company_and_a_fact_about_ours_conflict(
    card_company: str, fact_company: str, conflict: bool
) -> None:
    card = Card("water.csv", "ok", company=card_company)  # type: ignore[arg-type]

    [kept] = checked(fact(company=fact_company), cards=(card,)).facts

    assert ("company_conflict" in kept.marks) is conflict


def test_a_contradiction_joins_the_facts_that_were_kept() -> None:
    result = checked(
        fact(),
        fact(id="f2", address="row 2", quote="Water used;900;m3", stance="contradicts"),
        contradictions=[{"facts": ["f1", "f2"], "description": "two totals"}],
    )

    [contradiction] = result.contradictions
    assert contradiction.facts == result.facts
    assert contradiction.description == "two totals"


def test_a_contradiction_that_lost_a_side_is_left_out() -> None:
    result = checked(
        fact(),
        fact(id="f2", quote="invented"),
        contradictions=[{"facts": ["f1", "f2"], "description": "two totals"}],
    )

    assert result.contradictions == ()


TABLE = pages(
    "t.pdf",
    "Indicator                                  2022                2023\n"
    "Water reused (m3)                          310                 450\n"
    "Cubic metres per site: 12\n"
    "250 employees",
)
ROW = "Water reused (m3)                          310                 450"


@pytest.mark.parametrize(
    ("quote", "value"),
    [
        (ROW, "310"),
        (ROW, "450"),
        ("Water reused (m3) 310 450", "450"),  # copied with the gaps closed up
        ("Water reused (m3) 310", "310"),
        ("450", "450"),
        ("per site: 12 250 employees", "12"),
    ],
)
def test_figures_in_neighbouring_columns_stay_separate_numbers(quote: str, value: str) -> None:
    [kept] = checked(fact(quote=quote, number=number(value)), document=TABLE).facts

    assert kept.number is not None and kept.number.value == Decimal(value)


@pytest.mark.parametrize(
    ("quote", "value"), [(ROW, "310450"), ("Water reused (m3) 310 450", "310450")]
)
def test_neighbouring_columns_do_not_make_a_number_of_their_own(quote: str, value: str) -> None:
    result = checked(fact(quote=quote, number=number(value)), document=TABLE)

    assert [gone.reason for gone in result.discarded] == ["the number is not in the quote"]


@pytest.mark.parametrize("quote", ["Water reused (m3) 31", "Water reused (m3) 310 45", "10 450"])
def test_a_quote_that_cuts_a_figure_in_two_is_not_found(quote: str) -> None:
    assert checked(fact(quote=quote), document=TABLE).facts == ()


@pytest.mark.parametrize("quote", ["Total 2", "Total 2 468", "468 135", "Rule 3.4"])
def test_a_part_of_a_grouped_number_or_of_a_code_is_not_a_quote(quote: str) -> None:
    report = pages("g.pdf", "Total 2 468 135 kWh. Rule 3.4.1 applies.")

    assert checked(fact(quote=quote), document=report).facts == ()


@pytest.mark.parametrize(
    ("source", "quote"),
    [
        ("Signed on 14\nMay 2024.", "Signed on 14.05.2024"),
        ("Signed on 14  May  2024.", "Signed on 14.05.2024"),
        ("Share of reuse: 45\n% in total", "reuse: 45%"),
    ],
)
def test_a_date_or_percentage_broken_over_a_line_is_still_found(source: str, quote: str) -> None:
    assert checked(fact(quote=quote), document=pages("d.pdf", source)).facts
