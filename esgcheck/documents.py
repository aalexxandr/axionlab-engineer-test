"""The data model of extraction: addressed text units, documents and the extraction report."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

Kind = Literal["pdf", "xlsx", "csv"]
Source = Literal["text_layer", "ocr", "cell", "csv_row"]

# The shape of a business number such as `4.1.2` or `T.3`. Each part is at most three characters;
# this keeps dates such as `12.03.2024` from being taken for one.
BUSINESS_ID = r"(?:[A-Za-z]{1,3}|\d{1,3})(?:\.\d{1,3})+"

BLANK = "blank"
NOT_RECOGNIZED = "not_recognized"
NUMBERS_UNVERIFIED = "numbers_unverified"
HIDDEN_SHEET = "hidden_sheet"
FORMULA_RECOMPUTED = "formula_recomputed"
FORMULA_UNRESOLVED = "formula_unresolved"
REPAIRED = "repaired"

NO_KEY = "no Anthropic API key"
# Why a request was not sent: a limit of the run was reached.
REQUEST_LIMIT = "the run's model request limit was reached (ESGCHECK_MAX_MODEL_REQUESTS)"
COST_LIMIT = "the run's cost limit was reached (ESGCHECK_MAX_RUN_COST_USD)"


def refused_by_limit(cause: str) -> bool:
    """Whether a cause says that a limit of the run refused the request."""
    return REQUEST_LIMIT in cause or COST_LIMIT in cause


@dataclass(frozen=True)
class Unit:
    """One addressed piece of text: a PDF page, a sheet row or a CSV row."""

    address: str
    text: str
    source: Source
    business_id: str | None = None
    flags: frozenset[str] = frozenset()
    note: str = ""  # why a scanned page was not recognised


@dataclass(frozen=True)
class Document:
    path: str
    sha256: str
    kind: Kind
    units: tuple[Unit, ...]


def addressed_units(document: Document) -> list[str]:
    """Each page or row that has text, after its address: how a model is shown a document."""
    return [f"[{unit.address}] {unit.text}" for unit in document.units if unit.text.strip()]


def pack[Item](
    items: Sequence[Item], size: Callable[[Item], int], limit: int, separator: int = 0
) -> list[list[Item]]:
    """The items grouped in order, each group within `limit` with its separators.

    An item larger than the limit is a group of its own.
    """
    groups: list[list[Item]] = []
    length = 0
    for item in items:
        if groups and length + separator + size(item) <= limit:
            groups[-1].append(item)
            length += separator + size(item)
        else:
            groups.append([item])
            length = size(item)
    return groups


def text_parts(document: Document, limit: int) -> list[str]:
    """The text of the document, split between pages or rows into parts within `limit`.

    A page or row longer than the limit is a part of its own: it is never cut.
    """
    return ["\n".join(lines) for lines in pack(addressed_units(document), len, limit, 1)]


@dataclass(frozen=True)
class FileError:
    path: str
    cause: str


@dataclass(frozen=True)
class ExtractionReport:
    documents: tuple[Document, ...] = ()
    unsupported: tuple[str, ...] = ()
    errors: tuple[FileError, ...] = ()
    model_calls: int = 0
    model_cached: int = 0

    def _count(self, kind: Kind) -> int:
        return sum(document.kind == kind for document in self.documents)

    def _units(self) -> list[Unit]:
        return [unit for document in self.documents for unit in document.units]

    @property
    def pages(self) -> int:
        return sum(len(document.units) for document in self.documents if document.kind == "pdf")

    @property
    def scanned(self) -> int:
        return sum(unit.source == "ocr" for unit in self._units())

    @property
    def not_recognised(self) -> int:
        return sum(NOT_RECOGNIZED in unit.flags for unit in self._units())

    @property
    def page_errors(self) -> tuple[FileError, ...]:
        """Scanned pages that failed for a reason other than a missing key, in file order."""
        return tuple(
            FileError(document.path, f"{unit.address}: {unit.note}")
            for document in self.documents
            for unit in document.units
            if NOT_RECOGNIZED in unit.flags and unit.note and unit.note != NO_KEY
        )

    @property
    def files(self) -> int:
        return len(self.documents) + len(self.unsupported) + len(self.errors)

    def summary_line(self) -> str:
        return (
            f"extraction: files {self.files} | pdf {self._count('pdf')} "
            f"xlsx {self._count('xlsx')} csv {self._count('csv')} | pages {self.pages} | "
            f"scanned {self.scanned} (recognised {self.scanned - self.not_recognised}, "
            f"not recognised {self.not_recognised}) | unsupported {len(self.unsupported)} | "
            f"errors {len(self.errors)} | calls {self.model_calls} | cached {self.model_cached}"
        )


class ExtractionError(Exception):
    """A file cannot be read. The message is the short cause shown in the report."""
