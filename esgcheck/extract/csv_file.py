"""CSV extraction: one unit per non-blank record."""

import codecs
import csv
import io
import sys

from esgcheck.documents import ExtractionError, Unit
from esgcheck.settings import Settings

_DELIMITERS = (";", ",", "\t")  # a tie goes to the first
_UTF16_MARKS = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
_UTF32_MARKS = (codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)  # checked first: LE starts like UTF-16
# The first bytes of files that are known not to be text: PNG, PDF, ZIP (also xlsx, docx),
# old Office (OLE2), JPEG, GIF.
_NOT_TEXT = (b"\x89PNG", b"%PDF", b"PK\x03\x04", b"\xd0\xcf\x11\xe0", b"\xff\xd8\xff", b"GIF8")


def _decode(data: bytes) -> str:
    """UTF-8 (with or without BOM), UTF-16 or UTF-32 with a mark, else Windows-1252, else Latin-1.

    A file that is known not to be text, or that holds NUL bytes without a UTF-16/32 mark
    (UTF-16 or UTF-32 written without one, or binary data), is an error: decoding it would
    give garbage that looks like data."""
    if data.startswith(_UTF32_MARKS):
        return data.decode("utf-32")
    if data.startswith(_UTF16_MARKS):
        return data.decode("utf-16")
    if data.startswith(_NOT_TEXT) or b"\x00" in data:
        raise ExtractionError("not a text file")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:  # cp1252 leaves five byte values undefined; Latin-1 has none
        return data.decode("latin-1")


def _header_line(text: str) -> str:
    """The first line with content, up to its end; line breaks inside quotes belong to it."""
    quoted = False
    start = 0
    for index, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif char in "\r\n" and not quoted:
            line = text[start:index]
            if line.strip(" \t\u00a0" + "".join(_DELIMITERS)):
                return line
            start = index + 1
    return text[start:]


def _delimiter(text: str) -> str:
    """The delimiter that occurs most often in the header line outside quotes."""
    counts = dict.fromkeys(_DELIMITERS, 0)
    quoted = False
    for char in _header_line(text):
        if char == '"':
            quoted = not quoted
        elif not quoted and char in counts:
            counts[char] += 1
    return max(_DELIMITERS, key=lambda delimiter: counts[delimiter])


def _column_name(header: list[str], index: int) -> str:
    name = header[index] if index < len(header) else ""
    return name or f"column {index + 1}"


def _clean(value: str) -> str:
    return " ".join(value.split())


def extract_csv(data: bytes, settings: Settings) -> tuple[Unit, ...]:
    csv.field_size_limit(sys.maxsize // 2)  # a field is limited only by the file itself
    text = _decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    header: list[str] | None = None
    units: list[Unit] = []
    for number, record in enumerate(reader, start=1):
        values = [_clean(value) for value in record]
        if not any(values):
            continue
        if header is None:  # the header is the first line that is not blank
            header = values
            continue
        parts = [
            f"{_column_name(header, index)}: {value}" for index, value in enumerate(values) if value
        ]
        if parts:
            units.append(Unit(f"row {number}", " | ".join(parts), "csv_row"))
    return tuple(units)
