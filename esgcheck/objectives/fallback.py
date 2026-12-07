"""The model splits an objectives file whose headings code cannot use; code checks the ranges."""

import logging
import re
from collections import Counter

from esgcheck.model.client import ModelClient, Unavailable
from esgcheck.model.prompts import load_prompt
from esgcheck.objectives.model import Objective, Parts, block
from esgcheck.settings import Settings

_SECTIONS = ("counting_rules", "definitions")
_INTEGER = {"type": "integer"}
_TEXT = {"type": "string"}
_RANGE = {
    "type": "object",
    "properties": {"start": _INTEGER, "end": _INTEGER},
    "required": ["start", "end"],
    "additionalProperties": False,
}
_SECTION = {"anyOf": [_RANGE, {"type": "null"}]}
_OBJECTIVE = {
    "type": "object",
    "properties": {"number": _TEXT, "title": _TEXT, "start": _INTEGER, "end": _INTEGER},
    "required": ["number", "title", "start", "end"],
    "additionalProperties": False,
}
SPLIT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "counting_rules": _SECTION,
        "definitions": _SECTION,
        "objectives": {"type": "array", "items": _OBJECTIVE},
    },
    "required": ["counting_rules", "definitions", "objectives"],
    "additionalProperties": False,
}


def _numbered(lines: list[str]) -> str:
    return "\n".join(f"{number:04d}| {line}" for number, line in enumerate(lines, start=1))


def _range(item: object, where: str, count: int) -> tuple[tuple[int, int] | None, list[str]]:
    """The line range of an item, or the problem with it."""
    start = item.get("start") if isinstance(item, dict) else None
    end = item.get("end") if isinstance(item, dict) else None
    if not isinstance(start, int) or not isinstance(end, int) or not 1 <= start <= end <= count:
        return None, [
            f"{where}: `start` and `end` must be line numbers from 1 to {count}, in order"
        ]
    return (start, end), []


def _objective_problems(item: object, where: str, lines: list[str]) -> list[str]:
    found, problems = _range(item, where, len(lines))
    if found is None or not isinstance(item, dict):
        return problems
    number, title = item.get("number"), item.get("title")
    if not isinstance(number, str) or not number.strip():
        return [f"{where}: `number` must be a non-empty text"]
    if not isinstance(title, str) or not title.strip():
        return [f"{where}: `title` must be a non-empty text"]
    token = rf"(?<![\w.]){re.escape(number.strip())}(?!\w)"
    if not re.search(token, lines[found[0] - 1]):
        return [f"{where}: line {found[0]} does not show the number {number.strip()}"]
    return []


def _check_split(value: object, lines: list[str]) -> list[str]:
    """Why the line ranges of an answer cannot be used (empty when they can)."""
    if not isinstance(value, dict) or not isinstance(value.get("objectives"), list):
        return ["the answer must be an object with an `objectives` list"]
    problems: list[str] = []
    ranges: list[tuple[int, int]] = []
    for name in _SECTIONS:
        if name not in value:
            problems.append(f"`{name}` is missing")
        elif value[name] is not None:
            found, found_problems = _range(value[name], f"`{name}`", len(lines))
            problems += found_problems
            ranges += [found] if found else []
    numbers: list[str] = []
    for position, item in enumerate(value["objectives"], start=1):
        item_problems = _objective_problems(item, f"objective entry {position}", lines)
        problems += item_problems
        if not item_problems:
            numbers.append(item["number"].strip())
            ranges.append((item["start"], item["end"]))
    problems += [
        f"the number {number} is used twice"
        for number, count in Counter(numbers).items()
        if count > 1
    ]
    ordered = sorted(ranges)
    problems += [
        f"the ranges {a[0]}-{a[1]} and {b[0]}-{b[1]} overlap"
        for a, b in zip(ordered, ordered[1:], strict=False)
        if b[0] <= a[1]
    ]
    return problems


def _section(lines: list[str], item: dict[str, int] | None) -> str:
    return "" if item is None else block(lines, item["start"] - 1, item["end"])


def split_by_model(
    lines: list[str], settings: Settings, model: ModelClient, logger: logging.Logger
) -> Parts | Unavailable:
    """The parts of the file as one model request finds them, or why there is no usable answer."""
    if not any(line.strip() for line in lines):
        return Unavailable("the file is empty")
    if len("\n".join(lines)) > settings.objectives_max_input_chars:
        return Unavailable(
            "the file was not sent to the model: it is longer than "
            f"objectives_max_input_chars ({settings.objectives_max_input_chars})"
        )
    prompt = load_prompt(settings.objectives_split_prompt_version)
    result = model.ask_json(
        prompt, _numbered(lines), SPLIT_SCHEMA, lambda value: _check_split(value, lines)
    )
    if isinstance(result, Unavailable):
        return Unavailable(f"the model split is not available: {result.reason}")
    value = result.value
    assert isinstance(value, dict)  # the check passed
    objectives = tuple(
        Objective(
            item["number"].strip(),
            item["title"].strip(),
            block(lines, item["start"] - 1, item["end"]),
        )
        for item in sorted(value["objectives"], key=lambda item: item["start"])
    )
    return Parts(
        objectives,
        _section(lines, value["counting_rules"]),
        _section(lines, value["definitions"]),
    )
