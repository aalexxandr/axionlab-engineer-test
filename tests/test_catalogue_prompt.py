"""The card prompt and the schema of its answer."""

import re
from typing import Any

from esgcheck.catalogue.card import CARD_SCHEMA, RELIABILITY_TYPES
from esgcheck.catalogue.company import COMPANY_SCHEMA
from esgcheck.catalogue.file_cards import FILE_NAME_SCHEMA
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


INVENTED = {
    "Brimlow NV",
    "Brimlow Holding BV",
    "Northfield Gas Supply BV",
    "Kettering Foods Ltd",
    "Ostrava Paints AG",
}


def _companies(text: str) -> set[str]:
    return set(re.findall(r"[A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)* (?:NV|BV|AG|Ltd|GmbH|SA)\b", text))


def test_the_company_schema_asks_for_a_group_name_and_members() -> None:
    company: dict[str, Any] = COMPANY_SCHEMA
    assert set(company["properties"]) == {"group_name", "members"}
    assert set(company["required"]) == {"group_name", "members"}
    assert company["additionalProperties"] is False


def test_the_file_name_schema_asks_for_a_guess_per_path() -> None:
    schema: dict[str, Any] = FILE_NAME_SCHEMA
    item = schema["properties"]["files"]["items"]
    assert set(item["properties"]) == {"path", "subject_entities", "topics"}
    assert set(item["required"]) == {"path", "subject_entities", "topics"}
    assert item["additionalProperties"] is False
    assert schema["required"] == ["files"]


def test_the_company_prompt_is_real_and_states_its_rules() -> None:
    text = load_prompt(Settings().catalogue_company_prompt_version).text

    assert "Placeholder" not in text
    assert "copied exactly" in text
    assert "customer" in text
    assert "investor" in text
    assert "empty" in text
    assert _companies(text) <= INVENTED


def test_the_file_name_prompt_is_real_and_states_its_rules() -> None:
    text = load_prompt(Settings().catalogue_file_name_prompt_version).text

    assert "Placeholder" not in text
    assert "name alone" in text
    assert "empty list" in text
    assert _companies(text) <= INVENTED
