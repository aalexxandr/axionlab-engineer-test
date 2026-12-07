"""The strict quote check: a quote counts only when it is really in a unit of its document.

Both texts are normalised (runs of white space become one space, letters are casefolded), and
numbers and dates inside the quote are compared by value, so `14 May 2024` matches `14.05.2024`.
Everything else must match exactly. Stage 5 brings a fuzzy matcher for OCR noise.
"""

import re

from esgcheck.documents import Document, Unit
from esgcheck.values import Value, find_values


def normalise(text: str) -> str:
    return " ".join(text.split()).casefold()


def _same(a: Value, b: Value) -> bool:
    return a.kind == b.kind and bool(set(a.readings) & set(b.readings))


def _in_text(quote: str, text: str) -> bool:
    """True when the normalised `quote` is in the normalised `text`, values compared by value."""
    wanted = find_values(quote)
    if not wanted:
        return quote in text
    literals = [quote[: wanted[0].start]]
    literals += [quote[a.end : b.start] for a, b in zip(wanted, wanted[1:], strict=False)]
    literals.append(quote[wanted[-1].end :])
    found = find_values(text)
    count = len(wanted)
    for first in range(len(found) - count + 1):
        run = found[first : first + count]
        if not all(_same(a, b) for a, b in zip(run, wanted, strict=True)):
            continue
        inner = [text[a.end : b.start] for a, b in zip(run, run[1:], strict=False)]
        if (
            inner == literals[1:-1]
            and text[: run[0].start].endswith(literals[0])
            and text[run[-1].end :].startswith(literals[-1])
        ):
            return True
    return False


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
    wanted = normalise(quote)
    if not wanted:
        return None
    cited = [unit for unit in document.units if unit.address == address]
    others = [unit for unit in document.units if unit.address != address]
    for unit in (*cited, *others):
        if _in_text(wanted, normalise(unit.text)):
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
