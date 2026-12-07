"""Turns the files of a data room into addressed text units."""

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from esgcheck.documents import (
    REPAIRED,
    Document,
    ExtractionError,
    ExtractionReport,
    FileError,
    Kind,
    Unit,
)
from esgcheck.extract.csv_file import extract_csv
from esgcheck.extract.pdf import extract_pdf
from esgcheck.extract.xlsx import extract_xlsx
from esgcheck.log import log_cause
from esgcheck.model.client import ModelClient
from esgcheck.settings import Settings

_Extractor = Callable[[bytes, Settings], tuple[Unit, ...]]


def _extractors(model: ModelClient | None) -> dict[str, tuple[Kind, _Extractor]]:
    return {
        ".pdf": ("pdf", lambda data, settings: extract_pdf(data, settings, model)),
        ".xlsx": ("xlsx", extract_xlsx),
        ".csv": ("csv", extract_csv),
    }


@dataclass(frozen=True)
class Extraction:
    documents: tuple[Document, ...]
    report: ExtractionReport


def _extract_file(
    path: Path, relative: str, kind: Kind, extractor: _Extractor, settings: Settings
) -> Document:
    data = path.read_bytes()
    if not data:
        raise ExtractionError("empty file")
    return Document(relative, hashlib.sha256(data).hexdigest(), kind, extractor(data, settings))


def extract_dataroom(
    root: Path,
    settings: Settings,
    logger: logging.Logger,
    model: ModelClient | None = None,
) -> Extraction:
    extractors = _extractors(model)
    documents: list[Document] = []
    unsupported: list[str] = []
    errors: list[FileError] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(root).parts
        if any(part.startswith(".") for part in parts) or path.name.startswith("~$"):
            continue
        relative = path.relative_to(root).as_posix()
        entry = extractors.get(path.suffix.lower())
        if entry is None:
            unsupported.append(relative)
            continue
        kind, extractor = entry
        try:
            documents.append(_extract_file(path, relative, kind, extractor, settings))
        except ExtractionError as error:
            errors.append(FileError(relative, str(error)))
        except OSError:
            errors.append(FileError(relative, "cannot read file"))
        except Exception as error:  # one broken file must never stop the run
            errors.append(FileError(relative, f"unexpected error ({type(error).__name__})"))
    report = ExtractionReport(
        tuple(documents),
        tuple(unsupported),
        tuple(errors),
        model.calls if model else 0,
        model.cached if model else 0,
    )
    _log(report, logger)
    return Extraction(tuple(documents), report)


def _log(report: ExtractionReport, logger: logging.Logger) -> None:
    for error in report.errors:
        logger.warning("%s: %s", error.path, error.cause)
    for path in report.unsupported:
        logger.warning("%s: unsupported file type", path)
    for document in report.documents:
        if any(REPAIRED in unit.flags for unit in document.units):
            logger.warning("%s: repaired while reading, content may be incomplete", document.path)
    for page_error in report.page_errors:
        log_cause(logger, page_error.cause, "%s: %s", page_error.path, page_error.cause)
    if report.not_recognised:
        count = report.not_recognised
        verb = "page was" if count == 1 else "pages were"
        logger.warning("%d scanned %s not recognised", count, verb)
    logger.info(report.summary_line())
