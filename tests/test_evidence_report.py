"""The lines that report the evidence, over a result written by hand."""

from dataclasses import replace

from evidence_fakes import condition, objective
from fakes import capture_logger

from esgcheck.evidence.model import (
    AbsenceResult,
    Coverage,
    Evidence,
    Fact,
    ObjectiveEvidence,
)
from esgcheck.evidence.report import Calls, report_evidence
from esgcheck.objectives.model import ObjectivesFile

FACT = Fact(
    "c1",
    2022,
    ("e1.1",),
    "we reuse water",
    "claim.pdf",
    "page 2",
    "We reuse water",
    "supports",
    True,
    "a statement",
    "yes",
    "company",
    "self_declared",
)


def report(evidence: Evidence, name: str) -> list[str]:
    logger, log = capture_logger(name)
    file = ObjectivesFile((objective(condition("c1")),), "", "", (2022,), "code")
    report_evidence(evidence, file, Calls(7, 2, 5, 3), logger)
    return log.lines


def test_every_total_is_in_its_place() -> None:
    results = [AbsenceResult("c1", 2022, "found", "jev")]
    results += [AbsenceResult("c1", 2022, "absent", "jev")] * 2
    results += [AbsenceResult("c1", 2022, "unconfirmed", "jev", "why")] * 3
    extracted = ObjectiveEvidence("7", "extracted", facts=(FACT,), absence=tuple(results))
    failed = ObjectiveEvidence("8", "unavailable", "why")

    lines = report(Evidence((extracted, failed), ("a.docx",)), "report-totals")

    assert lines[0] == (
        "info: evidence: objectives searched 1, unavailable 1 | facts 1, discarded 0 | "
        "absence: found 1, absent 2, unconfirmed 3 | unread 1 | calls 7, cached 2 | "
        "jev calls 5, jev cached 3"
    )


def test_a_gap_with_only_the_companys_word_says_so() -> None:
    evidence = ObjectiveEvidence(
        "7",
        "extracted",
        facts=(FACT, replace(FACT, address="page 3")),
        coverage=(Coverage("e1.1", 2022, "company_only"),),
        absence=(AbsenceResult("e1.1", 2022, "absent", "jev"),),
    )

    lines = report(Evidence((evidence,)), "report-company-only")

    assert lines[-1] == (
        "info: documents: claim.pdf (page 2, page 3) | without proof: "
        "e1.1 reuse meter: company statements only, absent objective=7 year=2022"
    )


def test_a_name_with_a_line_break_stays_on_one_line() -> None:
    lines = report(Evidence((), ("a\nb.docx",)), "report-unread")

    assert lines[1] == "info: evidence: could not be read: a b.docx"
