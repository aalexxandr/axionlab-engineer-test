"""Split the objectives file into objectives, the counting rules and the definitions."""

import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from esgcheck.model.client import ModelClient
from esgcheck.objectives.model import Objective, ObjectivesFile, SplitMethod
from esgcheck.objectives.years import data_years
from esgcheck.settings import Settings

_HEADING = re.compile(r"^(?P<marks>#{1,6})\s+(?P<title>\S.*?)(?:\s+#+)?\s*$")
_NUMBERED = re.compile(r"(?P<number>\d+[A-Za-z]?)\s*[.)]\s+(?P<title>\S.*)")
_EMPHASIS = re.compile(r"\*+|__|`")
_COUNT_FORMS = frozenset({"count", "counts", "counted", "counting"})  # not `country`


@dataclass(frozen=True)
class _Section:
    """A heading and the lines up to the next heading of the same or a higher level."""

    title: str
    start: int
    end: int  # one past the last line


def _sections(lines: list[str]) -> list[_Section]:
    headings = [
        (index, len(match["marks"]), _EMPHASIS.sub("", match["title"]).strip())
        for index, line in enumerate(lines)
        if (match := _HEADING.match(line))
    ]
    sections = []
    for position, (start, level, title) in enumerate(headings):
        later = (index for index, other, _ in headings[position + 1 :] if other <= level)
        sections.append(_Section(title, start, next(later, len(lines))))
    return sections


def _words(title: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", title.casefold())


def _is_counting_rules(title: str) -> bool:
    words = _words(title)
    return words == ["rules"] or any(
        word in _COUNT_FORMS or word.startswith(("scor", "assess")) for word in words
    )


def _is_definitions(title: str) -> bool:
    return any(
        word == "terms" or word.startswith(("definition", "glossar")) for word in _words(title)
    )


def _text(lines: list[str], section: _Section) -> str:
    return "\n".join(lines[section.start : section.end]).strip()


def _find(
    lines: list[str],
    sections: list[_Section],
    wanted: Callable[[str], bool],
    objectives: list[_Section],
) -> str:
    """The text of the first wanted section that neither holds an objective nor is part of one."""
    for section in sections:
        apart = all(
            not (section.start < objective.start < section.end)
            and not (objective.start < section.start < objective.end)
            for objective in objectives
        )
        if apart and wanted(section.title):
            return _text(lines, section)
    return ""


@dataclass(frozen=True)
class _Parts:
    """The objectives and the two sections, however they were found."""

    objectives: tuple[Objective, ...]
    counting_rules: str
    definitions: str


def _split_by_headings(lines: list[str]) -> tuple[_Parts, str]:
    """What the headings give, and why that is not a usable split (empty when it is one).

    The sections are kept when the split fails, so the data years can still be read from them.
    """
    numbered: list[tuple[_Section, re.Match[str]]] = []
    plain: list[_Section] = []
    for section in _sections(lines):
        match = _NUMBERED.fullmatch(section.title)
        if match:
            numbered.append((section, match))
        else:
            plain.append(section)
    own = [section for section, _ in numbered]
    counting_rules = _find(lines, plain, _is_counting_rules, own)
    definitions = _find(lines, plain, _is_definitions, own)
    objectives = tuple(
        Objective(match["number"], match["title"], _text(lines, section))
        for section, match in numbered
    )
    problem = _problem(objectives, counting_rules)
    return _Parts(() if problem else objectives, counting_rules, definitions), problem


def _problem(objectives: tuple[Objective, ...], counting_rules: str) -> str:
    if not objectives:
        return "no heading is numbered like an objective"
    for number, count in Counter(objective.number for objective in objectives).items():
        if count > 1:
            return f"objective number {number} appears {count} times"
    if not counting_rules:
        return "no heading names the counting rules"
    return ""


def split_objectives(
    text: str, settings: Settings, model: ModelClient, logger: logging.Logger
) -> ObjectivesFile:
    """The objectives of the file, with its counting rules and definitions.

    A file that cannot be split gives no objectives and a warning; the run goes on.
    """
    found, problem = _split_by_headings(text.splitlines())
    method: SplitMethod = "code"
    if problem:
        logger.warning("no objectives were found: %s", problem)
        method = "none"
    years = data_years(found.counting_rules, settings.default_data_years, logger)
    return ObjectivesFile(found.objectives, found.counting_rules, found.definitions, years, method)
