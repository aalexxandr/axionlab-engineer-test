"""Candidates found by code: the rows named by metric codes and the keyword matches."""

import math
import re
import unicodedata
from collections.abc import Sequence

from esgcheck.documents import BUSINESS_ID, Document
from esgcheck.evidence.model import Candidate
from esgcheck.objectives.model import Condition, Objective, ReferenceCode
from esgcheck.quotes import without_emphasis

# From this length a keyword matches anywhere in a word, so that the parts of a compound word are
# found; a shorter one only at the start of a word, so that it does not hit every name.
_INSIDE_WORDS = 5

_ONE_CODE = rf"(?<![\w.]){BUSINESS_ID}(?!\w|\.\w)"
_CODE = re.compile(_ONE_CODE, re.ASCII)
# A line break inside a Markdown paragraph reads as a space; one before a blank line, a list
# entry, a heading or a table row does not.
_WRAP = re.compile(r"(?<!\n)\n(?![ \t]*(?:\n|#|\||(?:[-*+]|\d+[.)])[ \t]))[ \t]*")
# `A to B`, `A-B` and `A–B` on one line, so that the entries of a list are not joined.
_GAP = r"[ \t\u00a0\u202f]*"
# The second code is only looked at, so that it can start the next range.
_RANGE = re.compile(rf"({_ONE_CODE})(?={_GAP}(?:\bto\b|[-\u2013]){_GAP}({_ONE_CODE}))", re.ASCII)


def _normalise(text: str) -> str:
    """Casefolded, without accents, with runs of white space as one space."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.split()).casefold()


def _pattern(keyword: str) -> re.Pattern[str]:
    start = r"(?<!\w)" if len(keyword) < _INSIDE_WORDS else ""
    return re.compile(start + re.escape(keyword))


def _patterns(condition: Condition) -> list[re.Pattern[str]]:
    """One pattern per distinct keyword, whatever its language."""
    words = (_normalise(word) for language in condition.keywords.values() for word in language)
    return [_pattern(word) for word in dict.fromkeys(words) if word]


def _ranked(
    patterns: Sequence[re.Pattern[str]], units: Sequence[tuple[Candidate, str]]
) -> list[Candidate]:
    """The units that match, the best first; equal scores keep the order of the data room.

    A unit's score is the sum over its distinct keywords of how rare each one is. How often a
    unit repeats a word does not count, so a long page does not win by its length.
    """
    scores = [0.0] * len(units)
    matched: set[int] = set()
    for pattern in patterns:
        hits = [position for position, (_, text) in enumerate(units) if pattern.search(text)]
        rarity = math.log((len(units) + 1) / (len(hits) + 1))
        for position in hits:
            scores[position] += rarity
        matched.update(hits)
    best = sorted(matched, key=lambda position: (-scores[position], position))
    return [units[position][0] for position in best]


def _keyword_matches(
    condition: Condition, units: Sequence[tuple[Candidate, str]], taken: set[Candidate]
) -> list[Candidate]:
    """The ranked matches of a condition's keywords that are not candidates already."""
    return [match for match in _ranked(_patterns(condition), units) if match not in taken]


def _is_code(written: str) -> bool:
    """Whether a number in running text can only be a code: `5.0` may well be a threshold."""
    return written.count(".") >= 2 or written[0].isalpha()


def _range(first: str, last: str) -> list[str]:
    """The codes from `first` to `last` when they differ only in their last number."""
    head, _, low = first.rpartition(".")
    other, _, high = last.rpartition(".")
    if head != other:
        return []
    width = len(low) if len(low) == len(high) else 0  # `01` to `03` keeps its zeros
    return [f"{head}.{number:0{width}}" for number in range(int(low), int(high) + 1)]


def _codes(text: str, reference_codes: Sequence[ReferenceCode]) -> set[str]:
    """The metric codes of an objective, casefolded: those of its parse and those of its text."""
    text = without_emphasis(_WRAP.sub(" ", text)).casefold()
    parsed = {reference.code.casefold() for reference in reference_codes}
    codes = parsed | {written for written in _CODE.findall(text) if _is_code(written)}
    for first, last in _RANGE.findall(text):
        if all(_is_code(end) or end in parsed for end in (first, last)):
            codes.update(_range(first, last))
    return codes


def find_fragments(
    objective: Objective, documents: Sequence[Document], cap: int
) -> dict[str, tuple[Candidate, ...]]:
    """The candidate pages and rows of each condition; none for an objective without a parse.

    The rows named by a metric code come first, for every condition, and do not count towards
    the cap of keyword matches.
    """
    if objective.parse is None:
        return {}
    codes = _codes(objective.text, objective.parse.reference_codes)
    named: list[Candidate] = []
    units: list[tuple[Candidate, str]] = []
    for document in documents:
        for unit in document.units:
            candidate = Candidate(document.path, unit.address)
            if unit.business_id is not None and unit.business_id.casefold() in codes:
                named.append(candidate)
            units.append((candidate, _normalise(unit.text)))
    taken = set(named)
    return {
        condition.id: (*named, *_keyword_matches(condition, units, taken)[:cap])
        for condition in objective.parse.conditions
    }
