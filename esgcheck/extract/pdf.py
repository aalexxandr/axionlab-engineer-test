"""PDF extraction with PyMuPDF."""

from dataclasses import replace

import pymupdf

from esgcheck.documents import (
    BLANK,
    NO_KEY,
    NOT_RECOGNIZED,
    NUMBERS_UNVERIFIED,
    REPAIRED,
    ExtractionError,
    Unit,
)
from esgcheck.extract.render import render_page_png
from esgcheck.model.client import Answer, ModelClient
from esgcheck.model.prompts import load_prompt
from esgcheck.settings import Settings

_NO_TEXT = "[no text]"  # the answer the transcription prompt asks for on a page without text

# MuPDF prints its own diagnostics to stderr; the report carries the causes instead.
pymupdf.TOOLS.mupdf_display_errors(False)


def _is_scan(text: str, has_image: bool, settings: Settings) -> bool:
    """Too little text layer and an image on the page: the page is a picture of text."""
    characters = len("".join(text.split()))
    return has_image and characters < max(settings.scan_min_chars, 1)


def _not_recognised(address: str, note: str) -> Unit:
    return Unit(address, "", "ocr", flags=frozenset({NOT_RECOGNIZED}), note=note)


def _transcribe(
    address: str, page: pymupdf.Page, settings: Settings, model: ModelClient | None
) -> Unit:
    if model is None:
        return _not_recognised(address, NO_KEY)
    png = render_page_png(page, settings)
    if png is None:
        return _not_recognised(address, "the page image is too large to send")
    result = model.transcribe_image(png, load_prompt(settings.ocr_prompt_version))
    if not isinstance(result, Answer):
        return _not_recognised(address, result.reason)
    text = result.text.strip()
    if text == _NO_TEXT:
        return Unit(address, "", "ocr", flags=frozenset({BLANK}))
    return Unit(address, text, "ocr", flags=frozenset({NUMBERS_UNVERIFIED}))


def _unit(number: int, page: pymupdf.Page, settings: Settings, model: ModelClient | None) -> Unit:
    address = f"page {number}"
    text = page.get_text("text", sort=True).strip()
    if _is_scan(text, bool(page.get_image_info()), settings):
        return _transcribe(address, page, settings, model)
    flags = frozenset() if text else frozenset({BLANK})
    return Unit(address, text, "text_layer", flags=flags)


def extract_pdf(
    data: bytes, settings: Settings, model: ModelClient | None = None
) -> tuple[Unit, ...]:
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
                _unit(number + 1, document.load_page(number), settings, model)
                for number in range(document.page_count)
            )
        except pymupdf.mupdf.FzErrorBase:
            raise ExtractionError("damaged file") from None
        if document.is_repaired:
            if not units:
                raise ExtractionError("damaged file")
            return tuple(replace(unit, flags=unit.flags | {REPAIRED}) for unit in units)
        return units
