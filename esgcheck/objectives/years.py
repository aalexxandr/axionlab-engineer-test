"""The data years to assess, read from the counting rules.

Only a year written with `data` or `FY` counts, so a year that is merely mentioned (the year a
programme was adopted) does not add rows.
"""

import logging
import re

from esgcheck.quotes import without_emphasis
from esgcheck.settings import FIRST_YEAR, LAST_YEAR

_YEAR_PATTERNS = (
    re.compile(r"\b(\d{4})\s+data\b", re.IGNORECASE),
    re.compile(r"\bdata(?:\s+year)?\s+(\d{4})\b", re.IGNORECASE),
    re.compile(r"\bFY\s?(\d{4})\b", re.IGNORECASE),
)


def data_years(
    counting_rules: str, default: tuple[int, ...], logger: logging.Logger
) -> tuple[int, ...]:
    """The years named by the counting rules in ascending order, else `default` with a warning."""
    plain = without_emphasis(counting_rules)
    written = (int(year) for pattern in _YEAR_PATTERNS for year in pattern.findall(plain))
    found = {year for year in written if FIRST_YEAR <= year <= LAST_YEAR}
    if found:
        return tuple(sorted(found))
    logger.warning(
        "no data year was read from the counting rules, the default data years are used: %s",
        ", ".join(str(year) for year in default),
    )
    return default
