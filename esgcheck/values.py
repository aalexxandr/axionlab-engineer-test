"""Normal form of numbers, percentages and dates found in text.

A value written in different ways (grouping, decimal comma, month name) gets the same normal
form, so a quote and a document can be compared by value. Ambiguous writings keep every reading.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

Kind = Literal["number", "percent", "date"]

_SPACES = " \u00a0\u2009\u202f"
_MINUS = "-−"
_NUMBER = re.compile(
    rf"(?<![\w.,])(?P<neg>[{_MINUS}])?"
    rf"(?P<token>\d{{1,3}}(?:[{_SPACES}]\d{{3}})+(?![\d])(?:[.,]\d+)?|\d+(?:[.,]\d+)*)"
)


_MONTHS = {
    1: "januari janvier janv jan january",
    2: "februari février fevrier févr fevr fév fev februar feb february",
    3: "maart mrt mars march mar",
    4: "april avril avr apr",
    5: "mei mai may",
    6: "juni juin jun june",
    7: "juli juillet juil jul july",
    8: "augustus août aout aug august",
    9: "september septembre sept sep",
    10: "oktober octobre oct okt october",
    11: "november novembre nov",
    12: "december décembre decembre déc dec",
}
_MONTH_NUMBER = {name: number for number, names in _MONTHS.items() for name in names.split()}
_MONTH = "(?P<month>" + "|".join(sorted(map(re.escape, _MONTH_NUMBER), key=len, reverse=True)) + ")"
_DATE_PATTERNS = (
    re.compile(r"(?<![\w.-])(?P<year>\d{4})-(?P<m>\d{2})-(?P<day>\d{2})(?![\w-])"),
    re.compile(r"(?<![\w.-])(?P<day>\d{1,2})[./-](?P<m>\d{1,2})[./-](?P<year>\d{4})(?![\w-])"),
    re.compile(
        rf"(?<![\w.])(?P<day>\d{{1,2}})(?:er|st|nd|rd|th|e)?\.?[{_SPACES}]+{_MONTH}\.?,?"
        rf"[{_SPACES}]+(?P<year>\d{{4}})(?!\w)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?<!\w){_MONTH}\.?[{_SPACES}]+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?,?"
        rf"[{_SPACES}]+(?P<year>\d{{4}})(?!\w)",
        re.IGNORECASE,
    ),
)
_PERCENT_SIGN = re.compile(rf"[{_SPACES}]?%")


@dataclass(frozen=True)
class Value:
    kind: Kind
    start: int
    end: int
    readings: tuple[str, ...]


def _plain(integer: str, fraction: str, negative: bool) -> str:
    """Digits without grouping: no leading zeros, no trailing zeros in the fraction."""
    integer = integer.lstrip("0") or "0"
    fraction = fraction.rstrip("0")
    text = integer + ("." + fraction if fraction else "")
    return "-" + text if negative and text != "0" else text


def _readings(token: str, negative: bool) -> tuple[str, ...] | None:
    """The readings of a digit token, or None when it is not a number (e.g. `4.1.2`)."""
    spaced = any(char in _SPACES for char in token)
    text = "".join(char for char in token if char not in _SPACES)
    dots, commas = text.count("."), text.count(",")
    if dots == 0 and commas == 0:
        return (_plain(text, "", negative),)
    if dots and commas:
        decimal = "." if text.rfind(".") > text.rfind(",") else ","
        group = "," if decimal == "." else "."
        head, _, fraction = text.rpartition(decimal)
        parts = head.split(group)
        if decimal in head or not _valid_groups(parts):
            return None
        return (_plain("".join(parts), fraction, negative),)
    separator = "." if dots else ","
    parts = text.split(separator)
    if len(parts) > 2:
        return (_plain("".join(parts), "", negative),) if _valid_groups(parts) else None
    integer, fraction = parts
    ambiguous = (
        not spaced and len(fraction) == 3 and 1 <= len(integer) <= 3 and integer.lstrip("0") != ""
    )
    if ambiguous:
        return (_plain(integer + fraction, "", negative), _plain(integer, fraction, negative))
    return (_plain(integer, fraction, negative),)


def _valid_groups(parts: list[str]) -> bool:
    return 1 <= len(parts[0]) <= 3 and all(len(part) == 3 for part in parts[1:])


def _dates(text: str) -> list[Value]:
    """Dates in `text`; where two writings overlap, the one from the earlier pattern wins."""
    covered = bytearray(len(text))
    found: list[Value] = []
    for pattern in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            groups = match.groupdict()
            month = groups["m"] if "m" in groups else _MONTH_NUMBER[groups["month"].casefold()]
            try:
                day = date(int(groups["year"]), int(month), int(groups["day"]))
            except ValueError:
                continue
            if any(covered[match.start() : match.end()]):
                continue
            covered[match.start() : match.end()] = b"\x01" * (match.end() - match.start())
            found.append(Value("date", match.start(), match.end(), (day.isoformat(),)))
    return found


def find_values(text: str) -> list[Value]:
    """Numbers, percentages and dates in `text`, in order of position."""
    dates = _dates(text)
    values: list[Value] = list(dates)
    covered = bytearray(len(text))
    for found in dates:
        covered[found.start : found.end] = b"\x01" * (found.end - found.start)
    for match in _NUMBER.finditer(text):
        if any(covered[match.start() : match.end()]):
            continue
        readings = _readings(match.group("token"), match.group("neg") is not None)
        if readings is None:
            continue
        sign = _PERCENT_SIGN.match(text, match.end())
        if sign:
            percent = tuple(reading + "%" for reading in readings)
            values.append(Value("percent", match.start(), sign.end(), percent))
        else:
            values.append(Value("number", match.start(), match.end(), readings))
    return sorted(values, key=lambda value: value.start)


def same_value(a: str, b: str) -> bool:
    """True when each text holds exactly one value, of the same kind, with a common reading."""
    first, second = find_values(a), find_values(b)
    if len(first) != 1 or len(second) != 1 or first[0].kind != second[0].kind:
        return False
    return bool(set(first[0].readings) & set(second[0].readings))
