"""The strict quote check: a quote counts only when it is really in a unit of its document.

Both texts are normalised (runs of white space become one space, letters are casefolded), and
numbers and dates inside the quote are compared by value, so `14 May 2024` matches `14.05.2024`.
Everything else must match exactly. Stage 5 brings a fuzzy matcher for OCR noise.
"""

import re

from esgcheck.documents import Document, Unit
from esgcheck.values import Value, find_values

_WHITE_SPACE = re.compile(r"\s+")
_LINE_OR_TAB = "\n\r\t\f\v\u0085\u2028\u2029"


def normalise(text: str) -> str:
    return " ".join(text.split()).casefold()


def _gapped(text: str) -> str:
    """`normalise`, except that a gap between two digits that cannot group the digits of one
    number (a line break, a tab, several spaces) stays a line break, so that two columns of
    figures are not read as one. Positions are those of `normalise`.
    """
    text = text.strip()

    def gap(found: re.Match[str]) -> str:
        one_space = len(found[0]) == 1 and found[0] not in _LINE_OR_TAB
        between_digits = text[found.start() - 1].isdigit() and text[found.end()].isdigit()
        return " " if one_space or not between_digits else "\n"

    return _WHITE_SPACE.sub(gap, text).casefold()


def _same(a: Value, b: Value) -> bool:
    return a.kind == b.kind and bool(set(a.readings) & set(b.readings))


def _copied(quote: str, text: str, found: list[Value]) -> tuple[int, int] | None:
    """Where the words of `quote` are in `text`, whatever the white space, and read the same
    numbers there: a part of a number is not a copy of it.
    """
    plain, wanted = text.replace("\n", " "), quote.replace("\n", " ")
    start = plain.find(wanted)
    while start >= 0:
        end = start + len(wanted)
        there = [(v.start, v.end) for v in found if v.start < end and v.end > start]
        alone = [(start + v.start, start + v.end) for v in find_values(text[start:end])]
        if there == alone:
            return start, end
        start = plain.find(wanted, start + 1)
    return None


def _span(quote: str, text: str) -> tuple[int, int] | None:
    """Where the normalised `quote` is in the normalised `text`, values compared by value."""
    found = find_values(text)
    copied = _copied(quote, text, found)
    if copied is not None:
        return copied
    wanted = find_values(quote)
    if not wanted:
        return None
    plain, words = text.replace("\n", " "), quote.replace("\n", " ")
    literals = [words[: wanted[0].start]]
    literals += [words[a.end : b.start] for a, b in zip(wanted, wanted[1:], strict=False)]
    literals.append(words[wanted[-1].end :])
    count = len(wanted)
    for first in range(len(found) - count + 1):
        run = found[first : first + count]
        if not all(_same(a, b) for a, b in zip(run, wanted, strict=True)):
            continue
        inner = [plain[a.end : b.start] for a, b in zip(run, run[1:], strict=False)]
        if (
            inner == literals[1:-1]
            and plain[: run[0].start].endswith(literals[0])
            and plain[run[-1].end :].startswith(literals[-1])
        ):
            return run[0].start - len(literals[0]), run[-1].end + len(literals[-1])
    return None


def _in_text(quote: str, text: str) -> bool:
    return _span(quote, text) is not None


def quote_span(quote: str, text: str) -> tuple[int, int] | None:
    """Where `quote` is in `normalise(text)`, or None."""
    return _span(_gapped(quote), _gapped(text))


def quoted_values(quote: str, text: str) -> list[Value]:
    """The numbers and dates of the part of `text` that `quote` copies, as `text` writes them."""
    span = quote_span(quote, text)
    return [] if span is None else find_values(_gapped(text)[span[0] : span[1]])


_EMPHASIS = re.compile(r"[*_`]")


def without_emphasis(text: str) -> str:
    """The text without the Markdown emphasis markers `*`, `_` and backtick."""
    return _EMPHASIS.sub("", text)


def quote_in_markdown(quote: str, text: str) -> bool:
    """True when `quote` is in a Markdown text, whatever the emphasis markers of either."""
    wanted = normalise(without_emphasis(quote))
    if not any(character.isalnum() for character in wanted):  # `.` proves nothing
        return False
    return _in_text(wanted, normalise(without_emphasis(text)))


def find_quote_unit(document: Document, address: str, quote: str) -> Unit | None:
    """The unit that holds `quote`: one at the cited address first, then any other unit."""
    wanted = _gapped(quote)
    if not wanted:
        return None
    cited = [unit for unit in document.units if unit.address == address]
    others = [unit for unit in document.units if unit.address != address]
    for unit in (*cited, *others):
        if _in_text(wanted, _gapped(unit.text)):
            return unit
    return None


def locate_quote(document: Document, address: str, quote: str) -> str | None:
    """The address of the unit that holds `quote`, or None."""
    unit = find_quote_unit(document, address, quote)
    return unit.address if unit is not None else None


def date_in_text(iso_date: str, text: str) -> bool:
    """True when `text` writes the full day `iso_date` (YYYY-MM-DD) in any form."""
    return any(
        value.kind == "date" and iso_date in value.readings
        for value in find_values(normalise(text))
    )
