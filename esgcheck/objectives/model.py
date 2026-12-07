"""The typed description of the objectives file that later stages work with."""

from dataclasses import dataclass
from typing import Literal

SplitMethod = Literal["code", "model", "none"]
Status = Literal["parsed", "unavailable"]


def block(lines: list[str], start: int, end: int) -> str:
    """The text of `lines[start:end]`, without surrounding blank lines."""
    return "\n".join(lines[start:end]).strip()


@dataclass(frozen=True)
class Objective:
    number: str  # as written in the file
    title: str
    text: str
    status: Status = "unavailable"
    cause: str = ""  # why there is no parse


@dataclass(frozen=True)
class Parts:
    """The objectives and the two sections of the file, however they were found."""

    objectives: tuple[Objective, ...]
    counting_rules: str
    definitions: str


@dataclass(frozen=True)
class ObjectivesFile:
    objectives: tuple[Objective, ...]
    counting_rules: str
    definitions: str
    data_years: tuple[int, ...]
    split_method: SplitMethod
