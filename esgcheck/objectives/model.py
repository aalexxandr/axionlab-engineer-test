"""The typed description of the objectives file that later stages work with."""

from dataclasses import dataclass
from typing import Literal

SplitMethod = Literal["code", "model", "none"]
Status = Literal["parsed", "unavailable"]


@dataclass(frozen=True)
class Objective:
    number: str  # as written in the file
    title: str
    text: str
    status: Status = "unavailable"
    cause: str = ""  # why there is no parse


@dataclass(frozen=True)
class ObjectivesFile:
    objectives: tuple[Objective, ...]
    counting_rules: str
    definitions: str
    data_years: tuple[int, ...]
    split_method: SplitMethod
