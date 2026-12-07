"""Split the objectives file into objectives, the counting rules and the definitions."""

import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from esgcheck.documents import refused_by_limit
from esgcheck.model.client import ModelClient, Unavailable
from esgcheck.objectives.fallback import split_by_model
from esgcheck.objectives.model import Objective, ObjectivesFile, Parts, SplitMethod, block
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
            return block(lines, section.start, section.end)
    return ""


def _split_by_headings(lines: list[str]) -> tuple[Parts, str]:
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
        Objective(match["number"], match["title"], block(lines, section.start, section.end))
        for section, match in numbered
    )
    problem = _problem(objectives, counting_rules)
    return Parts(() if problem else objectives, counting_rules, definitions), problem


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

    Code splits by headings; when that does not work, the model locates the parts. A file that
    still cannot be split gives no objectives and a warning, and the run goes on.
    """
    lines = text.splitlines()
    found, problem = _split_by_headings(lines)
    method: SplitMethod = "code"
    if problem:
        by_model = split_by_model(lines, settings, model, logger)
        if isinstance(by_model, Unavailable):
            cause = by_model.reason
        elif by_model.objectives:
            found = by_model
        else:  # the sections found by headings are kept, so the data years are still read
            cause = "the model split found none"
        method = "model" if found.objectives else "none"
        if not found.objectives:
            if refused_by_limit(cause):  # the client's warning has already named the limit
                cause = "a limit of the run refused the model split"
            logger.warning("no objectives were found: %s; %s", problem, cause)
    years = data_years(found.counting_rules, settings.default_data_years, logger)
    return ObjectivesFile(found.objectives, found.counting_rules, found.definitions, years, method)
