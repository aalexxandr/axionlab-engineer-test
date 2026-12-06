"""Synthetic PDF files for tests, written with PyMuPDF."""

import os
from pathlib import Path

import pymupdf

from esgcheck.extract.render import render_page_png
from esgcheck.settings import Settings


def _document(pages: list[str | None]) -> pymupdf.Document:
    """A page is a text, `None` for an empty page, or `"[image]"` for an image-only page."""
    document = pymupdf.open()
    for content in pages:
        page = document.new_page()
        if content == "[image]":
            pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 80, 40))
            pixmap.clear_with(180)
            page.insert_image(pymupdf.Rect(50, 50, 250, 150), pixmap=pixmap)
        elif content:
            page.insert_text((72, 72), content)
    return document


def write_caption_and_image_pdf(path: Path, caption: str) -> Path:
    """One page with a text caption and an image."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), caption)
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 80, 40))
    page.insert_image(pymupdf.Rect(50, 100, 250, 200), pixmap=pixmap)
    path.write_bytes(document.tobytes())
    return path


def write_lines_pdf(path: Path, lines: list[tuple[int, str]]) -> Path:
    """One page with the given texts at the given vertical positions (in points)."""
    document = pymupdf.open()
    page = document.new_page()
    for y, text in lines:
        page.insert_text((72, y), text)
    path.write_bytes(document.tobytes())
    return path


def write_inline_image_pdf(path: Path) -> Path:
    """One page whose only content is an inline image (not listed among the page resources)."""
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((10, 10), " ")
    document.update_stream(
        page.get_contents()[0],
        b"q 200 0 0 200 50 50 cm BI /W 2 /H 2 /CS /G /BPC 8 ID \x00\xff\xff\x00 EI Q",
    )
    path.write_bytes(document.tobytes())
    return path


def write_png_named_pdf(path: Path) -> Path:
    """A PNG image under a `.pdf` name."""
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20))
    path.write_bytes(pixmap.tobytes("png"))
    return path


def write_pdf(path: Path, pages: list[str | None]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_document(pages).tobytes())
    return path


def write_encrypted_pdf(path: Path, pages: list[str | None], password: str = "secret") -> Path:
    data = _document(pages).tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password + "-owner"
    )
    path.write_bytes(data)
    return path


def write_noisy_scan_pdf(path: Path, pages: int = 1) -> Path:
    """Pages that hold only a full-page grey image of random pixels (about 200 dpi on A4), so the
    size of a rendered PNG grows with the resolution."""
    document = pymupdf.open()
    for _ in range(pages):
        page = document.new_page()
        pixmap = pymupdf.Pixmap(pymupdf.csGRAY, 1700, 2300, os.urandom(1700 * 2300), False)
        page.insert_image(page.rect, pixmap=pixmap)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(document.tobytes())
    return path


def render_first_page(pdf: Path, settings: Settings) -> bytes | None:
    """The first page of a PDF as the PNG that would be sent to the model."""
    with pymupdf.open(pdf) as document:
        return render_page_png(document[0], settings)


def png_size(png: bytes) -> tuple[int, int]:
    pixmap = pymupdf.Pixmap(png)
    return pixmap.width, pixmap.height
