"""The evidence search over a synthetic data room, with a model that answers from the request."""

import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from evidence_fakes import QUOTE, AnsweringModel, answer, condition, fact, objective, rows
from fakes import LogCapture, capture_logger, model_client

from esgcheck.catalogue.card import Card, Section
from esgcheck.documents import Document
from esgcheck.evidence.model import Candidate, ObjectiveEvidence
from esgcheck.evidence.search import find_evidence
from esgcheck.model.client import ModelError, Request
from esgcheck.objectives.model import (
    Deadline,
    Norm,
    NumericSpec,
    Objective,
    ObjectivesFile,
)
from esgcheck.perimeter.model import ControlledEntity, DeclaredStatement, Perimeter
from esgcheck.settings import Settings

WATER = rows("a_water.csv", "Water reused;310;m3", "Water used;900;m3")
WASTE = rows("b_waste.csv", "Waste sorted;40;t")
CARDS = (
    Card("a_water.csv", "ok", reliability="primary_record", company="own", summary="water"),
    Card("b_waste.csv", "ok", reliability="third_party", company="other", summary="waste"),
)
SEVEN = objective(replace(condition("c1", "reused"), statement="water is used again"))
TWO = objective(
    replace(condition("c1", "sorted"), statement="waste is sorted"),
    text="### 2. Sorting",
    number="2",
)
NOTHING: dict[str, object] = {"suggestions": []}


def suggestions(request: Request) -> bool:
    return request.prompt.version.startswith("evidence_candidates")


def rejecting(request: Request) -> dict[str, object]:
    """No facts, and every candidate of the request rejected."""
    return answer(
        rejected=[{"candidate": name, "reason": "not it"} for name in candidate_ids(request)]
    )


def candidate_ids(request: Request) -> list[str]:
    lines = request.input_text.partition("## Candidates\n")[2].splitlines()
    return [line.split(":")[0] for line in lines if line.startswith("C")]


def default(request: Request) -> object:
    return NOTHING if suggestions(request) else rejecting(request)


class Run:
    def __init__(
        self,
        tmp_path: Path,
        respond: Callable[[Request], object] = default,
        objectives: tuple[Objective, ...] = (SEVEN,),
        documents: tuple[Document, ...] = (WATER, WASTE),
        key: bool = True,
        years: tuple[int, ...] = (2022,),
        perimeter: Perimeter | None = None,
        cards: tuple[Card, ...] = CARDS,
        parallel: int = 1,
        **settings: object,
    ) -> None:
        self.model = AnsweringModel(respond)
        configured = Settings(cache_dir=tmp_path, max_parallel_requests=parallel, **settings)  # type: ignore[arg-type]
        logger, self.log = capture_logger(f"search-{tmp_path.name}")
        client = model_client(configured, self.model if key else None, logger)
        file = ObjectivesFile(objectives, "Count calendar years.", "", years, "code")
        found = find_evidence(
            file, documents, cards, perimeter or Perimeter(), configured, client, logger
        )
        self.found: dict[str, ObjectiveEvidence] = {item.number: item for item in found}

    @property
    def extractions(self) -> list[Request]:
        return self.model.sent("evidence_extract")


def warnings(log: LogCapture) -> list[str]:
    return [line for line in log.lines if line.startswith("warning:")]


def test_each_objective_gets_one_request_over_the_same_data_room(tmp_path: Path) -> None:
    run = Run(tmp_path, objectives=(TWO, SEVEN))

    two, seven = run.extractions
    assert two.shared == seven.shared
    assert "Water reused;310;m3" in two.shared and "Waste sorted;40;t" in two.shared
    assert "company: other" in two.shared and "Count calendar years." in two.shared
    assert "## Objective 7" in seven.input_text and "## Objective 2" not in seven.input_text
    assert "water is used again" not in two.input_text and "waste is sorted" in two.input_text
    assert (seven.max_tokens, seven.long is not None) == (24000, True)


def test_the_request_names_the_years_and_the_candidates(tmp_path: Path) -> None:
    run = Run(tmp_path)

    [request] = run.extractions
    assert "2022: reading date 2022-12-31" in request.input_text
    assert "C1: D1, row 1 (for c1)" in request.input_text


def test_a_recorded_fact_ends_up_on_its_row(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        return NOTHING if suggestions(request) else answer(fact())

    run = Run(tmp_path, respond)

    [kept] = run.found["7"].facts
    assert (kept.path, kept.address) == ("a_water.csv", "row 1")
    assert run.found["7"].status == "extracted"
    assert [(c.element, c.year, c.state) for c in run.found["7"].coverage] == [
        ("e1.1", 2022, "covered")
    ]
    assert len(run.extractions) == 1  # the only candidate is used


def test_a_fact_for_an_unknown_condition_twice_leaves_no_evidence(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        return NOTHING if suggestions(request) else answer(fact(condition="c9"))

    run = Run(tmp_path, respond)

    result = run.found["7"]
    assert (result.status, result.coverage, result.facts) == ("unavailable", (), ())
    assert result.cause == "the model answer did not pass the check"
    assert len(run.extractions) == 2  # the one corrected retry
    assert any("objective=7" in line and "no evidence" in line for line in warnings(run.log))


def test_a_failed_objective_does_not_stop_the_others(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        if "## Objective 2" in request.input_text:
            return ModelError("request failed (HTTP 400)")
        return answer(fact())

    run = Run(tmp_path, respond, objectives=(TWO, SEVEN))

    assert run.found["2"].status == "unavailable" and "400" in run.found["2"].cause
    assert len(run.found["7"].facts) == 1


def test_a_refused_schema_is_sent_as_text_instead(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        if request.structured:
            return ModelError("request failed (HTTP 400)")
        return answer(fact())

    run = Run(tmp_path, respond, objectives=(SEVEN, TWO))

    assert [r.structured for r in run.extractions][:3] == [True, False, False]
    assert len(run.found["7"].facts) == 1
    assert any("as text" in line for line in warnings(run.log))


def test_without_a_key_nothing_is_sent_and_every_objective_is_unavailable(tmp_path: Path) -> None:
    run = Run(tmp_path, objectives=(TWO, SEVEN), key=False)

    assert run.model.requests == []
    assert [item.status for item in run.found.values()] == ["unavailable", "unavailable"]
    assert len(warnings(run.log)) == 1


def test_an_objective_that_was_not_parsed_is_unavailable(tmp_path: Path) -> None:
    unparsed = Objective("3", "Energy", "### 3. Energy", cause="the answer did not pass")

    run = Run(tmp_path, objectives=(unparsed,))

    assert (run.found["3"].status, run.found["3"].cause) == (
        "unavailable",
        "the answer did not pass",
    )
    assert run.model.requests == []


def test_a_data_room_over_the_limit_sends_only_candidate_documents(tmp_path: Path) -> None:
    water = rows("a_water.csv", "Water reused;310;m3 " + "x" * 600)
    waste = rows("b_waste.csv", "Waste sorted;40;t " + "y" * 4000)

    run = Run(tmp_path, documents=(water, waste), evidence_max_dataroom_chars=1000)

    [request] = run.extractions
    assert "a_water.csv" in request.shared and "b_waste.csv" not in request.shared
    assert len(request.shared) <= 1000
    assert any("evidence_max_dataroom_chars" in line for line in warnings(run.log))


def two_rows(*texts: str) -> Document:
    return rows("a_water.csv", *texts)


TWO_CANDIDATES = two_rows("Water reused;310;m3", "Water reused twice;5;m3")


def using_the_first(request: Request) -> object:
    return NOTHING if suggestions(request) else answer(fact())


def test_a_candidate_passed_over_is_asked_about_once_more(tmp_path: Path) -> None:
    run = Run(tmp_path, using_the_first, documents=(TWO_CANDIDATES,))

    first, follow_up = run.extractions
    assert candidate_ids(first) == ["C1", "C2"]
    assert candidate_ids(follow_up) == ["C2"]
    assert follow_up.shared == first.shared
    assert len(run.found["7"].facts) == 1  # the same fact again counts once


def test_a_rejected_candidate_is_not_asked_about_again(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        return answer(fact(), rejected=[{"candidate": "C2", "reason": "about waste"}])

    run = Run(tmp_path, respond, documents=(TWO_CANDIDATES,))

    assert len(run.extractions) == 1
    assert run.found["7"].unanswered == ()


def test_a_candidate_still_passed_over_is_recorded(tmp_path: Path) -> None:
    run = Run(tmp_path, using_the_first, documents=(TWO_CANDIDATES,))

    assert len(run.extractions) == 2
    assert run.found["7"].unanswered == (Candidate("a_water.csv", "row 2"),)


def test_facts_of_the_follow_up_are_added(tmp_path: Path) -> None:
    second = fact(address="row 2", quote="Water reused twice;5;m3")

    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        return answer(second if "## Answer only about" in request.input_text else fact())

    run = Run(tmp_path, respond, documents=(TWO_CANDIDATES,))

    assert [kept.address for kept in run.found["7"].facts] == ["row 1", "row 2"]
    assert run.found["7"].unanswered == ()


def test_a_failed_follow_up_keeps_the_first_facts(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        if "## Answer only about" in request.input_text:
            return ModelError("request failed (HTTP 400)")
        return answer(fact())

    run = Run(tmp_path, respond, documents=(TWO_CANDIDATES,))

    assert run.found["7"].status == "extracted" and len(run.found["7"].facts) == 1
    assert run.found["7"].unanswered == (Candidate("a_water.csv", "row 2"),)


@pytest.mark.parametrize(
    ("named", "taken"), [(["D2"], ["D2, whole document"]), (["D9", "D1"], ["D1, whole document"])]
)
def test_documents_suggested_from_the_catalogue_become_candidates(
    tmp_path: Path, named: list[str], taken: list[str]
) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return {"suggestions": [{"target": "c1", "documents": named}]}
        return rejecting(request)

    run = Run(tmp_path, respond)

    [request] = run.model.sent("evidence_candidates")
    assert "D1 | a_water.csv" in request.input_text and "water" in request.input_text
    [extraction] = run.extractions
    whole = [
        line.split(": ", 1)[1].split(" (")[0]
        for line in extraction.input_text.splitlines()
        if "whole document" in line
    ]
    assert whole == taken


def test_a_suggestion_for_an_evidence_item_goes_to_its_conditions(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return {"suggestions": [{"target": "e1", "documents": ["D2"]}]}
        return rejecting(request)

    run = Run(tmp_path, respond)

    assert "D2, whole document (for c1)" in run.extractions[0].input_text


def test_a_document_candidate_is_used_by_a_fact_from_any_of_its_places(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return {"suggestions": [{"target": "c1", "documents": ["D1"]}]}
        return answer(fact())

    run = Run(tmp_path, respond)

    assert len(run.extractions) == 1


def test_a_failed_suggestion_keeps_the_other_candidates(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return ModelError("request failed (HTTP 400)")
        return rejecting(request)

    run = Run(tmp_path, respond)

    assert "C1: D1, row 1 (for c1)" in run.extractions[0].input_text
    assert any("objective=7" in line and "catalogue" in line for line in warnings(run.log))


def test_a_refused_schema_is_sent_as_text_when_the_room_is_over_the_limit(tmp_path: Path) -> None:
    water = rows("a_water.csv", "Water reused;310;m3 " + "x" * 600)
    waste = rows("b_waste.csv", "Waste sorted;40;t " + "y" * 4000)

    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        if request.structured:
            return ModelError("request failed (HTTP 400)")
        return answer(fact())

    run = Run(tmp_path, respond, documents=(water, waste), evidence_max_dataroom_chars=1000)

    assert len(run.found["7"].facts) == 1


def test_the_schema_is_not_offered_again_once_it_was_refused(tmp_path: Path) -> None:
    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        if request.structured:
            return ModelError("request failed (HTTP 400)")
        return answer(fact())

    run = Run(tmp_path, respond, documents=(TWO_CANDIDATES,))

    assert [r.structured for r in run.extractions] == [True, False, False]  # the last: follow-up
    assert sum("as text" in line for line in warnings(run.log)) == 1


def test_a_contradiction_of_the_follow_up_joins_the_facts_that_are_kept(tmp_path: Path) -> None:
    restated = fact(id="f1", statement="said in other words")
    other = fact(id="f2", address="row 2", quote="Water reused twice;5;m3")
    invented = fact(id="f3", quote="invented")

    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        if "## Answer only about" not in request.input_text:
            return answer(fact(), invented)
        return answer(
            restated,
            other,
            invented,
            contradictions=[{"facts": ["f1", "f2"], "description": "two figures"}],
        )

    run = Run(tmp_path, respond, documents=(TWO_CANDIDATES,))

    result = run.found["7"]
    assert [kept.statement for kept in result.facts][0] == "310 m3 of water was reused"
    [contradiction] = result.contradictions
    assert contradiction.facts == result.facts
    assert len(result.discarded) == 1


def test_two_figures_of_one_row_are_two_facts(tmp_path: Path) -> None:
    def figure(value: str, role: str) -> dict[str, object]:
        return {"value": value, "unit": "m3", "role": role, "base": None, "base_reason": None}

    sheet = two_rows("Reused;310;of;900", "Water reused twice;5;m3")
    first = fact(quote="Reused;310;of;900", number=figure("310", "numerator"))
    second = fact(quote="Reused;310;of;900", number=figure("900", "denominator"))

    def respond(request: Request) -> object:
        if suggestions(request):
            return NOTHING
        return answer(second if "## Answer only about" in request.input_text else first)

    run = Run(tmp_path, respond, documents=(sheet,))

    assert [kept.number.value for kept in run.found["7"].facts if kept.number] == [310, 900]


def test_the_request_holds_the_rule_the_dates_and_who_counts(tmp_path: Path) -> None:
    share = replace(
        condition("c1", "reused"),
        kind="numeric",
        numeric=NumericSpec(
            "share of water reused",
            "share",
            ">=",
            Decimal("0.5"),
            "half",
            "of the water used",
            "reused water",
            "all water used",
        ),
        deadline=Deadline(3, 31, 1, QUOTE),
        definitions=("Reused water: water used twice",),
        external_norms=(Norm("ISO 14046", "the water footprint"),),
    )
    site = ControlledEntity("Dorrel", "site", "Brimlow NV", date(2022, 3, 1), None, ())
    declared = DeclaredStatement("Dorrel", (2021,), "excluded", "report.pdf", "page 2", "q")

    run = Run(
        tmp_path,
        objectives=(objective(share),),
        years=(2021, 2022),
        perimeter=Perimeter((site,), (declared,)),
    )

    lines = run.extractions[0].input_text.splitlines()
    for expected in (
        "c1 (numeric): the statement",
        "  share of water reused (share) >= half (unit: of the water used); "
        "numerator: reused water; denominator: all water used",
        "  definition: Reused water: water used twice",
        "  external norm: ISO 14046 (the water footprint)",
        "e1: meter report",
        "  e1.1: reuse meter",
        "2021: reading date 2021-12-31; period 2021-01-01 to 2021-12-31; "
        "deadline of c1: 2022-03-31",
        "- Dorrel (site, of Brimlow NV): 2021 not under control; 2022 from 2022-03-01 to "
        "2022-12-31",
        "- declared in report.pdf: Dorrel excluded in 2021",
    ):
        assert expected in lines


def test_the_suggestion_request_holds_the_topics_and_sections(tmp_path: Path) -> None:
    card = Card(
        "a_water.csv",
        "ok",
        topics=("water", "meters"),
        sections=(Section("Reuse", "row 1"),),
    )

    run = Run(tmp_path, cards=(card,))

    lines = run.model.sent("evidence_candidates")[0].input_text.splitlines()
    assert "D1 | a_water.csv | csv | company: unknown | reliability: unknown" in lines
    assert "  topics: water, meters" in lines
    assert "  sections: Reuse (row 1)" in lines


def test_over_the_limit_no_more_requests_are_open_than_allowed(tmp_path: Path) -> None:
    water = rows("a_water.csv", "Water reused;310;m3 " + "x" * 600)
    waste = rows("b_waste.csv", "Waste sorted;40;t " + "y" * 600)
    objectives = tuple(
        objective(condition("c1", word), text=f"### {number}. {word}", number=str(number))
        for number, word in enumerate(["reused"] * 3 + ["sorted"] * 3, start=1)
    )
    lock = threading.Lock()
    open_now: list[int] = [0]
    peak: list[int] = [0]

    def respond(request: Request) -> object:
        with lock:
            open_now[0] += 1
            peak[0] = max(peak[0], open_now[0])
        time.sleep(0.05)
        with lock:
            open_now[0] -= 1
        return default(request)

    run = Run(
        tmp_path,
        respond,
        objectives=objectives,
        documents=(water, waste),
        parallel=2,
        evidence_max_dataroom_chars=900,
    )

    assert len({request.shared for request in run.extractions}) == 2
    assert peak[0] == 2
