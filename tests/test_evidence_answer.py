"""The shape of an extraction answer: what fails the whole answer."""

import pytest
from evidence_fakes import answer, fact

from esgcheck.evidence.answer import ANSWER_SCHEMA, Known, check_answer

KNOWN = Known(
    conditions=frozenset({"c1"}),
    elements=frozenset({"e1.1"}),
    years=frozenset({2022, 2023}),
    documents=frozenset({"D1"}),
    candidates=frozenset({"C1"}),
)


def problems(value: object) -> str:
    return "; ".join(check_answer(value, KNOWN))


def test_a_complete_answer_has_no_problem() -> None:
    value = answer(
        fact(),
        fact(id="f2"),
        contradictions=[{"facts": ["f1", "f2"], "description": "two figures"}],
        rejected=[{"candidate": "C1", "reason": "about waste"}],
    )

    assert problems(value) == ""


@pytest.mark.parametrize(
    ("changed", "named"),
    [
        ({"condition": "c9"}, "c9"),
        ({"elements": ["e9.9"]}, "e9.9"),
        ({"year": 1999}, "1999"),
        ({"year": "2022"}, "year"),
        ({"document": "D9"}, "D9"),
        ({"stance": "maybe"}, "stance"),
        ({"company": "perhaps"}, "company"),
        ({"producer": "nobody"}, "producer"),
        ({"matches_evidence": "yes"}, "matches_evidence"),
        ({"quote": 7}, "quote"),
        ({"event_date": 2022}, "event_date"),
        ({"number": "310"}, "number"),
        ({"number": {"value": "310", "unit": "m3", "role": "total"}}, "role"),
    ],
)
def test_a_fact_that_cannot_be_read_fails_the_answer(
    changed: dict[str, object], named: str
) -> None:
    assert named in problems(answer(fact(**changed)))


def test_a_missing_field_is_named() -> None:
    incomplete = fact()
    del incomplete["quote"]

    assert "quote" in problems(answer(incomplete))


@pytest.mark.parametrize(
    ("value", "named"),
    [
        ([], "object"),
        ({"facts": []}, "contradictions"),
        (answer(fact(), fact()), "f1"),  # two facts with one id
        (answer(contradictions=[{"facts": ["f7"], "description": "x"}]), "f7"),
        (answer(rejected=[{"candidate": "C9", "reason": "x"}]), "C9"),
        (answer(rejected=[{"candidate": "C1"}]), "reason"),
    ],
)
def test_an_answer_with_a_wrong_list_fails(value: object, named: str) -> None:
    assert named in problems(value)


def test_the_schema_does_not_depend_on_the_objective() -> None:
    # it is part of what the provider caches, so identifiers are checked by code instead
    assert "c1" not in str(ANSWER_SCHEMA)
    assert ANSWER_SCHEMA["required"] == ["facts", "contradictions", "rejected"]
