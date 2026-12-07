"""The typed evidence that later stages work with."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

Stance = Literal["supports", "contradicts", "neutral"]
Concern = Literal["yes", "no", "unclear"]  # whether a fact is about the reporting company
Producer = Literal["company", "external", "unknown"]  # who produced the number
Role = Literal["numerator", "denominator", "reported_value", "component"]
Base = Literal["yes", "no", "unknown"]  # whether a denominator has the base the condition means
State = Literal["covered", "company_only", "missing"]  # of an evidence element in one year
AbsenceState = Literal["found", "absent", "unconfirmed"]
Checker = Literal["jev", "model", "mixed", ""]  # who looked through the documents

DATE_NOT_IN_SOURCE = "date_not_in_source"
COMPANY_CONFLICT = "company_conflict"  # the catalogue and the extraction disagree on whose it is


@dataclass(frozen=True)
class Candidate:
    """A page or row that is likely to matter, or a whole document when there is no address."""

    path: str
    address: str = ""


@dataclass(frozen=True)
class Number:
    text: str  # as the model gave it
    readings: tuple[Decimal, ...]  # two for a writing such as `1,250`; none when not a number
    unit: str
    role: Role
    base: Base | None = None  # only of a denominator
    base_reason: str = ""

    @property
    def value(self) -> Decimal | None:
        """The number, or None when the writing does not settle it."""
        return self.readings[0] if len(self.readings) == 1 else None


@dataclass(frozen=True)
class Fact:
    condition: str
    year: int
    elements: tuple[str, ...]  # the evidence elements it covers
    statement: str
    path: str
    address: str
    quote: str
    stance: Stance
    matches_evidence: bool
    match_reason: str
    company: Concern
    producer: Producer
    reliability: str  # of the document, from the catalogue
    event_date: str | None = None
    external_norm: str | None = None
    number: Number | None = None
    estimate: bool = False
    marks: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Discarded:
    """A fact that did not hold up, kept so that it can be looked at again."""

    fact: Fact
    reason: str


@dataclass(frozen=True)
class Contradiction:
    facts: tuple[Fact, ...]
    description: str


@dataclass(frozen=True)
class Coverage:
    element: str
    year: int
    state: State


@dataclass(frozen=True)
class AbsenceResult:
    """What looking again for a gap gave: an element without proof or a condition without a
    fact, in one year.

    `absent` is said only when every readable document was checked and every flagged one read
    again; otherwise a gap that stayed is `unconfirmed`, with the cause.
    """

    target: str  # an element id or a condition id
    year: int
    state: AbsenceState
    checker: Checker
    cause: str = ""


@dataclass(frozen=True)
class ObjectiveEvidence:
    """What was found for one objective.

    `unavailable` means that nothing is known, with the `cause`: it is never the same as an
    extraction that found no facts.
    """

    number: str  # as written in the objectives file
    status: Literal["extracted", "unavailable"]
    cause: str = ""
    facts: tuple[Fact, ...] = ()
    discarded: tuple[Discarded, ...] = ()
    contradictions: tuple[Contradiction, ...] = ()
    coverage: tuple[Coverage, ...] = ()
    unanswered: tuple[Candidate, ...] = ()  # candidates no answer used or rejected
    absence: tuple[AbsenceResult, ...] = ()


@dataclass(frozen=True)
class Evidence:
    objectives: tuple[ObjectiveEvidence, ...]
    unread: tuple[str, ...] = ()  # files and scanned pages that nothing could look at
