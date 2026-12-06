"""PDF extraction with PyMuPDF."""

from dataclasses import replace

import pymupdf

from esgcheck.documents import BLANK, NOT_RECOGNIZED, REPAIRED, ExtractionError, Unit
from esgcheck.settings import Settings

# MuPDF prints its own diagnostics to stderr; the report carries the causes instead.
pymupdf.TOOLS.mupdf_display_errors(False)


def _is_scan(text: str, has_image: bool, settings: Settings) -> bool:
    """Too little text layer and an image on the page: the page is a picture of text."""
    characters = len("".join(text.split()))
    return has_image and characters < max(settings.scan_min_chars, 1)


def _unit(number: int, page: pymupdf.Page, settings: Settings) -> Unit:
    address = f"page {number}"
    text = page.get_text("text", sort=True).strip()
    if _is_scan(text, bool(page.get_images(full=True)), settings):
        return Unit(address, "", "ocr", flags=frozenset({NOT_RECOGNIZED}))
    flags = frozenset() if text else frozenset({BLANK})
    return Unit(address, text, "text_layer", flags=flags)


def extract_pdf(data: bytes, settings: Settings) -> tuple[Unit, ...]:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except RuntimeError:  # PyMuPDF's FileDataError is a RuntimeError
        raise ExtractionError("damaged file") from None
    with document:
        if not document.is_pdf:
            raise ExtractionError("not a PDF file")
        if document.needs_pass:
            raise ExtractionError("password protected")
        try:
            units = tuple(
                _unit(number + 1, document.load_page(number), settings)
                for number in range(document.page_count)
            )
        except pymupdf.mupdf.FzErrorBase:
            raise ExtractionError("damaged file") from None
        if document.is_repaired:
            if not units:
                raise ExtractionError("damaged file")
            return tuple(replace(unit, flags=unit.flags | {REPAIRED}) for unit in units)
        return units
