"""Versioned prompt files: `esgcheck/prompts/<version>.md`."""

import re
from dataclasses import dataclass
from pathlib import Path

from esgcheck.settings import PROMPT_DIR

_NAME = re.compile(r"[A-Za-z0-9_]+", re.ASCII)


class PromptError(ValueError):
    """A prompt file cannot be found or its version is not a plain name."""


@dataclass(frozen=True)
class Prompt:
    version: str
    text: str


def load_prompt(version: str, directory: Path = PROMPT_DIR) -> Prompt:
    if not _NAME.fullmatch(version):
        raise PromptError(f"prompt version {version!r} is not a plain name")
    path = directory / f"{version}.md"
    try:
        return Prompt(version, path.read_text(encoding="utf-8"))
    except OSError:
        raise PromptError(f"prompt file {version}.md not found") from None
