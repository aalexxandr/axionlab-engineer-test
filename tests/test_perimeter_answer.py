"""The perimeter answer: its schema, its check and its prompt."""

import re
from typing import Any

import pytest
from perimeter_fakes import declared, entity, event

from esgcheck.model.prompts import load_prompt
from esgcheck.perimeter.answer import (
    EVENT_ROLES,
    EVENT_TYPES,
    PERIMETER_SCHEMA,
    check_perimeter,
)
from esgcheck.settings import Settings

QUOTE = "The transfer of the Kessel site to Varno BV closed on 14 May 2024."


def good() -> dict[str, Any]:
    return {
        "entities": [entity("Kessel site", event(QUOTE))],
        "declared": [declared("Kessel site", [2024, 2025], "excluded", "Kessel excluded.")],
    }


def test_the_event_types_and_roles_are_those_of_the_spec() -> None:
    assert set(EVENT_TYPES) == {
        "acquisition",
        "incorporation",
        "opening",
        "sale",
        "closure",
        "transfer_of_control",
        "other",
    }
    assert set(EVENT_ROLES) == {"control_start", "control_end", "context"}


def test_the_schema_is_strict_at_every_level() -> None:
    schema: dict[str, Any] = PERIMETER_SCHEMA
    entity_schema = schema["properties"]["entities"]["items"]
    event_schema = entity_schema["properties"]["events"]["items"]
    declared_schema = schema["properties"]["declared"]["items"]

    for part in (schema, entity_schema, event_schema, declared_schema):
        assert part["additionalProperties"] is False
        assert set(part["required"]) == set(part["properties"])
    assert set(event_schema["properties"]) == {"type", "role", "date", "path", "address", "quote"}
    assert set(declared_schema["properties"]) == {
        "entity",
        "years",
        "status",
        "path",
        "address",
        "quote",
    }


def test_a_good_answer_has_no_problems() -> None:
    assert check_perimeter(good()) == []


def test_an_empty_perimeter_is_a_good_answer() -> None:
    assert check_perimeter({"entities": [], "declared": []}) == []


@pytest.mark.parametrize("value", [[], None, "text", {"entities": []}, {"declared": []}])
def test_an_answer_of_the_wrong_shape_has_problems(value: object) -> None:
    assert check_perimeter(value) != []


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("type", "merger"),
        ("role", "end"),
        ("date", "2024-02-30"),
        ("date", "14.05.2024"),
        ("quote", ""),
        ("quote", "   "),
        ("path", ""),
        ("address", None),
    ],
)
def test_a_bad_event_field_is_a_problem(field: str, bad: object) -> None:
    value = good()
    value["entities"][0]["events"][0][field] = bad

    assert check_perimeter(value) != []


def test_an_event_without_a_date_is_allowed() -> None:
    value = good()
    value["entities"][0]["events"][0]["date"] = None

    assert check_perimeter(value) == []


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("kind", "plant"),
        ("name", ""),
        ("parent", 3),
        ("events", "none"),
    ],
)
def test_a_bad_entity_field_is_a_problem(field: str, bad: object) -> None:
    value = good()
    value["entities"][0][field] = bad

    assert check_perimeter(value) != []


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("status", "partly"),
        ("years", [24]),
        ("years", [2024.0]),
        ("years", ["2024"]),
        ("years", [True]),
        ("years", []),
        ("entity", ""),
        ("quote", ""),
    ],
)
def test_a_bad_declared_field_is_a_problem(field: str, bad: object) -> None:
    value = good()
    value["declared"][0][field] = bad

    assert check_perimeter(value) != []


def test_a_problem_names_where_it_is() -> None:
    value = good()
    value["entities"][0]["events"][0]["role"] = "end"

    [problem] = check_perimeter(value)

    assert "entity 1" in problem
    assert "event 1" in problem
    assert "role" in problem


INVENTED = {"Varno BV", "Brimlow NV"}


def test_the_perimeter_prompt_is_real_and_states_its_rules() -> None:
    text = load_prompt(Settings().perimeter_prompt_version).text

    assert "Placeholder" not in text
    for phrase in (
        "operational control",
        "control_start",
        "control_end",
        "context",
        "copied exactly",
        "one name",
        "null",
        "declared",
        "closure",
    ):
        assert phrase in text, phrase
    names = set(re.findall(r"[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)* (?:NV|BV|AG|Ltd|GmbH|SA)\b", text))
    assert names <= INVENTED


def test_the_prompt_shows_row_addresses_as_the_workbooks_give_them() -> None:
    text = load_prompt(Settings().perimeter_prompt_version).text

    assert "[Sites!7]" in text
    assert "!B7" not in text
