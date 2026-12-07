"""What a run says about the evidence it found."""

import logging
from dataclasses import dataclass

from esgcheck.evidence.model import Evidence, ObjectiveEvidence
from esgcheck.log import stage_logger
from esgcheck.objectives.model import ObjectivesFile, Parse


@dataclass(frozen=True)
class Calls:
    """The requests the search sent and the answers it took from the cache."""

    model: int
    model_cached: int
    jev: int
    jev_cached: int


def _documents(evidence: ObjectiveEvidence, year: int) -> str:
    """The documents of the facts of a year, each with the places the facts come from."""
    places: dict[str, dict[str, None]] = {}
    for fact in evidence.facts:
        if fact.year == year:
            places.setdefault(fact.path, {})[fact.address] = None
    named = [f"{path} ({', '.join(addresses)})" for path, addresses in sorted(places.items())]
    return "; ".join(named) or "none"


def _without_proof(evidence: ObjectiveEvidence, parse: Parse, year: int) -> str:
    """The elements no independent fact covers, with what looking again gave."""
    texts = {e.id: e.text for item in parse.evidence_items for e in item.elements}
    states = {(a.target, a.year): a.state for a in evidence.absence}
    gaps = []
    for entry in evidence.coverage:
        if entry.year != year or entry.state == "covered":
            continue
        said = states.get((entry.element, year), "not checked")
        if entry.state == "company_only":
            said = f"company statements only, {said}"
        gaps.append(f"{entry.element} {texts.get(entry.element, '')}: {said}")
    return "; ".join(gaps) or "none"


def report_evidence(
    evidence: Evidence,
    file: ObjectivesFile,
    calls: Calls,
    logger: logging.Logger,
) -> None:
    """One `evidence:` line with the totals, then one line for each objective and year."""
    found = evidence.objectives
    searched = sum(item.status == "extracted" for item in found)
    absence = [result.state for item in found for result in item.absence]
    logger.info(
        "evidence: objectives searched %d, unavailable %d | facts %d, discarded %d | "
        "absence: found %d, absent %d, unconfirmed %d | unread %d | calls %d, cached %d | "
        "jev calls %d, jev cached %d",
        searched,
        len(found) - searched,
        sum(len(item.facts) for item in found),
        sum(len(item.discarded) for item in found),
        absence.count("found"),
        absence.count("absent"),
        absence.count("unconfirmed"),
        len(evidence.unread),
        calls.model,
        calls.model_cached,
        calls.jev,
        calls.jev_cached,
    )
    if evidence.unread:
        unread = "; ".join(evidence.unread)
        logger.info("evidence: could not be read: %s", " ".join(unread.split()))
    parses = {o.number: o.parse for o in file.objectives if o.parse is not None}
    for item in found:
        parse = parses.get(item.number)
        if item.status != "extracted" or parse is None:
            continue
        for year in file.data_years:
            of_year = stage_logger(logger, objective=item.number, year=year)
            line = (
                f"documents: {_documents(item, year)} | "
                f"without proof: {_without_proof(item, parse, year)}"
            )
            of_year.info("%s", " ".join(line.split()))  # model and file text stays on its line
