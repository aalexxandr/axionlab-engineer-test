import time

import pytest

from esgcheck.values import find_values, same_value


def numbers(text: str) -> list[tuple[str, ...]]:
    return [value.readings for value in find_values(text) if value.kind == "number"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("total 8 359 426 kWh", "8359426"),
        ("total 8\u00a0359\u00a0426 kWh", "8359426"),
        ("total 8\u202f359\u202f426 kWh", "8359426"),
        ("total 8\u2009359\u2009426 kWh", "8359426"),
        ("1.234,50", "1234.5"),
        ("1,234.5", "1234.5"),
        ("12,5", "12.5"),
        ("12.5", "12.5"),
        ("-3,20", "-3.2"),
        ("1.234.567", "1234567"),
        ("8 359,5", "8359.5"),
        ("8 359,500", "8359.5"),
        ("0,50", "0.5"),
        ("0.123", "0.123"),
        ("1234,567", "1234.567"),
        ("007", "7"),
        ("12,0", "12"),
    ],
)
def test_one_unambiguous_number(text: str, expected: str) -> None:
    assert numbers(text) == [(expected,)]


def test_value_carries_its_position() -> None:
    [value] = find_values("total 8 359 426 kWh")

    assert (value.start, value.end) == (6, 15)


def test_numbers_in_running_text_are_separate() -> None:
    assert numbers("61 employees and 5 sites in 2024") == [("61",), ("5",), ("2024",)]


def test_numbers_separated_by_a_space_are_not_merged_without_three_digit_groups() -> None:
    assert numbers("2024 2025") == [("2024",), ("2025",)]
    assert numbers("1 2345") == [("1",), ("2345",)]


def test_a_range_is_two_positive_numbers() -> None:
    assert numbers("2024-2025") == [("2024",), ("2025",)]


def test_digits_inside_a_word_are_not_numbers() -> None:
    assert numbers("H2O and Q3") == []


def test_trailing_punctuation_is_not_part_of_the_number() -> None:
    assert numbers("Total 5.") == [("5",)]
    assert numbers("5, 6") == [("5",), ("6",)]


@pytest.mark.parametrize("text", ["1.234", "1,234"])
def test_single_separator_with_three_digits_is_ambiguous(text: str) -> None:
    [readings] = numbers(text)

    assert set(readings) == {"1234", "1.234"}
    assert len(readings) == 2


@pytest.mark.parametrize("text", ["see 4.1.2", "row 0.2.1.11", "item 1.2.3,"])
def test_dotted_identifiers_are_not_numbers(text: str) -> None:
    assert numbers(text) == []


def kinds(text: str) -> list[tuple[str, tuple[str, ...]]]:
    return [(value.kind, value.readings) for value in find_values(text)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("61,5 %", "61.5%"),
        ("61,5%", "61.5%"),
        ("61.5\u00a0%", "61.5%"),
        ("30 %", "30%"),
        ("-2,0%", "-2%"),
    ],
)
def test_percentage_has_the_number_normal_form_and_a_sign(text: str, expected: str) -> None:
    assert kinds(text) == [("percent", (expected,))]


def test_percentage_span_includes_the_percent_sign() -> None:
    [value] = find_values("share 61,5 % of staff")

    assert (value.start, value.end) == (6, 12)


def test_plain_number_is_not_a_percentage() -> None:
    assert kinds("61 employees") == [("number", ("61",))]


def test_ambiguous_percentage_keeps_both_readings() -> None:
    [(kind, readings)] = kinds("1,234%")

    assert kind == "percent"
    assert set(readings) == {"1234%", "1.234%"}


def test_percentage_next_to_a_number() -> None:
    assert kinds("5 of 20 (25%)") == [
        ("number", ("5",)),
        ("number", ("20",)),
        ("percent", ("25%",)),
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("signed 30.01.2026", "2026-01-30"),
        ("signed 30/01/2026", "2026-01-30"),
        ("signed 30-01-2026", "2026-01-30"),
        ("signed 5.3.2026", "2026-03-05"),
        ("2026-01-30", "2026-01-30"),
        ("15 maart 2025", "2025-03-15"),
        ("15 mrt 2025", "2025-03-15"),
        ("15 mrt. 2025", "2025-03-15"),
        ("3 mei 2024", "2024-05-03"),
        ("1er mars 2025", "2025-03-01"),
        ("12 février 2025", "2025-02-12"),
        ("12 fevrier 2025", "2025-02-12"),
        ("7 août 2025", "2025-08-07"),
        ("2 janv. 2025", "2025-01-02"),
        ("31 décembre 2024", "2024-12-31"),
        ("30 January 2026", "2026-01-30"),
        ("January 30, 2026", "2026-01-30"),
        ("January 30th, 2026", "2026-01-30"),
        ("21 Sept 2025", "2025-09-21"),
        ("4 Sep 2025", "2025-09-04"),
        ("Dec 9 2025", "2025-12-09"),
        ("DECEMBER 9 2025", "2025-12-09"),
    ],
)
def test_one_date_in_normal_form(text: str, expected: str) -> None:
    dates = [value for value in find_values(text) if value.kind == "date"]

    assert [value.readings for value in dates] == [(expected,)]


def test_a_date_is_not_also_read_as_numbers() -> None:
    assert kinds("2026-01-30") == [("date", ("2026-01-30",))]
    assert kinds("on 30.01.2026 we sold 5") == [
        ("date", ("2026-01-30",)),
        ("number", ("5",)),
    ]


def test_date_span_covers_the_whole_writing() -> None:
    [value] = find_values("on 15 maart 2025.")

    assert (value.start, value.end) == (3, 16)


@pytest.mark.parametrize(
    "text", ["31.13.2025", "32.01.2025", "30.02.2025", "0.5.2025", "13 foo 2025", "2026-13-01"]
)
def test_invalid_date_gives_no_date(text: str) -> None:
    assert [value for value in find_values(text) if value.kind == "date"] == []


def test_leap_day_is_valid() -> None:
    assert kinds("29/02/2024") == [("date", ("2024-02-29",))]


def test_values_come_in_order_of_position() -> None:
    values = find_values("5 sites, 12 mrt 2025, 30%")

    assert [value.kind for value in values] == ["number", "date", "percent"]
    assert [value.start for value in values] == sorted(value.start for value in values)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("8 359 426", "8359426"),
        ("30/01/2026", "30 januari 2026"),
        ("12,5", "12.5"),
        ("61,5 %", "61.5%"),
        ("1.234", "1234"),
        ("1.234", "1,234"),
        ("-3,20", "-3.2"),
    ],
)
def test_same_value_written_in_different_ways(a: str, b: str) -> None:
    assert same_value(a, b)
    assert same_value(b, a)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("12,5", "125"),
        ("12,5", "-12,5"),
        ("30%", "30"),
        ("2026-01-30", "2026-01-31"),
        ("2026", "2026-01-30"),
        ("no digits", "no digits"),
        ("5 and 6", "5"),
        ("", ""),
    ],
)
def test_different_values_are_not_the_same(a: str, b: str) -> None:
    assert not same_value(a, b)


def test_day_range_before_a_month_name_keeps_the_last_day() -> None:
    dates = [value.readings for value in find_values("1-15 maart 2025") if value.kind == "date"]

    assert dates == [("2025-03-15",)]


def test_many_dates_in_a_large_text_are_found_in_linear_time() -> None:
    text = "signed 30.01.2026 and 5 sites; " * 6000
    started = time.monotonic()

    values = find_values(text)

    assert time.monotonic() - started < 3.0
    assert sum(value.kind == "date" for value in values) == 6000
    assert sum(value.kind == "number" for value in values) == 6000
