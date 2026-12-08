"""Whether the evidence an objective asks for is there: per element and data year."""

from collections.abc import Sequence

from esgcheck.evidence.model import Coverage, Fact, State
from esgcheck.objectives.model import Parse


def _state(facts: Sequence[Fact]) -> State:
    if not facts:
        return "missing"
    if all(fact.reliability == "self_declared" for fact in facts):
        return "company_only"
    return "covered"


def coverage(parse: Parse, years: Sequence[int], facts: Sequence[Fact]) -> tuple[Coverage, ...]:
    """A fact counts when it matches the evidence line and is not about another company."""
    counting = [fact for fact in facts if fact.matches_evidence and fact.company != "no"]
    return tuple(
        Coverage(
            element.id,
            year,
            _state([f for f in counting if f.year == year and element.id in f.elements]),
        )
        for item in parse.evidence_items
        for element in item.elements
        for year in years
    )
