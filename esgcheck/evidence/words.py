"""Looking for words in text: the same rule for keywords and estimate markers."""

import re
import unicodedata

# From this length a word matches anywhere in a longer one, so that the parts of a compound word
# are found; a shorter one only at the start of a word, so that it does not hit every name.
_INSIDE_WORDS = 5


def fold(text: str) -> str:
    """Casefolded, without accents, with runs of white space as one space."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.split()).casefold()


def word_pattern(folded: str) -> re.Pattern[str]:
    """Finds a word that was folded, in a text that was folded."""
    start = r"(?<!\w)" if len(folded) < _INSIDE_WORDS else ""
    return re.compile(start + re.escape(folded))
