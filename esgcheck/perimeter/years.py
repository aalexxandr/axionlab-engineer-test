"""The per-year view of control, and its comparison with the declared boundary (pure code)."""

import logging
from collections.abc import Sequence
from datetime import date

from esgcheck.catalogue.company import normalize
from esgcheck.perimeter.model import ControlledEntity, DeclaredStatement, Discrepancy


def control_in_year(entity: ControlledEntity, year: int) -> tuple[date, date] | None:
    """The first and last day of control within `year` (both inclusive), or None."""
    first = max(entity.start or date.min, date(year, 1, 1))
    last = min(entity.end or date.max, date(year, 12, 31))
    return (first, last) if first <= last else None


def _shown(control: tuple[date, date] | None) -> str:
    if control is None:
        return "not under control"
    return f"under control {control[0].isoformat()} to {control[1].isoformat()}"


def find_discrepancies(
    entities: Sequence[ControlledEntity],
    statements: Sequence[DeclaredStatement],
    logger: logging.Logger,
) -> tuple[Discrepancy, ...]:
    """Each year of a declared statement that the control dates contradict, logged as a warning.

    Names are matched without case and spacing; a declared name with no entity gives an info line,
    never an invented discrepancy.
    """
    by_name = {normalize(entity.name): entity for entity in entities}
    found: list[Discrepancy] = []
    seen: set[tuple[str, int, str]] = set()  # statements in several documents repeat each other
    for statement in statements:
        entity = by_name.get(normalize(statement.entity))
        if entity is None:
            logger.info(
                "%s is in the declared boundary but has no control events",
                statement.entity,
            )
            continue
        for year in sorted(set(statement.years)):
            control = control_in_year(entity, year)
            key = (normalize(entity.name), year, statement.status)
            if (statement.status == "excluded") == (control is not None) and key not in seen:
                seen.add(key)
                found.append(Discrepancy(entity.name, year, statement.status, control))
                logger.warning(
                    "perimeter discrepancy: %s in %d is declared %s but is %s",
                    entity.name,
                    year,
                    statement.status,
                    _shown(control),
                )
    return tuple(found)
