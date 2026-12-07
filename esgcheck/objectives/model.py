"""The typed description of the objectives file that later stages work with."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

SplitMethod = Literal["code", "model", "none"]
Status = Literal["parsed", "unavailable"]
ReadingSource = Literal["objective", "counting_rules"]
Source = Literal[ReadingSource, "definitions"]
ReadingKind = Literal["point", "period"]
ConditionKind = Literal["numeric", "semantic"]
QuantityKind = Literal["share", "rate", "count", "amount"]
Comparator = Literal[">=", ">", "<=", "<", "=="]
Operator = Literal["all", "any"]
QuestionKind = Literal["absence", "verification"]


def block(lines: list[str], start: int, end: int) -> str:
    """The text of `lines[start:end]`, without surrounding blank lines."""
    return "\n".join(lines[start:end]).strip()


@dataclass(frozen=True)
class Quote:
    """Words copied from the objectives file, and the part of it they come from."""

    source: Source
    text: str


@dataclass(frozen=True)
class ReadingRule:
    """`point`: the state on a given day; `period`: events of the whole year."""

    kind: ReadingKind
    month: int | None  # the three are None for a period rule
    day: int | None
    year_offset: int | None  # years after the data year
    quote: Quote


@dataclass(frozen=True)
class NumericSpec:
    quantity: str
    kind: QuantityKind
    comparator: Comparator
    threshold: Decimal
    threshold_text: str  # as written in the objective
    unit: str
    numerator: str
    denominator: str | None


@dataclass(frozen=True)
class Deadline:
    month: int
    day: int
    year_offset: int
    quote: Quote


@dataclass(frozen=True)
class Norm:
    """A standard, law or template the file relies on but does not define."""

    name: str
    used_for: str


@dataclass(frozen=True)
class Condition:
    id: str
    kind: ConditionKind
    statement: str
    quote: Quote
    numeric: NumericSpec | None
    deadline: Deadline | None
    evidence_items: tuple[str, ...]
    definitions: tuple[str, ...]
    external_norms: tuple[Norm, ...]
    keywords: Mapping[str, tuple[str, ...]]  # by language


@dataclass(frozen=True)
class Logic:
    op: Operator
    items: "tuple[str | Logic, ...]"  # condition ids and groups


@dataclass(frozen=True)
class Element:
    id: str
    text: str


@dataclass(frozen=True)
class EvidenceItem:
    id: str
    document_type: str
    elements: tuple[Element, ...]  # what the document must cover


@dataclass(frozen=True)
class Question:
    """A yes/no question for Jev; the text may hold `{year}` and `{reading_date}`."""

    kind: QuestionKind
    target: str  # a condition id or an element id
    text: str


@dataclass(frozen=True)
class ReferenceCode:
    code: str
    quote: Quote


@dataclass(frozen=True)
class SpecialCase:
    text: str
    quote: Quote


@dataclass(frozen=True)
class Parse:
    reading: ReadingRule
    conditions: tuple[Condition, ...]
    logic: Logic
    evidence_quote: Quote
    evidence_items: tuple[EvidenceItem, ...]
    questions: tuple[Question, ...]
    reference_codes: tuple[ReferenceCode, ...]
    special_cases: tuple[SpecialCase, ...]


@dataclass(frozen=True)
class Objective:
    number: str  # as written in the file
    title: str
    text: str
    status: Status = "unavailable"
    cause: str = ""  # why there is no parse
    parse: Parse | None = None  # filled when the status is `parsed`


@dataclass(frozen=True)
class Parts:
    """The objectives and the two sections of the file, however they were found."""

    objectives: tuple[Objective, ...]
    counting_rules: str
    definitions: str


@dataclass(frozen=True)
class ObjectivesFile:
    objectives: tuple[Objective, ...]
    counting_rules: str
    definitions: str
    data_years: tuple[int, ...]
    split_method: SplitMethod
