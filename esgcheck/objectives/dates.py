"""The dates of a parsed objective for one data year, and its questions for that year."""

import calendar
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date

from esgcheck.objectives.model import Parse, Question


@dataclass(frozen=True)
class YearDates:
    reading_date: date  # the day on which the objective is read
    period_start: date  # the data year, whatever the reading rule
    period_end: date
    deadlines: Mapping[str, date]  # by condition id, for the conditions that have one


def _day(year: int, month: int, day: int) -> date:
    """The given day, with 29 February read as 28 February in a year that has none."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def dates_for(parse: Parse, year: int) -> YearDates:
    rule, end = parse.reading, date(year, 12, 31)
    reading_date = end
    if rule.month is not None and rule.day is not None and rule.year_offset is not None:
        reading_date = _day(year + rule.year_offset, rule.month, rule.day)
    deadlines = {
        condition.id: _day(
            year + condition.deadline.year_offset,
            condition.deadline.month,
            condition.deadline.day,
        )
        for condition in parse.conditions
        if condition.deadline is not None
    }
    return YearDates(reading_date, date(year, 1, 1), end, deadlines)


def questions_for(parse: Parse, year: int) -> tuple[Question, ...]:
    """The Jev questions with `{year}` and `{reading_date}` filled in."""
    reading_date = dates_for(parse, year).reading_date.isoformat()
    return tuple(
        replace(question, text=question.text.format(year=year, reading_date=reading_date))
        for question in parse.questions
    )
