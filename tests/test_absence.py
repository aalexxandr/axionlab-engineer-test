"""The absence check: what is asked of whom, what is read again and what counts as absent."""

import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from evidence_fakes import QUOTE, AnsweringModel, answer, condition, fact, objective, rows
from fakes import LogCapture, capture_logger, model_client
from jev_fakes import FakeJev, jev_client

from esgcheck.catalogue.card import Card
from esgcheck.documents import NOT_RECOGNIZED, Document, ExtractionReport, FileError, Unit
from esgcheck.evidence.absence import unread_sources
from esgcheck.evidence.model import AbsenceResult, Evidence, ObjectiveEvidence
from esgcheck.evidence.run import search_evidence
from esgcheck.jev.client import JevReply, JevRequest
from esgcheck.model.budget import Budget
from esgcheck.model.client import ModelError, Request
from esgcheck.objectives.model import (
    Element,
    EvidenceItem,
    Objective,
    ObjectivesFile,
    Question,
)
from esgcheck.perimeter.model import Perimeter
from esgcheck.settings import Settings

MAINS = rows("a_mains.csv", "Mains water;900;m3")
OTHER = rows("b_other.csv", "Canteen menu")
REUSE = rows("c_reuse.csv", "Water reused;310;m3")
DOCUMENTS = (MAINS, OTHER, REUSE)
CARDS = (
    Card("a_mains.csv", "ok", reliability="primary_record", company="own"),
    Card("b_other.csv", "ok", reliability="third_party", company="other"),
    Card("c_reuse.csv", "ok", reliability="primary_record", company="own"),
)
ABOUT_C1 = "Does this document speak of water use in {year}?"
ABOUT_MAINS = "Does this document give mains meter readings for {year}?"
ABOUT_REUSE = "Does this document give reuse meter readings for {year}?"
REUSE_2022 = ABOUT_REUSE.format(year=2022)


def water_objective() -> Objective:
    base = objective(replace(condition("c1"), quote=QUOTE))
    assert base.parse is not None
    parse = replace(
        base.parse,
        evidence_items=(
            EvidenceItem(
                "e1",
                "meter report",
                (Element("e1.1", "mains meter"), Element("e1.2", "reuse meter")),
            ),
        ),
        questions=(
            Question("absence", "c1", ABOUT_C1),
            Question("absence", "e1.1", ABOUT_MAINS),
            Question("absence", "e1.2", ABOUT_REUSE),
        ),
    )
    return replace(base, parse=parse)


def mains_fact(**changed: object) -> dict[str, object]:
    """Covers the mains meter and gives condition c1 a fact."""
    return fact(
        **{"elements": ["e1.1"], "quote": "Mains water;900;m3", "document": "D1", **changed}
    )


def reuse_fact(**changed: object) -> dict[str, object]:
    return fact(
        **{"id": "f2", "elements": ["e1.2"], "document": "D3", "quote": "Water reused;310;m3"}
        | changed
    )


def jev_says(**by_text: float) -> Callable[[JevRequest], JevReply]:
    """The probability for every question about a state that holds the given word."""

    def respond(request: JevRequest) -> JevReply:
        likely = max((p for word, p in by_text.items() if word in request.state), default=0.0)
        return JevReply({name: likely for name in request.questions}, 10)

    return respond


class Absence:
    def __init__(
        self,
        tmp_path: Path,
        *,
        extracted: tuple[dict[str, object], ...] = (mains_fact(),),
        reread: object = None,
        scan: object = None,
        jev: Callable[[JevRequest], JevReply | Exception] | None = None,
        jev_key: bool = True,
        documents: tuple[Document, ...] = DOCUMENTS,
        years: tuple[int, ...] = (2022,),
        unread: tuple[str, ...] = (),
        cards: tuple[Card, ...] = CARDS,
        objectives: tuple[Objective, ...] = (),
        respond: Callable[[Request], object] | None = None,
        **settings: object,
    ) -> None:
        def usual(request: Request) -> object:
            version = request.prompt.version
            if version.startswith("evidence_candidates"):
                return {"suggestions": []}
            if version.startswith("absence_scan"):
                return {"answers": []} if scan is None else scan
            if "## Look again for" in request.input_text:
                return answer() if reread is None else reread
            names = re.findall(r"^(C\d+):", request.input_text, re.MULTILINE)
            return answer(*extracted, rejected=[{"candidate": n, "reason": "no"} for n in names])

        self.model = AnsweringModel(respond or usual)
        self.jev = FakeJev(jev or jev_says())
        configured = Settings(cache_dir=tmp_path, max_parallel_requests=1, **settings)  # type: ignore[arg-type]
        logger, self.log = capture_logger(f"absence-{tmp_path.name}")
        budget = Budget(configured, logger)
        client = model_client(configured, self.model, logger, budget=budget)
        second = jev_client(configured, self.jev if jev_key else None, logger, budget)
        file = ObjectivesFile(objectives or (water_objective(),), "", "", years, "code")
        self.evidence: Evidence = search_evidence(
            file, documents, cards, Perimeter(), unread, configured, client, second, logger
        )
        self.result = self.evidence.objectives[0]

    @property
    def rereads(self) -> list[str]:
        return [
            r.input_text
            for r in self.model.sent("evidence_extract")
            if "## Look again for" in r.input_text
        ]

    @property
    def scans(self) -> list[Request]:
        return self.model.sent("absence_scan")

    def item(self, target: str = "e1.2", year: int = 2022) -> AbsenceResult:
        [found] = [a for a in self.result.absence if (a.target, a.year) == (target, year)]
        return found

    def state(self, element: str = "e1.2") -> str:
        [found] = [c for c in self.result.coverage if c.element == element]
        return found.state


def warnings(log: LogCapture) -> list[str]:
    return [line for line in log.lines if line.startswith("warning:")]


def test_only_the_missing_element_is_asked_about(tmp_path: Path) -> None:
    run = Absence(tmp_path)

    assert {q for r in run.jev.requests for q in r.questions.values()} == {REUSE_2022}
    assert [(a.target, a.year) for a in run.result.absence] == [("e1.2", 2022)]


def test_nothing_missing_sends_nothing(tmp_path: Path) -> None:
    both = mains_fact(elements=["e1.1", "e1.2"])

    run = Absence(tmp_path, extracted=(both,))

    assert run.jev.requests == [] and run.scans == [] and run.rereads == []
    assert run.result.absence == ()


def test_each_year_and_each_condition_without_a_fact_is_asked_about(tmp_path: Path) -> None:
    run = Absence(tmp_path, years=(2021, 2022))

    asked = set(run.jev.requests[0].questions.values())
    assert asked == {
        ABOUT_C1.format(year=2021),
        ABOUT_MAINS.format(year=2021),
        ABOUT_REUSE.format(year=2021),
        REUSE_2022,
    }


def test_every_document_is_asked_once_with_all_questions(tmp_path: Path) -> None:
    run = Absence(tmp_path, extracted=())

    assert len(run.jev.requests) == 3
    assert all(len(r.questions) == 3 for r in run.jev.requests)
    assert any("Canteen menu" in r.state for r in run.jev.requests)  # another company's


def test_only_documents_at_the_threshold_are_read_again(tmp_path: Path) -> None:
    run = Absence(tmp_path, jev=jev_says(Mains=0.29, Canteen=0.30))

    [reread] = run.rereads
    assert "Canteen menu" in reread and "Mains water;900" not in reread
    assert "- e1.2 (reuse meter), 2022" in reread
    assert "C1: D2, whole document (for c1)" in reread


def test_a_fact_found_on_reading_again_covers_the_element(tmp_path: Path) -> None:
    run = Absence(tmp_path, jev=jev_says(reused=0.9), reread=answer(reuse_fact()))

    assert run.state() == "covered"
    assert [f.path for f in run.result.facts] == ["a_mains.csv", "c_reuse.csv"]
    assert run.item() == AbsenceResult("e1.2", 2022, "found", "jev")


def test_a_flag_without_a_find_is_absent(tmp_path: Path) -> None:
    run = Absence(tmp_path, jev=jev_says(reused=0.9))

    assert len(run.rereads) == 1
    assert run.item() == AbsenceResult("e1.2", 2022, "absent", "jev")


def test_an_invented_quote_found_on_reading_again_is_discarded(tmp_path: Path) -> None:
    run = Absence(
        tmp_path, jev=jev_says(reused=0.9), reread=answer(reuse_fact(quote="Water reused;999"))
    )

    assert run.item().state == "absent" and run.state() == "missing"
    assert [d.fact.quote for d in run.result.discarded] == ["Water reused;999"]


def test_an_element_with_only_the_companys_word_is_looked_for_again(tmp_path: Path) -> None:
    claim = rows("d_claim.csv", "We reuse water")
    claimed = reuse_fact(id="f3", document="D4", quote="We reuse water")
    cards = (*CARDS, Card("d_claim.csv", "ok", reliability="self_declared", company="own"))

    run = Absence(
        tmp_path,
        extracted=(mains_fact(), claimed),
        documents=(*DOCUMENTS, claim),
        cards=cards,
        jev=jev_says(reused=0.9),
        reread=answer(reuse_fact()),
    )

    assert REUSE_2022 in run.jev.requests[0].questions.values()
    assert run.item().state == "found" and run.state() == "covered"


def test_without_jev_the_main_model_scans_in_one_batch(tmp_path: Path) -> None:
    run = Absence(tmp_path, jev_key=False, scan={"answers": []})

    [scan] = run.scans
    assert all(text in scan.input_text for text in ("Mains water", "Canteen", "reused"))
    assert f"Q1: {REUSE_2022}" in scan.shared
    assert run.item() == AbsenceResult("e1.2", 2022, "absent", "model")
    assert sum("Jev is not available" in line for line in warnings(run.log)) == 1


def test_a_document_named_by_the_scan_is_read_again(tmp_path: Path) -> None:
    run = Absence(
        tmp_path,
        jev_key=False,
        scan={"answers": [{"question": "Q1", "documents": ["D3"]}]},
        reread=answer(reuse_fact()),
    )

    assert run.item() == AbsenceResult("e1.2", 2022, "found", "model")


def test_the_scan_takes_only_what_jev_could_not_check(tmp_path: Path) -> None:
    def failing(request: JevRequest) -> JevReply | Exception:
        if "Canteen" in request.state:
            return ModelError("request failed (HTTP 422)")
        return JevReply({name: 0.0 for name in request.questions}, 10)

    run = Absence(tmp_path, jev=failing)

    [scan] = run.scans
    assert "Canteen" in scan.input_text and "Mains water" not in scan.input_text
    assert run.item() == AbsenceResult("e1.2", 2022, "absent", "mixed")


def test_large_documents_are_scanned_in_several_batches(tmp_path: Path) -> None:
    long = rows("a_mains.csv", *["Mains water;900;m3"] + ["x" * 200] * 5)

    run = Absence(tmp_path, jev_key=False, documents=(long,), absence_batch_chars=500)

    assert len(run.scans) == 3
    assert all(len(r.input_text) <= 500 and "=== D1 ===" in r.input_text for r in run.scans)


def test_a_scan_that_names_an_unknown_document_does_not_pass(tmp_path: Path) -> None:
    run = Absence(
        tmp_path,
        jev_key=False,
        scan={"answers": [{"question": "Q1", "documents": ["D9"]}]},
    )

    assert len(run.scans) == 2  # the corrected retry
    assert run.item().state == "unconfirmed"


def test_a_failed_scan_leaves_the_element_unconfirmed(tmp_path: Path) -> None:
    run = Absence(
        tmp_path, jev_key=False, scan=None, absence_batch_chars=60_000, max_model_requests=2
    )

    assert run.item().state == "unconfirmed"
    assert "ESGCHECK_MAX_MODEL_REQUESTS" in run.item().cause


def test_a_refused_reading_again_leaves_the_element_unconfirmed(tmp_path: Path) -> None:
    # one suggestion, one extraction and three Jev requests use up the limit
    run = Absence(tmp_path, jev=jev_says(reused=0.9), max_model_requests=5)

    assert run.rereads == []
    assert run.item().state == "unconfirmed"
    assert "ESGCHECK_MAX_MODEL_REQUESTS" in run.item().cause


def test_a_flagged_document_too_large_to_read_again_is_unconfirmed(tmp_path: Path) -> None:
    run = Absence(tmp_path, jev=jev_says(reused=0.9), reread_max_input_chars=20)

    assert run.rereads == []
    assert run.item().state == "unconfirmed"
    assert "ESGCHECK_REREAD_MAX_INPUT_CHARS" in run.item().cause


def test_flagged_documents_over_the_limit_are_read_in_turns(tmp_path: Path) -> None:
    run = Absence(
        tmp_path,
        jev=jev_says(reused=0.9, Canteen=0.9, Mains=0.9),
        reread_max_input_chars=150,
    )

    assert len(run.rereads) == 3
    assert run.item().state == "absent"


def test_files_that_could_not_be_read_come_with_the_result(tmp_path: Path) -> None:
    run = Absence(tmp_path, unread=("notes.docx",))

    assert run.item().state == "absent" and run.evidence.unread == ("notes.docx",)


def test_unread_sources_are_files_and_scanned_pages() -> None:
    scan = Document(
        "scan.pdf",
        "0" * 64,
        "pdf",
        (Unit("page 1", "ok", "ocr"), Unit("page 2", "", "ocr", flags=frozenset({NOT_RECOGNIZED}))),
    )
    report = ExtractionReport((scan,), ("notes.docx",), (FileError("broken.xlsx", "bad zip"),))

    assert unread_sources(report) == ("broken.xlsx", "notes.docx", "scan.pdf, page 2")


def test_a_document_no_search_named_is_found_by_the_absence_check(tmp_path: Path) -> None:
    run = Absence(
        tmp_path,
        extracted=(),
        jev=jev_says(reused=0.9),
        reread=answer(reuse_fact()),
    )

    assert [f.path for f in run.result.facts] == ["c_reuse.csv"]
    assert run.state() == "covered"


def test_an_objective_without_extraction_is_not_checked(tmp_path: Path) -> None:
    def refused(request: Request) -> object:
        return ModelError("request failed (HTTP 413)")

    logger, _ = capture_logger("absence-unavailable")
    settings = Settings(cache_dir=tmp_path, max_parallel_requests=1)
    jev = FakeJev()
    evidence = search_evidence(
        ObjectivesFile((water_objective(),), "", "", (2022,), "code"),
        DOCUMENTS,
        CARDS,
        Perimeter(),
        (),
        settings,
        model_client(settings, AnsweringModel(refused), logger),
        jev_client(settings, jev, logger),
        logger,
    )

    [result] = evidence.objectives
    assert isinstance(result, ObjectiveEvidence)
    assert (result.status, result.absence, jev.requests) == ("unavailable", (), [])


def test_a_known_row_that_proves_one_more_element_covers_it(tmp_path: Path) -> None:
    for_the_mains = reuse_fact(id="f3", elements=["e1.1"])

    run = Absence(
        tmp_path,
        extracted=(mains_fact(), for_the_mains),
        jev=jev_says(reused=0.9),
        reread=answer(reuse_fact()),
    )

    assert run.state() == "covered" and run.item().state == "found"
    [kept] = [f for f in run.result.facts if f.path == "c_reuse.csv"]
    assert kept.elements == ("e1.1", "e1.2")


def test_a_row_read_again_as_the_asked_kind_of_document_counts(tmp_path: Path) -> None:
    mentioned = reuse_fact(id="f3", elements=[], matches_evidence=False)

    run = Absence(
        tmp_path,
        extracted=(mains_fact(), mentioned),
        jev=jev_says(reused=0.9),
        reread=answer(reuse_fact()),
    )

    assert run.state() == "covered"
    [kept] = [f for f in run.result.facts if f.path == "c_reuse.csv"]
    assert (kept.matches_evidence, kept.elements) == (True, ("e1.2",))


def test_the_same_row_quoted_longer_is_not_a_second_fact(tmp_path: Path) -> None:
    shorter = reuse_fact(id="f3", elements=["e1.1"], quote="Water reused;310")

    run = Absence(
        tmp_path,
        extracted=(mains_fact(), shorter),
        jev=jev_says(reused=0.9),
        reread=answer(reuse_fact()),
    )

    assert [f.path for f in run.result.facts] == ["a_mains.csv", "c_reuse.csv"]
    assert run.state() == "covered"


def test_a_candidate_used_on_reading_again_is_no_longer_unanswered(tmp_path: Path) -> None:
    keyworded = water_objective()
    assert keyworded.parse is not None
    [first] = keyworded.parse.conditions
    parse = replace(keyworded.parse, conditions=(replace(first, keywords={"en": ("reused",)}),))

    def passing_over(request: Request) -> object:
        if request.prompt.version.startswith("evidence_candidates"):
            return {"suggestions": []}
        if "## Look again for" in request.input_text:
            return answer(reuse_fact())
        return answer(mains_fact())

    run = Absence(
        tmp_path,
        objectives=(replace(keyworded, parse=parse),),
        jev=jev_says(reused=0.9),
        respond=passing_over,
    )

    assert run.state() == "covered"
    assert run.result.unanswered == ()


def test_each_objective_reads_again_only_what_was_flagged_for_it(tmp_path: Path) -> None:
    water = water_objective()
    assert water.parse is not None
    canteen_questions = tuple(
        Question("absence", q.target, "Canteen: " + q.text) for q in water.parse.questions
    )
    canteen = replace(water, number="8", parse=replace(water.parse, questions=canteen_questions))

    def respond(request: JevRequest) -> JevReply:
        def likely(question: str) -> float:
            wanted = "Canteen" if question.startswith("Canteen:") else "reused"
            return 0.9 if wanted in request.state else 0.0

        return JevReply({name: likely(q) for name, q in request.questions.items()}, 10)

    run = Absence(tmp_path, objectives=(water, canteen), jev=respond)

    assert len(run.jev.requests) == 3
    assert all(
        {q.startswith("Canteen:") for q in request.questions.values()} == {True, False}
        for request in run.jev.requests
    )
    by_objective = {text.split("## Objective ")[1].split("\n")[0]: text for text in run.rereads}
    assert "Water reused;310" in by_objective["7"] and "Canteen menu" not in by_objective["7"]
    assert "Canteen menu" in by_objective["8"] and "Water reused;310" not in by_objective["8"]


def test_the_scan_may_give_a_long_answer(tmp_path: Path) -> None:
    run = Absence(tmp_path, jev_key=False)

    [scan] = run.scans
    assert (scan.max_tokens, scan.long is not None) == (24000, True)


def test_a_longer_quote_that_says_the_opposite_stays_a_second_fact(tmp_path: Path) -> None:
    shorter = reuse_fact(id="f3", elements=["e1.1"], quote="Water reused;310")

    run = Absence(
        tmp_path,
        extracted=(mains_fact(), shorter),
        jev=jev_says(reused=0.9),
        reread=answer(reuse_fact(stance="contradicts")),
    )

    stances = [f.stance for f in run.result.facts if f.path == "c_reuse.csv"]
    assert stances == ["supports", "contradicts"]


def test_a_copy_adds_its_stance_estimate_and_date_to_a_neutral_fact(tmp_path: Path) -> None:
    sheet = rows("c_reuse.csv", "Water reused;310;m3;estimated;2022-03-01")
    neutral = reuse_fact(id="f3", elements=["e1.1"], stance="neutral", quote="Water reused;310")
    longer = reuse_fact(
        stance="contradicts",
        quote="Water reused;310;m3;estimated;2022-03-01",
        event_date="2022-03-01",
    )

    run = Absence(
        tmp_path,
        extracted=(mains_fact(), neutral),
        documents=(MAINS, OTHER, sheet),
        jev=jev_says(reused=0.9),
        reread=answer(longer),
    )

    [kept] = [f for f in run.result.facts if f.path == "c_reuse.csv"]
    assert (kept.stance, kept.estimate, kept.event_date) == ("contradicts", True, "2022-03-01")


def test_a_limit_reached_while_asking_jev_gives_one_warning(tmp_path: Path) -> None:
    # one suggestion, one extraction and one Jev request; the other documents are refused
    run = Absence(tmp_path, max_model_requests=3)

    [warning] = [line for line in warnings(run.log) if "ESGCHECK_MAX_MODEL_REQUESTS" in line]
    assert "no more model requests" in warning
    assert any("Jev is not available for 2 of 3 documents" in line for line in run.log.lines)
    assert run.item().state == "unconfirmed"
