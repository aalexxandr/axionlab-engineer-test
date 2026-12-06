"""The perimeter: controlled entities with their events, the declared boundary, discrepancies."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

Role = Literal["control_start", "control_end", "context"]
Status = Literal["included", "excluded"]


@dataclass(frozen=True)
class Event:
    type: str
    role: Role
    date: date | None
    path: str
    address: str
    quote: str


@dataclass(frozen=True)
class ControlledEntity:
    """An entity or site; `start` None means control from before every year, `end` None ongoing."""

    name: str
    kind: str
    parent: str | None
    start: date | None
    end: date | None
    events: tuple[Event, ...]
    self_declared_basis: bool = False


@dataclass(frozen=True)
class DeclaredStatement:
    entity: str
    years: tuple[int, ...]
    status: Status
    path: str
    address: str
    quote: str


@dataclass(frozen=True)
class Discrepancy:
    """A declared statement that the per-year view contradicts; `control` None: not controlled."""

    entity: str
    year: int
    declared: Status
    control: tuple[date, date] | None


@dataclass(frozen=True)
class Perimeter:
    entities: tuple[ControlledEntity, ...] = ()
    declared: tuple[DeclaredStatement, ...] = ()
    discrepancies: tuple[Discrepancy, ...] = ()
    discarded: int = 0
