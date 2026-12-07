"""The dates of an objective for a data year, with expected dates written by hand."""

from datetime import date

from objectives_fakes import LANGUAGES, water_answer

from esgcheck.objectives.answer import build_parse
from esgcheck.objectives.dates import dates_for, questions_for
from esgcheck.objectives.model import Parse


def parsed(**reading: object) -> Parse:
    answer = water_answer()
    answer["reading"].update(reading)
    return build_parse(answer, LANGUAGES)


def point(month: int, day: int, year_offset: int) -> Parse:
    return parsed(kind="point", month=month, day=day, year_offset=year_offset)


def test_a_point_rule_in_the_data_year() -> None:
    rule = point(12, 31, 0)

    assert dates_for(rule, 2022).reading_date == date(2022, 12, 31)
    assert dates_for(rule, 2023).reading_date == date(2023, 12, 31)


def test_a_point_rule_in_the_following_year() -> None:
    found = dates_for(point(6, 30, 1), 2022)

    assert found.reading_date == date(2023, 6, 30)
    assert (found.period_start, found.period_end) == (date(2022, 1, 1), date(2022, 12, 31))


def test_a_period_rule_counts_the_data_year_and_dates_the_deadline() -> None:
    found = dates_for(parsed(), 2022)

    assert (found.period_start, found.period_end) == (date(2022, 1, 1), date(2022, 12, 31))
    assert found.reading_date == date(2022, 12, 31)
    assert found.deadlines == {"c2": date(2023, 3, 31)}


def test_the_twenty_ninth_of_february_falls_back_to_the_twenty_eighth() -> None:
    rule = point(2, 29, 0)

    assert dates_for(rule, 2023).reading_date == date(2023, 2, 28)
    assert dates_for(rule, 2024).reading_date == date(2024, 2, 29)


def test_the_placeholders_of_the_questions_are_filled_for_a_year() -> None:
    answer = water_answer()
    answer["questions"][-1]["text"] = "Is the meter report for {year} signed by {reading_date}?"

    filled = questions_for(build_parse(answer, LANGUAGES), 2022)

    assert filled[-1].text == "Is the meter report for 2022 signed by 2022-12-31?"
    assert (filled[-1].kind, filled[-1].target) == ("verification", "c2")
    assert filled[0].text == "Does this document report reused water?"
