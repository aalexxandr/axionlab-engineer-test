"""The model's parse of one objective: the check by code, and the typed parse built from it."""

import math
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from string import Formatter
from typing import Any

from esgcheck.objectives.model import (
    Condition,
    Deadline,
    Element,
    EvidenceItem,
    Logic,
    Norm,
    NumericSpec,
    Parse,
    Question,
    Quote,
    ReadingRule,
    ReferenceCode,
    SpecialCase,
)
from esgcheck.objectives.schema import parse_schema, shape_problems
from esgcheck.quotes import normalise, quote_in_markdown, without_emphasis
from esgcheck.values import find_values

PLACEHOLDERS = ("year", "reading_date")  # the only ones a Jev question may hold
_MAX_YEAR_OFFSET = 2
_REFERENCE_CODE = re.compile(r"[A-Za-z0-9]+(\.[A-Za-z0-9]+)*", re.ASCII)
_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_NUMBER_WORDS = {word: str(number) for number, word in enumerate(_WORDS)}
_SCALES = {"thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}


@dataclass(frozen=True)
class Sources:
    """The texts a parse of one objective may quote, and the number it was asked about."""

    number: str
    objective: str
    counting_rules: str
    definitions: str


def check_answer(
    value: object, sources: Sources, languages: Sequence[str], max_question_chars: int
) -> list[str]:
    """Why the answer cannot be used (empty when it can). The list goes back to the model."""
    problems = shape_problems(value, parse_schema(languages))
    if problems:  # the checks below rely on the types
        return problems
    answer: Any = value
    return [
        *_head_problems(answer, sources),
        *_quote_problems(answer, sources),
        *_day_problems(answer),
        *_numeric_problems(answer["conditions"]),
        *_condition_problems(answer, sources),
        *_id_problems(answer),
        *_logic_problems(answer),
        *_evidence_problems(answer["evidence"]["items"]),
        *_question_coverage_problems(answer),
        *_question_problems(answer, max_question_chars),
        *_keyword_problems(answer["conditions"], languages),
        *_reference_problems(answer),
        *_special_case_problems(answer),
    ]


def _plain_number(number: str) -> str:
    return number.strip().rstrip(".)")


def _head_problems(answer: dict[str, Any], sources: Sources) -> Iterator[str]:
    if _plain_number(answer["number"]) != _plain_number(sources.number):
        yield f"the number must be {sources.number}, the objective that was asked about"
    if not answer["title"].strip():
        yield "`title` is empty"
    if not answer["conditions"]:
        yield "there is no condition"


def _quoted(answer: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every element of the answer that carries a quote, with its name."""
    yield "reading", answer["reading"]
    for condition in answer["conditions"]:
        yield f"condition {condition['id']}", condition
        if condition["deadline"] is not None:
            yield f"condition {condition['id']} deadline", condition["deadline"]
    yield "evidence", answer["evidence"]
    for item in answer["reference_codes"]:
        yield f"reference code {item['code']}", item
    for position, item in enumerate(answer["special_cases"], start=1):
        yield f"special case {position}", item


def _quote_problems(answer: dict[str, Any], sources: Sources) -> Iterator[str]:
    for where, item in _quoted(answer):
        source = item["source"]
        if not quote_in_markdown(item["quote"], getattr(sources, source)):
            yield f"{where}: the quote `{item['quote']}` is not found in {source}"


def _written_values(written: str) -> set[str]:
    """What the written form of a threshold can mean; empty when it is not one number."""
    number, factor = normalise(without_emphasis(written)), 1
    for word, value in _SCALES.items():
        if number.endswith(f" {word}"):
            number, factor = number.removesuffix(f" {word}"), value
    if number in _NUMBER_WORDS:
        readings = [_NUMBER_WORDS[number]]
    else:
        values = find_values(number)
        if len(values) != 1 or values[0].kind == "date":
            return set()
        readings = [reading.removesuffix("%") for reading in values[0].readings]
    return {_plain_decimal(Decimal(reading) * factor) for reading in readings}


def _plain_decimal(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _is_written_in(written: str, quoted: str) -> bool:
    """True when the quote holds the written threshold as a whole number, not a part of one."""
    # a percent sign is not part of the value: `30` is written in `30%`
    wanted = normalise(without_emphasis(written).replace("%", ""))
    end = r"(?![.,]?\d)(?! \d{3}(?!\d))" + rf"(?! (?:{'|'.join(_SCALES)})s?\b)"
    if not wanted[-1:].isdigit():  # a word ends where it ends: `one` is not in `ones`
        end += r"(?!\w)"
    pattern = rf"(?<![\w.,-]){re.escape(wanted)}{end}"
    return bool(re.search(pattern, normalise(without_emphasis(quoted))))


def _threshold_problem(numeric: dict[str, Any], quoted: str) -> str:
    threshold, written = numeric["threshold"], numeric["threshold_text"]
    if not isinstance(threshold, int) and not math.isfinite(threshold):
        return "the threshold must be a finite number"
    values = _written_values(written)
    if not values:
        return f"the written threshold `{written}` is not a number"
    if not _is_written_in(written, quoted):
        return f"the written threshold `{written}` is not in the quote of the condition"
    if _plain_decimal(Decimal(str(threshold))) not in values:
        return f"the written threshold `{written}` is not {threshold}"
    return ""


def _numeric_problems(conditions: list[dict[str, Any]]) -> Iterator[str]:
    for condition in conditions:
        where, numeric = f"condition {condition['id']}", condition["numeric"]
        if condition["type"] == "semantic":
            if numeric is not None:
                yield f"{where}: a semantic condition must have `numeric` null"
            continue
        if numeric is None:
            yield f"{where}: a numeric condition needs `numeric`"
            continue
        for field in ("quantity", "unit", "numerator"):
            if not numeric[field].strip():
                yield f"{where}: `{field}` is empty"
        if numeric["kind"] in ("share", "rate") and not (numeric["denominator"] or "").strip():
            yield f"{where}: a {numeric['kind']} needs a denominator"
        if problem := _threshold_problem(numeric, condition["quote"]):
            yield f"{where}: {problem}"


def _day_problems_of(rule: dict[str, Any], where: str) -> Iterator[str]:
    month, day, offset = rule["month"], rule["day"], rule["year_offset"]
    try:
        date(2000, month, day)  # a leap year, so a rule may name 29 February
    except (ValueError, OverflowError):
        yield f"{where}: month {month}, day {day} is not a date"
    if not 0 <= offset <= _MAX_YEAR_OFFSET:
        yield f"{where}: year_offset must be from 0 to {_MAX_YEAR_OFFSET}"


def _day_problems(answer: dict[str, Any]) -> Iterator[str]:
    reading = answer["reading"]
    if reading["kind"] == "point":
        if None in (reading["month"], reading["day"], reading["year_offset"]):
            yield "reading: a point rule needs month, day and year_offset"
        else:
            yield from _day_problems_of(reading, "reading")
    for condition in answer["conditions"]:
        if condition["deadline"] is not None:
            where = f"condition {condition['id']} deadline"
            yield from _day_problems_of(condition["deadline"], where)


def _condition_problems(answer: dict[str, Any], sources: Sources) -> Iterator[str]:
    items = {item["id"] for item in answer["evidence"]["items"]}
    definitions = normalise(without_emphasis(sources.definitions))
    for condition in answer["conditions"]:
        where = f"condition {condition['id']}"
        if not condition["statement"].strip():
            yield f"{where}: `statement` is empty"
        for item in condition["evidence_items"]:
            if item not in items:
                yield f"{where}: {item} is not an evidence item"
        for term in condition["definitions"]:
            wanted = normalise(without_emphasis(term))
            if not wanted or wanted not in definitions:
                yield f"{where}: `{term}` is not in the definitions"
        for norm in condition["external_norms"]:
            if not norm["name"].strip() or not norm["used_for"].strip():
                yield f"{where}: an external norm needs a name and what it is used for"


def _element_ids(answer: dict[str, Any]) -> list[str]:
    return [element["id"] for item in answer["evidence"]["items"] for element in item["elements"]]


def _id_problems(answer: dict[str, Any]) -> Iterator[str]:
    """Condition and element ids share one name space, because a question targets either."""
    targets = [condition["id"] for condition in answer["conditions"]] + _element_ids(answer)
    items = [item["id"] for item in answer["evidence"]["items"]]
    for ids in (targets, items):
        if any(not name.strip() for name in ids):
            yield "an id is empty"
        for name, count in Counter(ids).items():
            if count > 1:
                yield f"the id {name} is used twice"


def _groups(logic: dict[str, Any]) -> Iterator[list[Any]]:
    yield logic["items"]
    for item in logic["items"]:
        if isinstance(item, dict):
            yield from _groups(item)


def _logic_problems(answer: dict[str, Any]) -> Iterator[str]:
    """Every condition is used exactly once; the schema already limits the depth."""
    groups = list(_groups(answer["logic"]))
    if any(not items for items in groups):
        yield "logic: a group has no items"
    used = Counter(item for items in groups for item in items if isinstance(item, str))
    known = dict.fromkeys(condition["id"] for condition in answer["conditions"])
    yield from (f"logic: {name} is not a condition" for name in used if name not in known)
    for name in known:
        if not used[name]:
            yield f"logic: condition {name} is not used"
        elif used[name] > 1:
            yield f"logic: condition {name} is used {used[name]} times"


def _evidence_problems(items: list[dict[str, Any]]) -> Iterator[str]:
    if not items:
        yield "evidence: there is no item"
    for item in items:
        if not item["document_type"].strip():
            yield f"evidence item {item['id']}: `document_type` is empty"
        if not item["elements"]:
            yield f"evidence item {item['id']}: it names no element it must cover"
        for element in item["elements"]:
            if not element["text"].strip():
                yield f"evidence element {element['id']}: `text` is empty"


def _question_coverage_problems(answer: dict[str, Any]) -> Iterator[str]:
    asked = Counter((item["kind"], item["target"]) for item in answer["questions"])
    conditions = [condition["id"] for condition in answer["conditions"]]
    for target in conditions + _element_ids(answer):
        if not asked["absence", target]:
            yield f"{target} has no absence question"
        elif asked["absence", target] > 1:
            yield f"{target} has more than one absence question"
    for condition in answer["conditions"]:
        if condition["type"] == "semantic" and ("verification", condition["id"]) not in asked:
            yield f"condition {condition['id']}: a semantic condition needs a verification question"


def _has_only_known_placeholders(text: str) -> bool:
    try:
        parts = list(Formatter().parse(text))
    except ValueError:  # a single brace
        return False
    return all(
        name is None or (name in PLACEHOLDERS and not spec and conversion is None)
        for _, name, spec, conversion in parts
    )


def _question_problems(answer: dict[str, Any], max_chars: int) -> Iterator[str]:
    conditions = {condition["id"] for condition in answer["conditions"]}
    targets = conditions | set(_element_ids(answer))
    for position, item in enumerate(answer["questions"], start=1):
        where, text, target = f"question {position}", item["text"].strip(), item["target"]
        if target not in targets:
            yield f"{where}: {target} is not a condition or element"
        elif item["kind"] == "verification" and target not in conditions:
            yield f"{where}: a verification question is about a condition, not {target}"
        if not text.endswith("?"):
            yield f"{where}: must end with `?`"
        if not any(character.isalnum() for character in text):
            yield f"{where}: it asks nothing"
        if len(text) > max_chars:
            yield f"{where}: longer than {max_chars} characters"
        if not _has_only_known_placeholders(text):
            yield f"{where}: the only placeholders are {{year}} and {{reading_date}}"


def _keyword_problems(conditions: list[dict[str, Any]], languages: Sequence[str]) -> Iterator[str]:
    for condition in conditions:
        for language in languages:
            if not clean_keywords(condition["keywords"][language]):
                yield (
                    f"condition {condition['id']}: no `{language}` keyword of at least 3 characters"
                )


def _reference_problems(answer: dict[str, Any]) -> Iterator[str]:
    for item in answer["reference_codes"]:
        if not _REFERENCE_CODE.fullmatch(item["code"]):
            yield (
                f"reference code {item['code']}: it must be letters and digits, with dots between"
            )


def _special_case_problems(answer: dict[str, Any]) -> Iterator[str]:
    for position, item in enumerate(answer["special_cases"], start=1):
        if not item["text"].strip():
            yield f"special case {position}: `text` is empty"


def _quote(item: dict[str, Any]) -> Quote:
    return Quote(item["source"], item["quote"])


def clean_keywords(words: Sequence[str]) -> tuple[str, ...]:
    """Lower-case and trimmed, without repeats and without words under 3 characters."""
    cleaned = (word.strip().casefold() for word in words)
    return tuple(dict.fromkeys(word for word in cleaned if len(word) >= 3))


def _numeric(item: dict[str, Any] | None) -> NumericSpec | None:
    if item is None:
        return None
    return NumericSpec(
        item["quantity"],
        item["kind"],
        item["comparator"],
        Decimal(str(item["threshold"])),
        item["threshold_text"],
        item["unit"],
        item["numerator"],
        item["denominator"],
    )


def _deadline(item: dict[str, Any] | None) -> Deadline | None:
    if item is None:
        return None
    return Deadline(item["month"], item["day"], item["year_offset"], _quote(item))


def _condition(item: dict[str, Any], languages: Sequence[str]) -> Condition:
    return Condition(
        id=item["id"],
        kind=item["type"],
        statement=item["statement"],
        quote=_quote(item),
        numeric=_numeric(item["numeric"]),
        deadline=_deadline(item["deadline"]),
        evidence_items=tuple(item["evidence_items"]),
        definitions=tuple(item["definitions"]),
        external_norms=tuple(
            Norm(norm["name"], norm["used_for"]) for norm in item["external_norms"]
        ),
        keywords={language: clean_keywords(item["keywords"][language]) for language in languages},
    )


def _logic(item: dict[str, Any]) -> Logic:
    return Logic(
        item["op"],
        tuple(leaf if isinstance(leaf, str) else _logic(leaf) for leaf in item["items"]),
    )


def build_parse(value: Any, languages: Sequence[str]) -> Parse:
    """The typed parse of an answer that passed `check_answer`."""
    reading = value["reading"]
    point = reading["kind"] == "point"
    return Parse(
        reading=ReadingRule(
            reading["kind"],
            reading["month"] if point else None,
            reading["day"] if point else None,
            reading["year_offset"] if point else None,
            _quote(reading),
        ),
        conditions=tuple(_condition(item, languages) for item in value["conditions"]),
        logic=_logic(value["logic"]),
        evidence_quote=_quote(value["evidence"]),
        evidence_items=tuple(
            EvidenceItem(
                item["id"],
                item["document_type"],
                tuple(Element(element["id"], element["text"]) for element in item["elements"]),
            )
            for item in value["evidence"]["items"]
        ),
        questions=tuple(
            Question(item["kind"], item["target"], item["text"].strip())
            for item in value["questions"]
        ),
        reference_codes=tuple(
            ReferenceCode(item["code"], _quote(item)) for item in value["reference_codes"]
        ),
        special_cases=tuple(
            SpecialCase(item["text"], _quote(item)) for item in value["special_cases"]
        ),
    )
