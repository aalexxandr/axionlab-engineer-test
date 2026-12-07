"""The evidence search: candidates, one extraction per objective, checks and completeness."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from esgcheck.catalogue.card import Card
from esgcheck.documents import NO_KEY, Document
from esgcheck.evidence.answer import ANSWER_SCHEMA, Known, check_answer
from esgcheck.evidence.candidates import find_fragments
from esgcheck.evidence.coverage import coverage
from esgcheck.evidence.facts import Checked, check_facts
from esgcheck.evidence.model import (
    DATE_NOT_IN_SOURCE,
    Candidate,
    Contradiction,
    Fact,
    ObjectiveEvidence,
)
from esgcheck.evidence.request import Entry, extraction_text
from esgcheck.evidence.room import DataRoom, build_data_room
from esgcheck.evidence.suggest import suggest_documents
from esgcheck.log import log_cause, stage_logger
from esgcheck.model.client import (
    JsonCheck,
    JsonResult,
    LongAnswer,
    ModelClient,
    Unavailable,
)
from esgcheck.model.prompts import Prompt, load_prompt
from esgcheck.objectives.model import Objective, ObjectivesFile, Parse
from esgcheck.perimeter.model import Perimeter
from esgcheck.quotes import normalise
from esgcheck.settings import Settings


@dataclass(frozen=True)
class _Task:
    """One objective on its way through the search."""

    objective: Objective
    parse: Parse
    listed: tuple[Entry, ...]
    shared: str  # the data room, or the part of it that fits
    documents: frozenset[str]  # the identifiers of the documents in `shared`
    unsent: tuple[Candidate, ...] = ()  # candidates of documents that did not fit
    checked: Checked = field(default_factory=Checked)
    rejected: frozenset[str] = frozenset()


def _candidates(
    parse: Parse, *found: dict[str, tuple[Candidate, ...]]
) -> list[tuple[Candidate, tuple[str, ...]]]:
    """Every candidate once, with the conditions it was found for."""
    conditions: dict[Candidate, list[str]] = {}
    for condition in parse.conditions:
        for paths in found:
            for candidate in paths.get(condition.id, ()):
                conditions.setdefault(candidate, []).append(condition.id)
    return [(candidate, tuple(dict.fromkeys(ids))) for candidate, ids in conditions.items()]


def used(candidate: Candidate, facts: Sequence[Fact]) -> bool:
    return any(
        fact.path == candidate.path and candidate.address in ("", fact.address) for fact in facts
    )


def _passed_over(task: _Task) -> list[Entry]:
    return [
        (name, candidate, conditions)
        for name, candidate, conditions in task.listed
        if name not in task.rejected and not used(candidate, task.checked.facts)
    ]


def _key(fact: Fact) -> tuple[object, ...]:
    """What makes two facts of two answers the same one; the wording of a statement does not."""
    number = (fact.number.role, fact.number.readings) if fact.number else None
    return fact.condition, fact.year, fact.path, fact.address, fact.quote, number


def _same(first: Fact, second: Fact) -> bool:
    """One fact given twice: also when one answer quoted a longer part of the place."""
    if (_key(first)[:4], _key(first)[5]) != (_key(second)[:4], _key(second)[5]):
        return False
    if {first.stance, second.stance} == {"supports", "contradicts"}:
        return False  # one place can say both, and neither may swallow the other
    one, other = normalise(first.quote), normalise(second.quote)
    return one in other or other in one


def _joined(first: Fact, second: Fact) -> Fact:
    """The earlier fact with what the later copy adds to it.

    A copy that takes the document for the kind the evidence line asks for beats one that does
    not; between two alike, the evidence elements of both stand. A stance beats `neutral`, and
    a date or an estimate mark that either copy found stays.
    """
    elements = tuple(dict.fromkeys(first.elements + second.elements))
    match_reason = first.match_reason
    if first.matches_evidence != second.matches_evidence:
        better = first if first.matches_evidence else second
        elements, match_reason = better.elements, better.match_reason
    event_date = first.event_date or second.event_date
    marks = first.marks | second.marks
    return replace(
        first,
        elements=elements,
        matches_evidence=first.matches_evidence or second.matches_evidence,
        match_reason=match_reason,
        stance=second.stance if first.stance == "neutral" else first.stance,
        estimate=first.estimate or second.estimate,
        event_date=event_date,
        marks=marks - {DATE_NOT_IN_SOURCE} if event_date else marks,
    )


def merged(first: Checked, second: Checked) -> Checked:
    """The findings of a later answer added to those of an earlier one, without repeats.

    To name an earlier fact in a contradiction a later answer has to give it again, so its
    contradictions are pointed at the facts that are kept.
    """
    facts = list(first.facts)
    now: list[int] = []  # for each later fact, where it is kept
    for fact in second.facts:
        place = next((at for at, kept in enumerate(facts) if _same(kept, fact)), None)
        if place is None:
            place = len(facts)
            facts.append(fact)
        else:
            facts[place] = _joined(facts[place], fact)
        now.append(place)

    def kept_as(fact: Fact) -> Fact:
        """The kept fact for one of an earlier or the later answer."""
        if fact in second.facts:
            return facts[now[second.facts.index(fact)]]
        return facts[first.facts.index(fact)]

    contradictions: list[Contradiction] = []
    joined: list[set[Fact]] = []
    for item in (*first.contradictions, *second.contradictions):
        members = tuple(dict.fromkeys(kept_as(fact) for fact in item.facts))
        if len(members) > 1 and set(members) not in joined:
            contradictions.append(Contradiction(members, item.description))
            joined.append(set(members))
    seen = {(_key(gone.fact), gone.reason) for gone in first.discarded}
    discarded = [g for g in second.discarded if (_key(g.fact), g.reason) not in seen]
    return Checked(tuple(facts), (*first.discarded, *discarded), tuple(contradictions))


class _Search:
    def __init__(
        self,
        file: ObjectivesFile,
        documents: Sequence[Document],
        cards: Sequence[Card],
        perimeter: Perimeter,
        settings: Settings,
        model: ModelClient,
        logger: logging.Logger,
    ) -> None:
        self.years = file.data_years
        self.documents = documents
        self.cards = cards
        self.perimeter = perimeter
        self.settings = settings
        self.model = model
        self.logger = logger
        self.room: DataRoom = build_data_room(
            documents, cards, file.counting_rules, file.definitions
        )
        self.whole = len(self.room.text) <= settings.evidence_max_dataroom_chars
        self.extract: Prompt = load_prompt(settings.evidence_extract_prompt_version)

    def prepare(self, objective: Objective) -> _Task:
        """The candidates of an objective and the part of the data room its request holds."""
        assert objective.parse is not None
        readable = list(self.room.documents.values())
        fragments = find_fragments(objective, readable, self.settings.candidate_cap)
        prompt = load_prompt(self.settings.evidence_candidates_prompt_version)
        suggested = suggest_documents(
            objective, self.room, self.cards, prompt, self.model, self.logger
        )
        found = _candidates(objective.parse, fragments, suggested)
        numbered = [(f"C{n}", c, ids) for n, (c, ids) in enumerate(found, start=1)]
        if self.whole:
            shared, sent = self.room.text, tuple(self.room.documents)
        else:
            wanted = [self.room.identifier(candidate.path) for _, candidate, _ in numbered]
            shared, sent = self.room.part(
                [key for key in wanted if key], self.settings.evidence_max_dataroom_chars
            )
        paths = {self.room.documents[key].path for key in sent}
        return _Task(
            objective,
            objective.parse,
            tuple(entry for entry in numbered if entry[1].path in paths),
            shared,
            frozenset(sent),
            tuple(candidate for _, candidate, _ in numbered if candidate.path not in paths),
        )

    def _known(self, task: _Task, names: Sequence[str]) -> Known:
        return Known(
            conditions=frozenset(c.id for c in task.parse.conditions),
            elements=frozenset(e.id for item in task.parse.evidence_items for e in item.elements),
            years=frozenset(self.years),
            documents=task.documents,
            candidates=frozenset(names),
        )

    def _request(self, task: _Task, follow_up: bool) -> tuple[str, JsonCheck]:
        listed = _passed_over(task) if follow_up else list(task.listed)
        text = extraction_text(
            task.objective,
            task.parse,
            self.years,
            self.perimeter,
            self.room,
            listed,
            follow_up=follow_up,
        )
        known = self._known(task, [name for name, _, _ in listed])
        return text, lambda value: check_answer(value, known)

    def ask(self, tasks: Sequence[_Task], *, follow_up: bool = False) -> list[JsonResult]:
        """One extraction request for each task, in the order of `tasks`.

        Tasks over the same part of the data room go together, so that the first of them is
        answered before the others read the provider's cache. When the data room fits, that is
        all of them.
        """
        long = LongAnswer.for_evidence(self.settings)
        groups: dict[str, list[int]] = {}
        for position, task in enumerate(tasks):
            groups.setdefault(task.shared, []).append(position)

        def group(entry: tuple[str, list[int]]) -> list[JsonResult]:
            shared, positions = entry
            items = [self._request(tasks[position], follow_up) for position in positions]
            return self.model.ask_json_shared(self.extract, shared, items, ANSWER_SCHEMA, long=long)

        entries = list(groups.items())
        # A group already sends its requests in parallel: running groups of more than one
        # side by side would open more requests at once than allowed.
        if all(len(positions) == 1 for positions in groups.values()):
            answered = self.model.map_parallel(group, entries)
        else:
            answered = [group(entry) for entry in entries]
        results = {
            position: result
            for positions, given in zip(groups.values(), answered, strict=True)
            for position, result in zip(positions, given, strict=True)
        }
        return [results[position] for position in range(len(tasks))]

    def read(self, task: _Task, value: object) -> tuple[Checked, frozenset[str]]:
        checked = check_facts(value, self.room.documents, self.cards, self.settings)
        assert isinstance(value, dict)  # `check_answer` passed it
        return checked, frozenset(entry["candidate"] for entry in value["rejected"])

    def evidence(self, task: _Task) -> ObjectiveEvidence:
        facts = task.checked.facts
        left = [candidate for _, candidate, _ in _passed_over(task)]
        return ObjectiveEvidence(
            task.objective.number,
            "extracted",
            facts=facts,
            discarded=task.checked.discarded,
            contradictions=task.checked.contradictions,
            coverage=coverage(task.parse, self.years, facts),
            unanswered=(*left, *task.unsent),
        )

    def unavailable(self, objective: Objective, cause: str) -> ObjectiveEvidence:
        if cause != NO_KEY:  # said once for the whole search
            log_cause(
                stage_logger(self.logger, objective=objective.number),
                cause,
                "no evidence: %s",
                cause,
            )
        return ObjectiveEvidence(objective.number, "unavailable", cause)

    def run(self, objectives: Sequence[Objective]) -> tuple[ObjectiveEvidence, ...]:
        results: dict[int, ObjectiveEvidence] = {}
        parsed = []
        for position, objective in enumerate(objectives):
            if objective.parse is None:
                results[position] = self.unavailable(objective, objective.cause or "not parsed")
            else:
                parsed.append((position, objective))
        tasks = self.model.map_parallel(lambda pair: self.prepare(pair[1]), parsed)
        answered: dict[int, _Task] = {}
        for (position, objective), task, result in zip(parsed, tasks, self.ask(tasks), strict=True):
            if isinstance(result, Unavailable):
                results[position] = self.unavailable(objective, result.reason)
                continue
            checked, rejected = self.read(task, result.value)
            answered[position] = replace(task, checked=checked, rejected=rejected)
        self._follow_up(answered)
        results.update((position, self.evidence(task)) for position, task in answered.items())
        return tuple(results[position] for position in sorted(results))

    def _follow_up(self, answered: dict[int, _Task]) -> None:
        """Ask once more about the candidates an answer passed over."""
        waiting = [position for position, task in answered.items() if _passed_over(task)]
        results = self.ask([answered[position] for position in waiting], follow_up=True)
        for position, result in zip(waiting, results, strict=True):
            task = answered[position]
            if isinstance(result, Unavailable):
                log_cause(
                    stage_logger(self.logger, objective=task.objective.number),
                    result.reason,
                    "candidates left unanswered: %s",
                    result.reason,
                )
                continue
            checked, rejected = self.read(task, result.value)
            answered[position] = replace(
                task,
                checked=merged(task.checked, checked),
                rejected=task.rejected | rejected,
            )


def find_evidence(
    file: ObjectivesFile,
    documents: Sequence[Document],
    cards: Sequence[Card],
    perimeter: Perimeter,
    settings: Settings,
    model: ModelClient,
    logger: logging.Logger,
) -> tuple[ObjectiveEvidence, ...]:
    """The evidence of every objective, in the order of the file; never raises."""
    search = _Search(file, documents, cards, perimeter, settings, model, logger)
    if not model.has_key:
        logger.warning("no evidence is searched for: %s", NO_KEY)
    if not search.whole:
        logger.warning(
            "the data room has %d characters, over evidence_max_dataroom_chars (%d): each "
            "request holds only the documents among its candidates",
            len(search.room.text),
            settings.evidence_max_dataroom_chars,
        )
    return search.run(file.objectives)
