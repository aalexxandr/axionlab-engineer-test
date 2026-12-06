"""Synthetic PDF files for tests, written with PyMuPDF."""

from pathlib import Path

import pymupdf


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
