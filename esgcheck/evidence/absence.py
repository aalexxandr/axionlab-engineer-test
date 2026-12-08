"""The absence check: before proof is called missing, every readable document is asked.

Jev answers for each document whether it says anything about each gap; the main model scans
what Jev could not check. Flagged documents are then read again in full, and what they give is
checked like any extraction fact.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from esgcheck.catalogue.card import Card
from esgcheck.documents import (
    NOT_RECOGNIZED,
    Document,
    ExtractionReport,
    pack,
    refused_by_limit,
    text_parts,
)
from esgcheck.evidence.answer import ANSWER_SCHEMA, Known, check_answer
from esgcheck.evidence.coverage import coverage
from esgcheck.evidence.facts import Checked, check_facts
from esgcheck.evidence.model import AbsenceResult, Candidate, Checker, ObjectiveEvidence
from esgcheck.evidence.request import extraction_text
from esgcheck.evidence.room import DataRoom, build_data_room
from esgcheck.evidence.search import merged, used
from esgcheck.jev.client import JevAnswer, JevClient
from esgcheck.log import log_cause, stage_logger
from esgcheck.model.client import LongAnswer, ModelClient, Unavailable
from esgcheck.model.prompts import load_prompt
from esgcheck.objectives.dates import questions_for
from esgcheck.objectives.model import ObjectivesFile, Parse
from esgcheck.perimeter.model import Perimeter
from esgcheck.settings import Settings

SCAN_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "documents": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["question", "documents"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["answers"],
    "additionalProperties": False,
}


def unread_sources(report: ExtractionReport) -> tuple[str, ...]:
    """The files and scanned pages that gave no text, so that no check could look at them."""
    files = [error.path for error in report.errors] + list(report.unsupported)
    pages = [
        f"{document.path}, {unit.address}"
        for document in report.documents
        for unit in document.units
        if NOT_RECOGNIZED in unit.flags
    ]
    return tuple(sorted(files) + sorted(pages))


@dataclass(frozen=True)
class _Gap:
    """One element or condition without what it needs, in one year."""

    target: str
    year: int
    question: str  # the absence question of the parse, with the year filled in
    label: str  # how a request to read again names it
    conditions: tuple[str, ...]  # the conditions it matters for


@dataclass(frozen=True)
class _Looked:
    """What looking through the documents gave, by document identifier."""

    flagged: dict[str, set[str]]  # question -> documents that say something about it
    checked_by: dict[str, str]  # document -> "jev" or "model"
    unchecked: dict[str, str]  # document -> why nobody checked it

    @property
    def checker(self) -> Checker:
        who = set(self.checked_by.values())
        if len(who) > 1:
            return "mixed"
        return "jev" if who == {"jev"} else "model" if who == {"model"} else ""


def _gaps(parse: Parse, years: Sequence[int], evidence: ObjectiveEvidence) -> list[_Gap]:
    """Every element without independent proof and every condition without any fact."""
    states = {(c.element, c.year): c.state for c in evidence.coverage}
    found = {(fact.condition, fact.year) for fact in evidence.facts}
    gaps: list[_Gap] = []
    for year in years:
        asked = {q.target: q.text for q in questions_for(parse, year) if q.kind == "absence"}
        for item in parse.evidence_items:
            users = tuple(c.id for c in parse.conditions if item.id in c.evidence_items)
            for element in item.elements:
                if states.get((element.id, year)) != "covered" and element.id in asked:
                    label = f"{element.id} ({element.text}), {year}"
                    wanted = users or tuple(c.id for c in parse.conditions)
                    gaps.append(_Gap(element.id, year, asked[element.id], label, wanted))
        for condition in parse.conditions:
            if (condition.id, year) not in found and condition.id in asked:
                label = f"{condition.id} ({condition.statement}), {year}"
                gaps.append(_Gap(condition.id, year, asked[condition.id], label, (condition.id,)))
    return gaps


def _closed(gap: _Gap, evidence: ObjectiveEvidence) -> bool:
    """Whether the element is now covered, or the condition now has a fact."""
    states = [c.state for c in evidence.coverage if (c.element, c.year) == (gap.target, gap.year)]
    if states:
        return states[0] == "covered"
    return any((f.condition, f.year) == (gap.target, gap.year) for f in evidence.facts)


def _blocks_in_turns(blocks: Sequence[tuple[str, str]], limit: int) -> list[list[tuple[str, str]]]:
    """(identifier, text) blocks, packed with a blank line between them."""
    return pack(blocks, lambda block: len(block[1]), limit, 2)


class _Absence:
    def __init__(
        self,
        file: ObjectivesFile,
        documents: Sequence[Document],
        cards: Sequence[Card],
        perimeter: Perimeter,
        settings: Settings,
        model: ModelClient,
        jev: JevClient,
        logger: logging.Logger,
    ) -> None:
        self.file = file
        self.cards = cards
        self.perimeter = perimeter
        self.settings = settings
        self.model = model
        self.jev = jev
        self.logger = logger
        self.room: DataRoom = build_data_room(
            documents, cards, file.counting_rules, file.definitions
        )

    def look(self, questions: Sequence[str]) -> _Looked:
        """Ask Jev about every document, and the main model about those Jev did not check."""
        looked = _Looked({question: set() for question in questions}, {}, {})
        keys = list(self.room.documents)
        answers = self.model.map_parallel(
            lambda key: self.jev.ask(self.room.documents[key], questions), keys
        )
        failed: dict[str, str] = {}
        for key, answer in zip(keys, answers, strict=True):
            if isinstance(answer, JevAnswer):
                looked.checked_by[key] = "jev"
                for question, probability in answer.probabilities.items():
                    if probability >= self.settings.jev_absence_threshold:
                        looked.flagged[question].add(key)
            else:
                failed[key] = answer.reason
        if failed:
            causes = "; ".join(sorted(set(failed.values())))
            # When only a run limit stopped Jev, the budget has already warned.
            ordinary = [cause for cause in failed.values() if not refused_by_limit(cause)]
            self.logger.log(
                logging.WARNING if ordinary else logging.INFO,
                "Jev is not available for %d of %d documents (%s): they go to the main model",
                len(failed),
                len(keys),
                causes,
            )
            self.scan(list(failed), questions, looked)
        return looked

    def scan(self, keys: Sequence[str], questions: Sequence[str], looked: _Looked) -> None:
        """The main model over the documents in batches, each batch with every question."""
        names = {f"Q{number}": question for number, question in enumerate(questions, start=1)}
        shared = "\n".join(["## Questions", *[f"{n}: {q}" for n, q in names.items()]])
        limit = self.settings.absence_batch_chars
        heading = max(len(f"=== {key} ===\n") for key in keys)
        blocks = [
            (key, f"=== {key} ===\n{part}")
            for key in keys
            for part in text_parts(self.room.documents[key], limit - heading)
        ]
        batches = _blocks_in_turns(blocks, limit)

        def check(value: object, given: set[str]) -> list[str]:
            entries = value.get("answers") if isinstance(value, dict) else None
            if not isinstance(entries, list):
                return ["`answers` must be a list"]
            problems = []
            for entry in entries:
                named = entry.get("documents") if isinstance(entry, dict) else None
                if not isinstance(named, list) or entry.get("question") not in names:
                    problems.append("each answer needs a known `question` and its `documents`")
                    continue
                problems += [f"unknown document `{name}`" for name in named if name not in given]
            return problems

        items = [
            (
                "\n\n".join(text for _, text in batch),
                lambda value, given={key for key, _ in batch}: check(value, given),
            )
            for batch in batches
        ]
        prompt = load_prompt(self.settings.absence_scan_prompt_version)
        long = LongAnswer.for_evidence(self.settings)  # one batch may name many documents
        results = self.model.ask_json_shared(prompt, shared, items, SCAN_SCHEMA, long=long)
        for batch, result in zip(batches, results, strict=True):
            if isinstance(result, Unavailable):
                looked.unchecked.update((key, result.reason) for key, _ in batch)
                continue
            value: Any = result.value
            for entry in value["answers"]:
                for key in entry["documents"]:
                    looked.flagged[names[entry["question"]]].add(key)
        for key in keys:
            if key not in looked.unchecked:
                looked.checked_by[key] = "model"

    def reread(
        self, number: str, parse: Parse, gaps: Sequence[_Gap], looked: _Looked
    ) -> tuple[list[Checked], dict[str, str]]:
        """Read the documents flagged for these gaps again; give the findings and, by
        document, why one was not read.
        """
        flagged = [
            key
            for key in self.room.documents
            if any(key in looked.flagged[g.question] for g in gaps)
        ]
        limit = self.settings.reread_max_input_chars
        unread = {
            key: "a flagged document is over ESGCHECK_REREAD_MAX_INPUT_CHARS"
            for key in flagged
            if len(self.room.blocks[key]) > limit
        }
        turns = _blocks_in_turns(
            [(key, self.room.blocks[key]) for key in flagged if key not in unread], limit
        )
        objective = next(o for o in self.file.objectives if o.number == number)
        prompt = load_prompt(self.settings.evidence_extract_prompt_version)
        long = LongAnswer.for_evidence(self.settings)
        found: list[Checked] = []
        for turn in turns:
            listed = []
            for position, (key, _) in enumerate(turn, start=1):
                wanted = [
                    c for g in gaps if key in looked.flagged[g.question] for c in g.conditions
                ]
                path = self.room.documents[key].path
                listed.append((f"C{position}", Candidate(path), tuple(dict.fromkeys(wanted))))
            task = extraction_text(
                objective,
                parse,
                self.file.data_years,
                self.perimeter,
                self.room,
                listed,
                look_for=[gap.label for gap in gaps],
            )
            text = "\n\n".join([self.room.preamble, *[block for _, block in turn], task])
            known = Known(
                conditions=frozenset(c.id for c in parse.conditions),
                elements=frozenset(e.id for item in parse.evidence_items for e in item.elements),
                years=frozenset(self.file.data_years),
                documents=frozenset(key for key, _ in turn),
                candidates=frozenset(name for name, _, _ in listed),
            )

            def check(value: object, known: Known = known) -> list[str]:
                return check_answer(value, known)

            [result] = self.model.ask_json_shared(
                prompt, "", [(text, check)], ANSWER_SCHEMA, long=long
            )
            if isinstance(result, Unavailable):
                unread.update((key, result.reason) for key, _ in turn)
                continue
            found.append(check_facts(result.value, self.room.documents, self.cards, self.settings))
        return found, unread

    def finish(
        self,
        evidence: ObjectiveEvidence,
        parse: Parse,
        gaps: Sequence[_Gap],
        looked: _Looked,
    ) -> ObjectiveEvidence:
        """The evidence with what reading again added, and the result for each gap."""
        found, unread = self.reread(evidence.number, parse, gaps, looked)
        checked = Checked(evidence.facts, evidence.discarded, evidence.contradictions)
        for later in found:
            checked = merged(checked, later)
        evidence = replace(
            evidence,
            facts=checked.facts,
            discarded=checked.discarded,
            contradictions=checked.contradictions,
            coverage=coverage(parse, self.file.data_years, checked.facts),
            unanswered=tuple(c for c in evidence.unanswered if not used(c, checked.facts)),
        )
        results = []
        for gap in gaps:
            causes = list(looked.unchecked.values())
            causes += [why for key, why in unread.items() if key in looked.flagged[gap.question]]
            if _closed(gap, evidence):
                result = AbsenceResult(gap.target, gap.year, "found", looked.checker)
            elif causes:
                cause = "; ".join(dict.fromkeys(causes))
                result = AbsenceResult(gap.target, gap.year, "unconfirmed", looked.checker, cause)
            else:
                result = AbsenceResult(gap.target, gap.year, "absent", looked.checker)
            results.append(result)
        unconfirmed = [r for r in results if r.state == "unconfirmed"]
        if unconfirmed:
            log_cause(
                stage_logger(self.logger, objective=evidence.number),
                unconfirmed[0].cause,
                "absence is not confirmed for %d gaps: %s",
                len(unconfirmed),
                unconfirmed[0].cause,
            )
        return replace(evidence, absence=tuple(results))


def check_absence(
    found: Sequence[ObjectiveEvidence],
    file: ObjectivesFile,
    documents: Sequence[Document],
    cards: Sequence[Card],
    perimeter: Perimeter,
    settings: Settings,
    model: ModelClient,
    jev: JevClient,
    logger: logging.Logger,
) -> tuple[ObjectiveEvidence, ...]:
    """The evidence of every objective after its gaps were looked for again; never raises."""
    absence = _Absence(file, documents, cards, perimeter, settings, model, jev, logger)
    parses = {o.number: o.parse for o in file.objectives if o.parse is not None}
    gaps = {
        position: _gaps(parses[evidence.number], file.data_years, evidence)
        for position, evidence in enumerate(found)
        if evidence.status == "extracted"
    }
    open_gaps = {position: wanted for position, wanted in gaps.items() if wanted}
    if not open_gaps:
        return tuple(found)
    # Every question of every objective goes at once: each document is then sent only once.
    questions = list(dict.fromkeys(g.question for wanted in open_gaps.values() for g in wanted))
    looked = absence.look(questions)

    def finish(position: int) -> ObjectiveEvidence:
        evidence = found[position]
        return absence.finish(evidence, parses[evidence.number], open_gaps[position], looked)

    finished = dict(zip(open_gaps, model.map_parallel(finish, list(open_gaps)), strict=True))
    return tuple(finished.get(position, evidence) for position, evidence in enumerate(found))
