"""Rendering of a scanned page to a PNG that the model API accepts."""

import pymupdf

from esgcheck.settings import Settings

_MIN_DPI = 72  # below this the text of a page is no longer readable
_STEP = 0.8  # each re-render is at this share of the previous resolution


def render_page_png(page: pymupdf.Page, settings: Settings) -> bytes | None:
    """The page as a PNG at `scan_dpi`, or None when no resolution fits the limits.

    The longest side never exceeds `scan_max_edge` pixels, and a PNG larger than
    `scan_max_image_bytes` is rendered again at a lower resolution until it fits.
    """
    longest_points = max(page.rect.width, page.rect.height)
    if longest_points <= 0:
        return None
    dpi = min(settings.scan_dpi, int(settings.scan_max_edge * 72 / longest_points))
    while dpi >= _MIN_DPI:
        png = page.get_pixmap(dpi=dpi, alpha=False).tobytes("png")
        if len(png) <= settings.scan_max_image_bytes:
            return bytes(png)
        if dpi == _MIN_DPI:
            break
        dpi = max(int(dpi * _STEP), _MIN_DPI)
    return None
