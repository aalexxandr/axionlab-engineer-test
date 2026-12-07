"""Splitting the objectives file into objectives, counting rules and definitions."""

from pathlib import Path

import pytest
from fakes import LogCapture, ScriptedTransport, capture_logger, model_client
from objectives_fakes import SAMPLE

from esgcheck.model.client import Transport
from esgcheck.objectives.model import ObjectivesFile
from esgcheck.objectives.split import split_objectives
from esgcheck.settings import Settings


def split(
    text: str, tmp_path: Path, transport: Transport | None = None
) -> tuple[ObjectivesFile, LogCapture]:
    settings = Settings(cache_dir=tmp_path)
    logger, log = capture_logger("objectives-split")
    client = model_client(settings, transport, logger)
    return split_objectives(text, settings, client, logger), log


def test_the_sample_file_is_split_by_code_without_a_request(tmp_path: Path) -> None:
    transport = ScriptedTransport(["not used"])

    result, _ = split(SAMPLE, tmp_path, transport)

    assert [(o.number, o.title) for o in result.objectives] == [
        ("2", "Board training"),
        ("7", "Water reuse"),
    ]
    assert "Score the 2022 data" in result.counting_rules
    assert "All water drawn from the mains" in result.definitions
    assert result.split_method == "code"
    assert transport.requests == []


def test_an_objective_stops_at_a_higher_heading(tmp_path: Path) -> None:
    result, _ = split(SAMPLE, tmp_path)

    water = result.objectives[1].text
    assert "mains and reuse meters" in water
    assert "All water drawn from the mains" not in water


def test_a_number_may_end_with_a_closing_parenthesis(tmp_path: Path) -> None:
    result, _ = split(SAMPLE.replace("### 7. Water reuse", "### 7) Water reuse"), tmp_path)

    assert (result.objectives[1].number, result.objectives[1].title) == ("7", "Water reuse")


def test_a_numbered_heading_is_an_objective_even_when_its_title_names_a_section(
    tmp_path: Path,
) -> None:
    text = SAMPLE.replace("### 7. Water reuse", "### 7a. Water risk assessment")

    result, _ = split(text, tmp_path)

    assert [(o.number, o.title) for o in result.objectives][1] == ("7a", "Water risk assessment")
    assert result.counting_rules.startswith("## Scoring rules")


def test_a_title_that_holds_the_objectives_is_not_taken_as_the_counting_rules(
    tmp_path: Path,
) -> None:
    result, _ = split(SAMPLE.replace("# Fund goals", "# Fund assessment goals"), tmp_path)

    assert result.counting_rules.startswith("## Scoring rules")
    assert "Board training" not in result.counting_rules


def test_a_duplicate_number_gives_no_objectives_and_names_the_number(tmp_path: Path) -> None:
    text = SAMPLE.replace("## Definitions", "### 7. Water quality\n\n- Clean.\n\n## Definitions")

    result, log = split(text, tmp_path)

    assert result.objectives == ()
    assert result.split_method == "none"
    assert any(line.startswith("warning:") and "number 7 " in line for line in log.lines)


def test_an_empty_file_gives_no_objectives_and_a_warning(tmp_path: Path) -> None:
    result, log = split("# Objectives\n", tmp_path)

    assert result.objectives == ()
    assert any(line.startswith("warning:") and "no objectives" in line for line in log.lines)


def test_a_file_without_counting_rules_gives_no_objectives(tmp_path: Path) -> None:
    result, log = split(SAMPLE.replace("## Scoring rules", "## Notes"), tmp_path)

    assert result.objectives == ()
    assert any(line.startswith("warning:") and "counting rules" in line for line in log.lines)


def test_a_file_without_definitions_is_split_by_code(tmp_path: Path) -> None:
    result, log = split(SAMPLE.split("## Definitions")[0], tmp_path)

    assert [o.number for o in result.objectives] == ["2", "7"]
    assert result.definitions == ""
    assert result.split_method == "code"
    assert not any(line.startswith("warning:") and "objectives" in line for line in log.lines)


def test_the_data_years_come_from_the_counting_rules(tmp_path: Path) -> None:
    result, _ = split(SAMPLE, tmp_path)

    assert result.data_years == (2022, 2023)


def test_a_sub_heading_of_an_objective_is_not_taken_as_a_section(tmp_path: Path) -> None:
    text = SAMPLE.replace(
        "- **Proof:** The training register\n",
        "- **Proof:** The training register\n\n"
        "#### Assessment method\n\nUses 2019 data.\n\n#### Terms\n\nLocal wording.\n",
    )
    text = text.replace("## Scoring rules", "## Notes")
    text += "\n## Scoring rules\n\n- Score the 2022 data.\n"

    result, _ = split(text, tmp_path)

    assert result.counting_rules == "## Scoring rules\n\n- Score the 2022 data."
    assert result.definitions.startswith("## Definitions")
    assert result.data_years == (2022,)


def test_a_sub_heading_alone_does_not_count_as_counting_rules(tmp_path: Path) -> None:
    text = SAMPLE.replace("## Scoring rules", "## Notes").replace(
        "- **Proof:** The training register\n",
        "- **Proof:** The training register\n\n#### Assessment\n\nYearly.\n",
    )

    result, log = split(text, tmp_path)

    assert result.objectives == ()
    assert any(line.startswith("warning:") and "counting rules" in line for line in log.lines)


def test_a_failed_split_still_reads_the_counting_rules(tmp_path: Path) -> None:
    text = SAMPLE.replace("## Definitions", "### 7. Water quality\n\n- Clean.\n\n## Definitions")

    result, log = split(text, tmp_path)

    assert result.data_years == (2022, 2023)
    assert not any("default data years" in line for line in log.lines)


def test_the_default_data_years_come_from_the_settings(tmp_path: Path) -> None:
    settings = Settings(cache_dir=tmp_path, default_data_years=(2018,))
    logger, _ = capture_logger("objectives-split")

    result = split_objectives(
        "# Objectives\n", settings, model_client(settings, None, logger), logger
    )

    assert result.data_years == (2018,)


@pytest.mark.parametrize("title", ["Country context", "Counterparty list"])
def test_a_word_that_merely_starts_like_count_does_not_name_the_counting_rules(
    tmp_path: Path, title: str
) -> None:
    text = SAMPLE.replace("## Scoring rules", f"## {title}\n\n- Text.\n\n## Scoring rules")

    result, _ = split(text, tmp_path)

    assert result.counting_rules.startswith("## Scoring rules")


@pytest.mark.parametrize("title", ["Which sites are counted", "Counting", "What counts"])
def test_forms_of_count_name_the_counting_rules(tmp_path: Path, title: str) -> None:
    result, _ = split(SAMPLE.replace("## Scoring rules", f"## {title}"), tmp_path)

    assert result.counting_rules.startswith(f"## {title}")


@pytest.mark.parametrize("heading", ["### **7. Water reuse**", "### **7.** Water reuse"])
def test_an_emphasised_heading_is_still_an_objective(tmp_path: Path, heading: str) -> None:
    result, _ = split(SAMPLE.replace("### 7. Water reuse", heading), tmp_path)

    assert [(o.number, o.title) for o in result.objectives] == [
        ("2", "Board training"),
        ("7", "Water reuse"),
    ]
