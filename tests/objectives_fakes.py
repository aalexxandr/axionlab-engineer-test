"""Synthetic objectives files and recorded answers for the objective-parsing tests."""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from fakes import ScriptedTransport

from esgcheck.model.client import Request

SAMPLE = """\
# Fund goals

## Scoring rules

- Score the 2022 data and the 2023 data. The programme was adopted in 2019.
- Objective 2 looks at the situation on 31 December of the data year; the
  others look at the whole data year.

## Objectives

### 2. Board training

- **Pass when:** Every board member attends a training in the data year.
- **Proof:** The training register

### 7. Water reuse

- **Pass when:** At least 30% of water used in the data year is reused, and
  the meter report is signed no later than 31 March of the next year.
- **Proof:** The water meter report, with mains and reuse meters

## Definitions

- **Water used.** All water drawn from the mains.
"""

LANGUAGES = ("en", "nl", "fr")

# A recorded answer is plain JSON data, so tests change it freely.
Answer = dict[str, Any]


def quote(text: str, source: str = "objective") -> dict[str, str]:
    return {"source": source, "quote": text}


def keywords(*words: str) -> dict[str, list[str]]:
    return {"en": list(words) or ["water"], "nl": ["water"], "fr": ["eau"]}


def question(target: str, text: str, kind: str = "absence") -> dict[str, str]:
    return {"kind": kind, "target": target, "text": text}


def water_answer() -> Answer:
    """The recorded answer for objective 7 of the sample file."""
    return {
        "number": "7",
        "title": "Water reuse",
        "reading": {
            "kind": "period",
            "month": None,
            "day": None,
            "year_offset": None,
            **quote("the others look at the whole data year", "counting_rules"),
        },
        "conditions": [
            {
                "id": "c1",
                "type": "numeric",
                **quote("At least 30% of water used in the data year is reused"),
                "statement": "the share of reused water",
                "numeric": {
                    "quantity": "reused water",
                    "kind": "share",
                    "comparator": ">=",
                    "threshold": 30,
                    "threshold_text": "30%",
                    "unit": "%",
                    "numerator": "water reused",
                    "denominator": "water used as defined",
                },
                "deadline": None,
                "evidence_items": ["e1"],
                "definitions": ["Water used"],
                "external_norms": [],
                "keywords": keywords("reused water"),
            },
            {
                "id": "c2",
                "type": "semantic",
                **quote("the meter report is signed no later than 31 March of the next year"),
                "statement": "the meter report is signed by the deadline",
                "numeric": None,
                "deadline": {
                    "month": 3,
                    "day": 31,
                    "year_offset": 1,
                    **quote("signed no later than 31 March of the next year"),
                },
                "evidence_items": ["e1"],
                "definitions": [],
                "external_norms": [],
                "keywords": keywords("signed"),
            },
        ],
        "logic": {"op": "all", "items": ["c1", "c2"]},
        "evidence": {
            **quote("The water meter report, with mains and reuse meters"),
            "items": [
                {
                    "id": "e1",
                    "document_type": "water meter report",
                    "elements": [
                        {"id": "e1.1", "text": "mains meter"},
                        {"id": "e1.2", "text": "reuse meter"},
                    ],
                }
            ],
        },
        "questions": [
            question("c1", "Does this document report reused water?"),
            question("c2", "Does this document mention a signature?"),
            question("e1.1", "Does this document show a mains meter?"),
            question("e1.2", "Does this document show a reuse meter?"),
            question("c2", "Is the meter report for {year} signed?", "verification"),
        ],
        "reference_codes": [],
        "special_cases": [],
    }


def board_answer() -> Answer:
    """The recorded answer for objective 2 of the sample file."""
    return {
        "number": "2",
        "title": "Board training",
        "reading": {
            "kind": "point",
            "month": 12,
            "day": 31,
            "year_offset": 0,
            **quote(
                "Objective 2 looks at the situation on 31 December of the data year",
                "counting_rules",
            ),
        },
        "conditions": [
            {
                "id": "c1",
                "type": "semantic",
                **quote("Every board member attends a training"),
                "statement": "every board member has attended a training",
                "numeric": None,
                "deadline": None,
                "evidence_items": ["e1"],
                "definitions": [],
                "external_norms": [],
                "keywords": keywords("training"),
            }
        ],
        "logic": {"op": "all", "items": ["c1"]},
        "evidence": {
            **quote("The training register"),
            "items": [
                {
                    "id": "e1",
                    "document_type": "training register",
                    "elements": [{"id": "e1.1", "text": "names of members"}],
                }
            ],
        },
        "questions": [
            question("c1", "Does this document mention a training?"),
            question("e1.1", "Does this document name board members?"),
            question("c1", "Has every board member attended a training?", "verification"),
        ],
        "reference_codes": [],
        "special_cases": [],
    }


@dataclass
class PerObjectiveTransport:
    """Answers the request of an objective with that objective's next scripted item."""

    script: dict[str, list[Answer | str | Exception]]
    requests: list[Request] = field(default_factory=list)

    def send(self, request: Request) -> str:
        self.requests.append(request)
        match = re.search(r"== objective ==\n#+ (\w+)\.", request.input_text)
        assert match is not None, "not a parse request"
        items = self.script[match[1]]
        item = items.pop(0) if len(items) > 1 else items[0]
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, str) else json.dumps(item)

    def sent_for(self, number: str) -> list[Request]:
        return [r for r in self.requests if f"== objective ==\n### {number}." in r.input_text]


def sample_transport() -> PerObjectiveTransport:
    return PerObjectiveTransport({"2": [board_answer()], "7": [water_answer()]})


# the recorded split of a stub objectives file such as `# Objectives`
NO_OBJECTIVES = json.dumps({"counting_rules": None, "definitions": None, "objectives": []})


@dataclass
class WithStubObjectives(ScriptedTransport):
    """A scripted transport for runs over a stub objectives file: its split finds nothing."""

    def send(self, request: Request) -> str:
        if request.prompt.version.startswith("objectives_split"):
            self.requests.append(request)
            return NO_OBJECTIVES
        return super().send(request)
