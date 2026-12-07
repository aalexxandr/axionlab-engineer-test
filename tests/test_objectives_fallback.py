"""The model splits a file whose headings code cannot use; code checks the line ranges."""

import json
from pathlib import Path

import pytest
from fakes import LogCapture, ScriptedTransport, capture_logger, model_client
from objectives_fakes import SAMPLE

from esgcheck.objectives.model import ObjectivesFile
from esgcheck.objectives.split import split_objectives
from esgcheck.settings import Settings

PLAIN = """\
Fund goals
Counting: assess 2022 data.
Goal 4 - Solar panels
Met when: panels are installed in the data year.
Evidence: installation report
Goal 5 - Bicycle sheds
Met when: every site has a shed.
Evidence: site photos
Terms: none
"""

Range = tuple[int, int]


def answer(
    solar: Range = (3, 5),
    sheds: Range = (6, 8),
    counting_rules: Range | None = (2, 2),
    definitions: Range | None = (9, 9),
) -> str:
    def lines(found: Range | None) -> dict[str, int] | None:
        return None if found is None else {"start": found[0], "end": found[1]}

    return json.dumps(
        {
            "counting_rules": lines(counting_rules),
            "definitions": lines(definitions),
            "objectives": [
                {"number": "4", "title": "Solar panels", "start": solar[0], "end": solar[1]},
                {"number": "5", "title": "Bicycle sheds", "start": sheds[0], "end": sheds[1]},
            ],
        }
    )


def split(
    text: str, tmp_path: Path, transport: ScriptedTransport, **settings_changes: int
) -> tuple[ObjectivesFile, LogCapture]:
    settings = Settings(cache_dir=tmp_path, **settings_changes)  # type: ignore[arg-type]
    logger, log = capture_logger("objectives-fallback")
    client = model_client(settings, transport, logger)
    return split_objectives(text, settings, client, logger), log


def test_a_file_without_headings_is_split_by_the_model(tmp_path: Path) -> None:
    transport = ScriptedTransport([answer()])

    result, _ = split(PLAIN, tmp_path, transport)

    assert [(o.number, o.title) for o in result.objectives] == [
        ("4", "Solar panels"),
        ("5", "Bicycle sheds"),
    ]
    assert result.split_method == "model"
    assert "every site has a shed" in result.objectives[1].text
    assert "panels are installed" not in result.objectives[1].text
    assert result.counting_rules == "Counting: assess 2022 data."
    assert result.definitions == "Terms: none"
    assert result.data_years == (2022,)
    assert len(transport.requests) == 1
    assert transport.requests[0].input_text.splitlines()[:2] == [
        "0001| Fund goals",
        "0002| Counting: assess 2022 data.",
    ]


def test_overlapping_ranges_twice_give_no_objectives(tmp_path: Path) -> None:
    transport = ScriptedTransport([answer(solar=(3, 6))])

    result, log = split(PLAIN, tmp_path, transport)

    assert result.objectives == ()
    assert result.split_method == "none"
    assert len(transport.requests) == 2
    assert any(line.startswith("warning:") and "no objectives" in line for line in log.lines)


def test_a_range_that_does_not_start_at_its_number_is_sent_back(tmp_path: Path) -> None:
    transport = ScriptedTransport([answer(sheds=(7, 8)), answer()])

    result, _ = split(PLAIN, tmp_path, transport)

    assert len(transport.requests) == 2
    assert result.objectives[1].text.startswith("Goal 5 - Bicycle sheds")
    follow_up = transport.requests[1].follow_up
    assert follow_up is not None
    assert "5" in follow_up[1]


OVER = "`start` and `end` must be line numbers from 1 to 9"


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        (answer(sheds=(6, 10), definitions=None), OVER),  # past the last line
        (answer(sheds=(6, 5)), OVER),  # start after end
        (answer(counting_rules=(0, 2)), OVER),  # before the first line
        (answer(counting_rules=(2, 3)), "overlap"),  # a section that runs into an objective
        (answer().replace("Bicycle sheds", " "), "`title` must be a non-empty text"),
        (answer().replace('"number": "5"', '"number": ""'), "`number` must be a non-empty text"),
        (json.dumps({"objectives": "none"}), "`objectives` list"),
        (json.dumps({"objectives": []}), "`counting_rules` is missing"),
        (json.dumps({"counting_rules": None, "objectives": []}), "`definitions` is missing"),
    ],
)
def test_an_unusable_answer_is_not_used(tmp_path: Path, bad: str, problem: str) -> None:
    transport = ScriptedTransport([bad])

    result, _ = split(PLAIN, tmp_path, transport)

    assert result.objectives == ()
    assert len(transport.requests) == 2
    follow_up = transport.requests[1].follow_up
    assert follow_up is not None
    assert problem in follow_up[1]


def test_the_same_number_twice_is_not_used(tmp_path: Path) -> None:
    transport = ScriptedTransport([answer().replace('"number": "5"', '"number": "4"')])

    result, _ = split(PLAIN.replace("Goal 5", "Goal 4"), tmp_path, transport)

    assert result.objectives == ()
    follow_up = transport.requests[1].follow_up
    assert follow_up is not None
    assert "the number 4 is used twice" in follow_up[1]


def test_objectives_keep_the_order_of_the_file(tmp_path: Path) -> None:
    value = json.loads(answer())
    value["objectives"].reverse()

    result, _ = split(PLAIN, tmp_path, ScriptedTransport([json.dumps(value)]))

    assert [o.number for o in result.objectives] == ["4", "5"]


def test_a_model_answer_without_objectives_keeps_the_sections_found_by_headings(
    tmp_path: Path,
) -> None:
    text = SAMPLE.replace("## Definitions", "### 7. Water quality\n\n- Clean.\n\n## Definitions")
    empty = json.dumps({"counting_rules": None, "definitions": None, "objectives": []})

    result, log = split(text, tmp_path, ScriptedTransport([empty]))

    assert result.objectives == ()
    assert result.counting_rules.startswith("## Scoring rules")
    assert result.data_years == (2022, 2023)
    assert not any("default data years" in line for line in log.lines)


def test_a_file_just_under_the_limit_is_sent(tmp_path: Path) -> None:
    text = PLAIN + "x" * (999 - len(PLAIN)) + "\n"
    transport = ScriptedTransport([answer()])

    split(text, tmp_path, transport, objectives_max_input_chars=1000)

    assert len(transport.requests) == 1


def test_a_number_inside_a_longer_number_does_not_start_a_range(tmp_path: Path) -> None:
    text = PLAIN.replace("Goal 5 - Bicycle sheds", "Item 1.5 Bicycle sheds")

    result, _ = split(text, tmp_path, ScriptedTransport([answer()]))

    assert result.objectives == ()


def test_an_answer_without_objectives_is_accepted_and_warned_about(tmp_path: Path) -> None:
    empty = json.dumps({"counting_rules": None, "definitions": None, "objectives": []})
    transport = ScriptedTransport([empty])

    result, log = split("# Objectives\n", tmp_path, transport)

    assert result.objectives == ()
    assert result.split_method == "none"
    assert len(transport.requests) == 1
    assert any(line.startswith("warning:") and "no objectives" in line for line in log.lines)


def test_a_file_over_the_limit_is_not_sent(tmp_path: Path) -> None:
    transport = ScriptedTransport([answer()])
    text = PLAIN + "x" * 2000 + "\n"

    result, log = split(text, tmp_path, transport, objectives_max_input_chars=1000)

    assert transport.requests == []
    assert result.objectives == ()
    assert any(
        line.startswith("warning:") and "objectives_max_input_chars" in line for line in log.lines
    )


@pytest.mark.parametrize("text", ["", "\n  \n"])
def test_a_blank_file_is_not_sent(tmp_path: Path, text: str) -> None:
    transport = ScriptedTransport([answer()])

    result, log = split(text, tmp_path, transport)

    assert transport.requests == []
    assert result.objectives == ()
    assert any(line.startswith("warning:") and "no objectives" in line for line in log.lines)
