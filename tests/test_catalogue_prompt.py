"""The card prompt and the schema of its answer."""

import re

from esgcheck.catalogue.card import CARD_SCHEMA, RELIABILITY_TYPES
from esgcheck.model.prompts import load_prompt
from esgcheck.settings import Settings

FIELDS = {
    "subject_entities",
    "issuer",
    "reliability",
    "document_date",
    "period_start",
    "period_end",
    "languages",
    "summary",
    "topics",
    "describes_structure",
    "sections",
}


def test_the_schema_asks_for_every_field_and_nothing_else() -> None:
    assert set(CARD_SCHEMA["properties"]) == FIELDS  # type: ignore[call-overload]
    assert set(CARD_SCHEMA["required"]) == FIELDS  # type: ignore[call-overload]
    assert CARD_SCHEMA["additionalProperties"] is False


def test_the_schema_limits_reliability_to_the_three_types() -> None:
    reliability = CARD_SCHEMA["properties"]["reliability"]  # type: ignore[index]

    assert reliability["enum"] == ["third_party", "primary_record", "self_declared"]
    assert RELIABILITY_TYPES == ("third_party", "primary_record", "self_declared")


def test_a_section_has_a_title_and_an_address_and_nothing_else() -> None:
    section = CARD_SCHEMA["properties"]["sections"]["items"]  # type: ignore[index]

    assert set(section["properties"]) == {"title", "address"}
    assert set(section["required"]) == {"title", "address"}
    assert section["additionalProperties"] is False


def test_the_default_card_prompt_is_the_real_prompt_and_names_the_rules() -> None:
    prompt = load_prompt(Settings().catalogue_card_prompt_version)
    text = prompt.text

    assert "Placeholder" not in text
    for needle in ("third_party", "primary_record", "self_declared"):
        assert needle in text
    assert "document date" in text.lower()
    assert "data period" in text.lower()
    assert "null" in text
    assert "copied exactly from a bracket" in text


def test_the_prompt_names_only_the_invented_companies_of_its_examples() -> None:
    text = load_prompt(Settings().catalogue_card_prompt_version).text

    companies = set(
        re.findall(r"[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)* (?:NV|BV|AG|Ltd|GmbH|SA)\b", text)
    )

    assert companies <= {"Brimlow NV", "Northfield Gas Supply BV"}
