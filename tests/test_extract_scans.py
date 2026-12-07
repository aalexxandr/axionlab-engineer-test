import dataclasses
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from fakes import ScriptedTransport, capture_logger, model_client
from pdfs import png_size, render_first_page, write_noisy_scan_pdf, write_pdf

from esgcheck.documents import BLANK, NOT_RECOGNIZED, NUMBERS_UNVERIFIED, Document
from esgcheck.extract import extract_dataroom
from esgcheck.extract.render import render_page_png
from esgcheck.model.client import KeyRejectedError, ModelError
from esgcheck.model.prompts import load_prompt
from esgcheck.settings import Secret, Settings


def make_settings(tmp_path: Path, **overrides: object) -> Settings:
    return dataclasses.replace(
        Settings(),
        cache_dir=tmp_path / "cache",
        anthropic_api_key=Secret("test-key-123"),
        **overrides,  # type: ignore[arg-type]
    )


def run(
    tmp_path: Path, script: list[str | Exception], **overrides: object
) -> tuple[Document, ScriptedTransport, list[str]]:
    settings = make_settings(tmp_path / "state", **overrides)
    logger, handler = capture_logger("test-scans")
    transport = ScriptedTransport(script)
    client = model_client(settings, transport, logger)
    result = extract_dataroom(tmp_path / "room", settings, logger, client)
    [document] = result.documents
    return document, transport, handler.lines


def page_png(settings: Settings, pdf: Path) -> bytes:
    png = render_first_page(pdf, settings)
    assert png is not None
    return png


def test_the_page_is_rendered_at_the_configured_dpi(tmp_path: Path) -> None:
    pdf = write_noisy_scan_pdf(tmp_path / "a.pdf")

    width, height = png_size(page_png(Settings(scan_dpi=150), pdf))

    # A4 is 595 x 841.9 points; MuPDF may round a pixel up.
    assert abs(width - 595 * 150 / 72) <= 2
    assert abs(height - 841.9 * 150 / 72) <= 2


def test_a_higher_dpi_gives_a_larger_image(tmp_path: Path) -> None:
    pdf = write_noisy_scan_pdf(tmp_path / "a.pdf")

    small = png_size(page_png(Settings(scan_dpi=100), pdf))
    large = png_size(page_png(Settings(scan_dpi=200), pdf))

    assert large[0] > small[0]


def test_the_longest_side_is_limited_by_the_setting(tmp_path: Path) -> None:
    pdf = write_noisy_scan_pdf(tmp_path / "a.pdf")

    width, height = png_size(page_png(Settings(scan_dpi=200, scan_max_edge=1000), pdf))

    assert 950 <= max(width, height) <= 1000


def test_a_png_over_the_byte_limit_is_rendered_again_smaller(tmp_path: Path) -> None:
    pdf = write_noisy_scan_pdf(tmp_path / "a.pdf")
    full = page_png(Settings(scan_dpi=200), pdf)
    limit = len(full) * 2 // 3

    png = page_png(Settings(scan_dpi=200, scan_max_image_bytes=limit), pdf)

    assert len(png) <= limit
    assert png_size(png)[0] < png_size(full)[0]


def test_72_dpi_is_tried_before_giving_up(tmp_path: Path) -> None:
    pdf = write_noisy_scan_pdf(tmp_path / "a.pdf")
    at_72 = len(page_png(Settings(scan_dpi=72), pdf))
    at_81 = len(page_png(Settings(scan_dpi=81), pdf))
    limit = (at_72 + at_81) // 2
    assert at_72 < limit < at_81

    png = page_png(Settings(scan_dpi=200, scan_max_image_bytes=limit), pdf)

    assert abs(png_size(png)[0] - 595) <= 2


def test_a_page_of_no_size_gives_no_image() -> None:
    page = SimpleNamespace(rect=SimpleNamespace(width=0.0, height=0.0))

    assert render_page_png(page, Settings()) is None  # type: ignore[arg-type]


def test_the_prompt_asks_for_the_no_text_answer_that_the_code_expects() -> None:
    assert "`[no text]`" in load_prompt("ocr_page_v2").text


def test_a_page_that_cannot_fit_the_limit_gives_no_image(tmp_path: Path) -> None:
    pdf = write_noisy_scan_pdf(tmp_path / "a.pdf")

    assert render_first_page(pdf, Settings(scan_dpi=200, scan_max_image_bytes=10_000)) is None


def test_transcription_with_a_key(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]"])

    document, transport, _ = run(tmp_path, ["Certificate total 1 500 MWh"])

    [unit] = document.units
    assert unit.text == "Certificate total 1 500 MWh"
    assert unit.source == "ocr"
    assert unit.address == "page 1"
    assert unit.flags == frozenset({NUMBERS_UNVERIFIED})
    assert unit.note == ""
    [request] = transport.requests
    assert request.image_png is not None
    assert request.image_png.startswith(b"\x89PNG")
    assert request.prompt.version == "ocr_page_v2"


def test_the_prompt_sent_is_the_versioned_file(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]"])

    _, transport, _ = run(tmp_path, ["text"])

    assert transport.requests[0].prompt.text.startswith("You are a transcription engine")


def test_the_answer_is_trimmed(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]"])

    document, _, _ = run(tmp_path, ["\n  Total 12  \n\n"])

    assert document.units[0].text == "Total 12"


def test_a_page_without_text_is_blank_not_unrecognised(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]"])

    document, _, _ = run(tmp_path, ["[no text]"])

    [unit] = document.units
    assert unit.text == ""
    assert unit.flags == frozenset({BLANK})
    assert unit.source == "ocr"


def test_text_pages_are_not_sent_to_the_model(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "mixed.pdf", ["A page with plenty of readable text", "[image]"])

    document, transport, _ = run(tmp_path, ["Scanned page"])

    assert [unit.source for unit in document.units] == ["text_layer", "ocr"]
    assert len(transport.requests) == 1


def test_no_key_leaves_the_page_not_recognised_with_one_warning(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]", "[image]"])
    settings = dataclasses.replace(Settings(), cache_dir=tmp_path / "cache")
    logger, handler = capture_logger("test-scans")
    client = model_client(settings, None, logger)

    result = extract_dataroom(tmp_path / "room", settings, logger, client)

    [document] = result.documents
    assert all(unit.text == "" and NOT_RECOGNIZED in unit.flags for unit in document.units)
    assert [line for line in handler.lines if line.startswith("warning:")] == [
        "warning: 2 scanned pages were not recognised"
    ]
    assert result.report.page_errors == ()
    assert result.report.errors == ()


def test_no_model_at_all_behaves_like_no_key(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]"])

    result = extract_dataroom(tmp_path / "room", Settings(), logging.getLogger("test-scans"))

    [unit] = result.documents[0].units
    assert NOT_RECOGNIZED in unit.flags
    assert unit.note == "no Anthropic API key"


def test_a_failed_call_leaves_the_page_not_recognised_and_is_in_the_report(
    tmp_path: Path,
) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]"])
    settings = make_settings(tmp_path / "state")
    logger, handler = capture_logger("test-scans")
    client = model_client(
        settings, ScriptedTransport([ModelError("request failed (HTTP 400)")]), logger
    )

    result = extract_dataroom(tmp_path / "room", settings, logger, client)

    [unit] = result.documents[0].units
    assert NOT_RECOGNIZED in unit.flags and unit.text == ""
    assert unit.note == "request failed (HTTP 400)"
    [error] = result.report.page_errors
    assert (error.path, error.cause) == ("scan.pdf", "page 1: request failed (HTTP 400)")
    assert "warning: scan.pdf: page 1: request failed (HTTP 400)" in handler.lines
    assert "warning: 1 scanned page was not recognised" in handler.lines


def test_a_rejected_key_says_so_in_the_report(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]", "[image]"])
    settings = make_settings(tmp_path / "state")
    logger, _ = capture_logger("test-scans")
    client = model_client(settings, ScriptedTransport([KeyRejectedError("HTTP 401")]), logger)

    result = extract_dataroom(tmp_path / "room", settings, logger, client)

    assert [error.cause for error in result.report.page_errors] == [
        "page 1: the Anthropic API key was rejected",
        "page 2: the Anthropic API key was rejected",
    ]


def test_a_page_image_that_is_too_large_is_not_recognised_with_a_cause(tmp_path: Path) -> None:
    write_noisy_scan_pdf(tmp_path / "room" / "scan.pdf")

    document, transport, _ = run(tmp_path, ["never"], scan_max_image_bytes=10_000)

    [unit] = document.units
    assert NOT_RECOGNIZED in unit.flags
    assert unit.note == "the page image is too large to send"
    assert transport.requests == []


def test_the_second_run_uses_the_cache_and_gives_the_same_text(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]"])
    first, first_transport, _ = run(tmp_path, ["Certificate total 1 500 MWh"])
    second, second_transport, _ = run(tmp_path, ["something else"])

    assert second.units == first.units
    assert len(first_transport.requests) == 1
    assert second_transport.requests == []


def test_a_renamed_file_uses_the_cache(tmp_path: Path) -> None:
    pdf = write_pdf(tmp_path / "room" / "a.pdf", ["[image]"])
    run(tmp_path, ["Certificate total 1 500 MWh"])
    pdf.rename(tmp_path / "room" / "b.pdf")

    document, transport, _ = run(tmp_path, ["other"])

    assert document.path == "b.pdf"
    assert transport.requests == []
    assert document.units[0].text == "Certificate total 1 500 MWh"


def test_report_counts_calls_and_cached_answers_end_to_end(tmp_path: Path) -> None:
    write_pdf(tmp_path / "room" / "scan.pdf", ["[image]", "[image]"])
    settings = make_settings(tmp_path / "state")
    logger, _ = capture_logger("test-scans")
    client = model_client(settings, ScriptedTransport(["same text"]), logger)

    result = extract_dataroom(tmp_path / "room", settings, logger, client)

    # Both pages carry the same synthetic image, so the second is a cache hit.
    assert (result.report.model_calls, result.report.model_cached) == (1, 1)
    assert "scanned 2 (recognised 2, not recognised 0)" in result.report.summary_line()


@pytest.mark.parametrize("pages", [3])
def test_pages_keep_their_numbers_and_order(tmp_path: Path, pages: int) -> None:
    write_noisy_scan_pdf(tmp_path / "room" / "scan.pdf", pages=pages)

    document, _, _ = run(tmp_path, ["one", "two", "three"])

    assert [(unit.address, unit.text) for unit in document.units] == [
        ("page 1", "one"),
        ("page 2", "two"),
        ("page 3", "three"),
    ]
