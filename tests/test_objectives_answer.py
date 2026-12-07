"""The parse answer: what code accepts, what it builds and what it sends back."""

from decimal import Decimal
from typing import Any

import pytest
from objectives_fakes import LANGUAGES, SAMPLE, Answer, quote, water_answer

from esgcheck.objectives.answer import Sources, build_parse, check_answer
from esgcheck.objectives.model import Condition, Deadline, Element, Logic, Quote

COUNTING_RULES = SAMPLE[SAMPLE.index("## Scoring rules") : SAMPLE.index("## Objectives")]
DEFINITIONS = SAMPLE[SAMPLE.index("## Definitions") :]
WATER = SAMPLE[SAMPLE.index("### 7.") : SAMPLE.index("## Definitions")]
BOARD = SAMPLE[SAMPLE.index("### 2.") : SAMPLE.index("### 7.")]


def problems(
    answer: Answer,
    text: str = WATER,
    number: str = "7",
    max_question_chars: int = 300,
) -> list[str]:
    sources = Sources(number, text, COUNTING_RULES, DEFINITIONS)
    return check_answer(answer, sources, LANGUAGES, max_question_chars)


def test_the_water_answer_passes_and_is_built_field_by_field() -> None:
    answer = water_answer()

    assert problems(answer) == []
    parse = build_parse(answer, LANGUAGES)

    assert (parse.reading.kind, parse.reading.quote) == (
        "period",
        Quote("counting_rules", "the others look at the whole data year"),
    )
    share, signed = parse.conditions
    assert isinstance(share, Condition)
    assert (share.id, share.kind, share.definitions) == ("c1", "numeric", ("Water used",))
    assert share.numeric is not None
    assert (share.numeric.kind, share.numeric.comparator, share.numeric.threshold) == (
        "share",
        ">=",
        Decimal("30"),
    )
    assert share.numeric.denominator == "water used as defined"
    assert share.keywords["en"] == ("reused water",)
    assert (signed.kind, signed.numeric) == ("semantic", None)
    assert signed.deadline == Deadline(
        3, 31, 1, Quote("objective", "signed no later than 31 March of the next year")
    )
    assert parse.logic == Logic("all", ("c1", "c2"))
    (item,) = parse.evidence_items
    assert (item.id, item.document_type) == ("e1", "water meter report")
    assert item.elements == (Element("e1.1", "mains meter"), Element("e1.2", "reuse meter"))
    assert [q.kind for q in parse.questions] == ["absence"] * 4 + ["verification"]
    assert parse.reference_codes == ()
    assert parse.special_cases == ()


def test_a_point_reading_rule_is_built() -> None:
    answer = water_answer()
    answer["number"] = "2"
    answer["reading"] = {
        "kind": "point",
        "month": 12,
        "day": 31,
        "year_offset": 0,
        "source": "counting_rules",
        "quote": "Objective 2 looks at the situation on 31 December of the data year",
    }
    answer["conditions"] = [answer["conditions"][1]]
    answer["conditions"][0].update(
        source="objective", quote="Every board member attends a training", deadline=None
    )
    answer["logic"] = {"op": "all", "items": ["c2"]}
    answer["evidence"].update(quote="The training register")
    answer["questions"] = [q for q in answer["questions"] if q["target"] in ("c2", "e1.1", "e1.2")]

    assert problems(answer, BOARD, "2") == []
    reading = build_parse(answer, LANGUAGES).reading
    assert (reading.kind, reading.month, reading.day, reading.year_offset) == ("point", 12, 31, 0)


def test_a_wrong_shape_is_reported_and_does_not_raise() -> None:
    answer = water_answer()
    del answer["conditions"][0]["keywords"]
    answer["conditions"][1]["evidence_items"] = "e1"
    answer["extra"] = 1

    found = problems(answer)

    assert any("keywords" in problem for problem in found)
    assert any("evidence_items" in problem for problem in found)
    assert any("extra" in problem for problem in found)


def test_an_answer_that_is_not_an_object_is_reported() -> None:
    assert problems([])  # type: ignore[arg-type]


def test_a_quote_matches_without_the_emphasis_markers() -> None:
    answer = water_answer()
    answer["evidence"]["quote"] = "PROOF: the water meter report"

    assert problems(answer) == []


@pytest.mark.parametrize(
    "invented",
    ["Every board member attends a training", "At least 55% of all water is reused", " "],
)
def test_a_condition_quote_that_is_not_in_the_objective_is_reported(invented: str) -> None:
    answer = water_answer()
    answer["conditions"][0]["quote"] = invented

    assert f"condition c1: the quote `{invented}` is not found in objective" in problems(answer)


def test_a_quote_is_looked_for_only_in_the_source_it_names() -> None:
    answer = water_answer()
    answer["special_cases"] = [
        {"text": "mains only", **quote("All water drawn from the mains", "definitions")}
    ]

    assert problems(answer) == []

    answer["special_cases"][0]["source"] = "objective"

    assert problems(answer) == [
        "special case 1: the quote `All water drawn from the mains` is not found in objective"
    ]


def test_every_quoted_element_is_checked() -> None:
    answer = water_answer()
    answer["reading"]["quote"] = "made up"
    answer["conditions"][1]["deadline"]["quote"] = "made up"
    answer["evidence"]["quote"] = "made up"
    answer["reference_codes"] = [{"code": "3.4", **quote("made up")}]

    assert problems(answer) == [
        "reading: the quote `made up` is not found in counting_rules",
        "condition c2 deadline: the quote `made up` is not found in objective",
        "evidence: the quote `made up` is not found in objective",
        "reference code 3.4: the quote `made up` is not found in objective",
    ]


def numeric_answer(
    text: str, threshold: float, written: str, quoted: str | None = None
) -> tuple[Answer, str]:
    """The water answer turned into one `count` condition over an objective that reads `text`."""
    objective = f"- **Pass when:** {text}\n- **Proof:** The water meter report"
    answer = water_answer()
    condition = answer["conditions"][0]
    condition.update(quote=quoted or text.rstrip("."), definitions=[])
    condition["numeric"].update(
        kind="count", comparator="==", threshold=threshold, threshold_text=written
    )
    condition["numeric"]["denominator"] = None
    answer["conditions"] = [condition]
    answer["logic"] = {"op": "all", "items": ["c1"]}
    answer["evidence"]["quote"] = "The water meter report"
    answer["questions"] = [q for q in answer["questions"] if q["target"] in ("c1", "e1.1", "e1.2")]
    return answer, objective


@pytest.mark.parametrize(
    ("text", "threshold", "written"),
    [
        ("Zero spills in the data year.", 0, "Zero"),
        ("At most ten spills in the data year.", 10, "ten"),
        ("At most 7.0 spills in the data year.", 7, "7.0"),
        ("At most 800 000 litres spilt.", 800000, "800 000"),
        ("At least 1,5 audits a month.", 1.5, "1,5"),
        ("At most 1.000 spills in the data year.", 1000, "1.000"),
    ],
)
def test_a_written_threshold_with_the_same_value_passes(
    text: str, threshold: float, written: str
) -> None:
    answer, objective = numeric_answer(text, threshold, written)

    assert problems(answer, objective) == []
    parse = build_parse(answer, LANGUAGES)
    assert parse.conditions[0].numeric is not None
    assert parse.conditions[0].numeric.threshold == Decimal(str(threshold))


@pytest.mark.parametrize(
    ("text", "threshold", "written", "problem"),
    [
        ("At most 30 spills.", 40, "30", "is not 40"),
        ("At most 30 spills.", 30, "31", "is not in the quote"),
        ("At most 30 spills.", 30, "spills", "is not a number"),
        ("Someone reports spills.", 1, "one", "is not in the quote"),
        ("At most eleven spills.", 11, "eleven", "is not a number"),
        ("From 3 to 5 spills.", 3, "3 to 5", "is not a number"),
        ("At most 30 spills.", float("nan"), "30", "finite"),
    ],
)
def test_a_threshold_that_does_not_match_its_writing_is_reported(
    text: str, threshold: float, written: str, problem: str
) -> None:
    answer, objective = numeric_answer(text, threshold, written)

    found = problems(answer, objective)

    assert len(found) == 1
    assert found[0].startswith("condition c1:")
    assert problem in found[0]


@pytest.mark.parametrize("kind", ["share", "rate"])
@pytest.mark.parametrize("denominator", [None, "  "])
def test_a_share_or_a_rate_needs_a_denominator(kind: str, denominator: str | None) -> None:
    answer = water_answer()
    answer["conditions"][0]["numeric"].update(kind=kind, denominator=denominator)

    assert problems(answer) == [f"condition c1: a {kind} needs a denominator"]


@pytest.mark.parametrize("field", ["quantity", "unit", "numerator"])
def test_the_texts_of_a_numeric_condition_must_be_filled(field: str) -> None:
    answer = water_answer()
    answer["conditions"][0]["numeric"][field] = " "

    assert problems(answer) == [f"condition c1: `{field}` is empty"]


def test_a_numeric_condition_needs_its_numbers_and_a_semantic_one_has_none() -> None:
    answer = water_answer()
    answer["conditions"][0]["numeric"], answer["conditions"][1]["numeric"] = (
        None,
        answer["conditions"][0]["numeric"],
    )

    assert problems(answer) == [
        "condition c1: a numeric condition needs `numeric`",
        "condition c2: a semantic condition must have `numeric` null",
    ]


def point_reading(month: int | None, day: int | None, offset: int | None) -> Answer:
    answer = water_answer()
    answer["reading"].update(kind="point", month=month, day=day, year_offset=offset)
    return answer


@pytest.mark.parametrize(
    ("month", "day", "offset", "problem"),
    [
        (2, 30, 0, "reading: month 2, day 30 is not a date"),
        (13, 1, 0, "reading: month 13, day 1 is not a date"),
        (None, 31, 0, "reading: a point rule needs month, day and year_offset"),
        (12, 31, None, "reading: a point rule needs month, day and year_offset"),
        (12, 31, 3, "reading: year_offset must be from 0 to 2"),
        (12, 31, -1, "reading: year_offset must be from 0 to 2"),
    ],
)
def test_an_impossible_point_rule_is_reported(
    month: int | None, day: int | None, offset: int | None, problem: str
) -> None:
    assert problems(point_reading(month, day, offset)) == [problem]


def test_the_twenty_ninth_of_february_is_a_day_of_a_rule() -> None:
    assert problems(point_reading(2, 29, 2)) == []


def test_a_deadline_is_checked_like_a_day_of_a_rule() -> None:
    answer = water_answer()
    answer["conditions"][1]["deadline"].update(month=4, day=31, year_offset=5)

    assert problems(answer) == [
        "condition c2 deadline: month 4, day 31 is not a date",
        "condition c2 deadline: year_offset must be from 0 to 2",
    ]


def three_conditions(logic: Answer) -> Answer:
    answer = water_answer()
    third = {**answer["conditions"][1], "id": "c3", "deadline": None}
    answer["conditions"].append(third)
    answer["questions"] += [
        {"kind": "absence", "target": "c3", "text": "Is there a third signature?"},
        {"kind": "verification", "target": "c3", "text": "Is it signed twice?"},
    ]
    answer["logic"] = logic
    return answer


def test_alternative_conditions_are_accepted_and_kept() -> None:
    answer = three_conditions({"op": "all", "items": ["c1", {"op": "any", "items": ["c2", "c3"]}]})

    assert problems(answer) == []
    assert build_parse(answer, LANGUAGES).logic == Logic("all", ("c1", Logic("any", ("c2", "c3"))))


@pytest.mark.parametrize(
    ("items", "problem"),
    [
        (["c1"], "logic: condition c2 is not used"),
        (["c1", "c2", "c9"], "logic: c9 is not a condition"),
        (["c1", "c2", "c1"], "logic: condition c1 is used 2 times"),
        (["c1", "c2", {"op": "any", "items": []}], "logic: a group has no items"),
    ],
)
def test_the_logic_uses_every_condition_exactly_once(items: list[object], problem: str) -> None:
    answer = water_answer()
    answer["logic"]["items"] = items

    assert problems(answer) == [problem]


def test_logic_nested_deeper_than_four_groups_is_reported() -> None:
    answer = water_answer()
    group: Answer = {"op": "all", "items": ["c1", "c2"]}
    for _ in range(3):
        group = {"op": "all", "items": [group]}
    answer["logic"] = group

    assert problems(answer) == []

    answer["logic"] = {"op": "all", "items": [group]}

    assert problems(answer) != []


def test_condition_ids_are_unique() -> None:
    answer = water_answer()
    answer["conditions"][1]["id"] = "c1"
    answer["logic"]["items"] = ["c1"]

    assert "the id c1 is used twice" in problems(answer)


def test_an_answer_without_conditions_is_reported() -> None:
    answer = water_answer()
    answer["conditions"] = []
    answer["logic"]["items"] = []
    answer["questions"] = [q for q in answer["questions"] if q["target"].startswith("e")]

    assert "there is no condition" in problems(answer)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"evidence_items": ["e2"]}, "condition c1: e2 is not an evidence item"),
        (
            {"definitions": ["Reuse rate"]},
            "condition c1: `Reuse rate` is not in the definitions",
        ),
        ({"definitions": [" "]}, "condition c1: ` ` is not in the definitions"),
        (
            {"external_norms": [{"name": "", "used_for": "duty"}]},
            "condition c1: an external norm needs a name and what it is used for",
        ),
        (
            {"external_norms": [{"name": "Water Act", "used_for": " "}]},
            "condition c1: an external norm needs a name and what it is used for",
        ),
        ({"statement": " "}, "condition c1: `statement` is empty"),
    ],
)
def test_the_references_of_a_condition_are_checked(change: Answer, problem: str) -> None:
    answer = water_answer()
    answer["conditions"][0].update(change)

    assert problems(answer) == [problem]


def test_a_definition_term_is_matched_without_case() -> None:
    answer = water_answer()
    answer["conditions"][0]["definitions"] = ["WATER USED"]

    assert problems(answer) == []


def test_an_implied_legal_duty_is_kept_as_an_external_norm() -> None:
    answer = water_answer()
    answer["conditions"][1]["external_norms"] = [
        {"name": "legal water discharge duty", "used_for": "what the law already requires"}
    ]

    assert problems(answer) == []
    (norm,) = build_parse(answer, LANGUAGES).conditions[1].external_norms
    assert (norm.name, norm.used_for) == (
        "legal water discharge duty",
        "what the law already requires",
    )


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"document_type": " "}, "evidence item e1: `document_type` is empty"),
        ({"elements": []}, "evidence item e1: it names no element it must cover"),
        (
            {"elements": [{"id": "e1.1", "text": " "}, {"id": "e1.2", "text": "x"}]},
            "evidence element e1.1: `text` is empty",
        ),
    ],
)
def test_an_evidence_item_names_its_document_and_what_it_covers(
    change: Answer, problem: str
) -> None:
    answer = water_answer()
    answer["evidence"]["items"][0].update(change)

    assert problem in problems(answer)


def test_the_evidence_line_has_at_least_one_item() -> None:
    answer = water_answer()
    answer["evidence"]["items"] = []

    assert "evidence: there is no item" in problems(answer)


def test_element_ids_do_not_repeat_condition_ids() -> None:
    answer = water_answer()
    answer["evidence"]["items"][0]["elements"][0]["id"] = "c1"

    assert "the id c1 is used twice" in problems(answer)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"number": "2"}, "the number must be 7, the objective that was asked about"),
        ({"title": " "}, "`title` is empty"),
    ],
)
def test_the_answer_is_about_the_objective_that_was_asked(change: Answer, problem: str) -> None:
    answer = water_answer()
    answer.update(change)

    assert problems(answer) == [problem]


def without_question(kind: str, target: str) -> Answer:
    answer = water_answer()
    answer["questions"] = [
        q for q in answer["questions"] if (q["kind"], q["target"]) != (kind, target)
    ]
    return answer


@pytest.mark.parametrize(
    ("kind", "target", "problem"),
    [
        ("verification", "c2", "condition c2: a semantic condition needs a verification question"),
        ("absence", "e1.2", "e1.2 has no absence question"),
        ("absence", "c1", "c1 has no absence question"),
    ],
)
def test_the_questions_cover_conditions_and_elements(kind: str, target: str, problem: str) -> None:
    assert problems(without_question(kind, target)) == [problem]


def with_extra_question(text: str, target: str = "c2", kind: str = "verification") -> Answer:
    answer = water_answer()
    answer["questions"].append({"kind": kind, "target": target, "text": text})
    return answer


PLACEHOLDERS = "question 6: the only placeholders are {year} and {reading_date}"


@pytest.mark.parametrize(
    "text",
    [
        "Does {company} reuse water?",
        "Is it signed in {year?",
        "Is it signed in year}?",
        "Is {} signed?",
        "Is {0} signed?",
        "Is {year!r} signed?",
        "Is {year:>10} signed?",
        "Is {year.real} signed?",
    ],
)
def test_a_question_has_no_other_placeholder(text: str) -> None:
    assert problems(with_extra_question(text)) == [PLACEHOLDERS]


def test_both_placeholders_and_literal_braces_are_allowed() -> None:
    text = "Is the {{draft}} of {year} signed by {reading_date}?"

    assert problems(with_extra_question(text)) == []


@pytest.mark.parametrize(
    ("question_target", "kind", "text", "problem"),
    [
        ("c2", "verification", "Is it signed.", "question 6: must end with `?`"),
        ("c9", "absence", "Is it signed?", "question 6: c9 is not a condition or element"),
        (
            "e1.1",
            "verification",
            "Is it signed?",
            "question 6: a verification question is about a condition, not e1.1",
        ),
    ],
)
def test_a_malformed_question_is_reported(
    question_target: str, kind: str, text: str, problem: str
) -> None:
    assert problems(with_extra_question(text, question_target, kind)) == [problem]


def test_a_question_over_the_length_limit_is_reported() -> None:
    long = "Does this document report the volume of reused water for the year?"
    answer = with_extra_question(long)

    assert problems(answer, max_question_chars=len(long)) == []
    assert problems(answer, max_question_chars=40) == ["question 6: longer than 40 characters"]


def test_keywords_are_cleaned() -> None:
    answer = water_answer()
    answer["conditions"][0]["keywords"]["en"] = ["Reused Water", "reused water", "re", " meter "]

    assert problems(answer) == []
    assert build_parse(answer, LANGUAGES).conditions[0].keywords["en"] == ("reused water", "meter")


def test_a_language_without_a_usable_keyword_is_reported() -> None:
    answer = water_answer()
    answer["conditions"][0]["keywords"]["fr"] = ["eu", "  "]

    assert problems(answer) == ["condition c1: no `fr` keyword of at least 3 characters"]

    del answer["conditions"][0]["keywords"]["fr"]

    assert any("`fr` is missing" in problem for problem in problems(answer))


INDICATOR = WATER + "\n- **Indicator:** Template 3.4.1\n"


def test_a_reference_code_and_a_special_case_are_kept() -> None:
    answer = water_answer()
    answer["reference_codes"] = [{"code": "3.4.1", **quote("Template 3.4.1")}]
    answer["special_cases"] = [{"text": "mains only", **quote("mains and reuse meters")}]

    assert problems(answer, INDICATOR) == []
    parse = build_parse(answer, LANGUAGES)
    assert [code.code for code in parse.reference_codes] == ["3.4.1"]
    assert [case.text for case in parse.special_cases] == ["mains only"]


@pytest.mark.parametrize("code", ["3.4.1; 3.4.2", "3.4.", ".4", "", "3 4"])
def test_a_malformed_reference_code_is_reported(code: str) -> None:
    answer = water_answer()
    answer["reference_codes"] = [{"code": code, **quote("Template 3.4.1")}]

    assert problems(answer, INDICATOR) == [
        f"reference code {code}: it must be letters and digits, with dots between"
    ]


def test_a_special_case_needs_a_text() -> None:
    answer = water_answer()
    answer["special_cases"] = [{"text": " ", **quote("mains and reuse meters")}]

    assert problems(answer) == ["special case 1: `text` is empty"]


@pytest.mark.parametrize(
    ("path", "value", "problem"),
    [
        (("reading", "kind"), "range", "answer.reading.kind: must be one of point, period"),
        (
            ("reading", "source"),
            "definitions",  # a rule on reading dates is not a definition
            "answer.reading.source: must be one of objective, counting_rules",
        ),
        (
            ("evidence", "source"),
            "annex",
            "answer.evidence.source: must be one of objective, counting_rules, definitions",
        ),
        (
            ("conditions", 0, "type"),
            "soft",
            "answer.conditions[0].type: must be one of numeric, semantic",
        ),
        (
            ("conditions", 0, "numeric", "kind"),
            "ratio",
            "answer.conditions[0].numeric.kind: must be one of share, rate, count, amount",
        ),
        (
            ("conditions", 0, "numeric", "comparator"),
            "!=",
            "answer.conditions[0].numeric.comparator: must be one of >=, >, <=, <, ==",
        ),
        (("logic", "op"), "not", "answer.logic.op: must be one of all, any"),
        (
            ("questions", 0, "kind"),
            "open",
            "answer.questions[0].kind: must be one of absence, verification",
        ),
    ],
)
def test_a_value_outside_its_list_is_reported(
    path: tuple[str | int, ...], value: str, problem: str
) -> None:
    answer = water_answer()
    target: Any = answer
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value

    assert problems(answer) == [problem]


def test_a_threshold_written_without_its_percent_sign_is_in_the_quote() -> None:
    answer = water_answer()
    answer["conditions"][0]["numeric"]["threshold_text"] = "30"

    assert problems(answer) == []


def test_a_second_absence_question_for_a_target_is_reported() -> None:
    answer = with_extra_question("Is any signature mentioned?", "c2", "absence")

    assert problems(answer) == ["c2 has more than one absence question"]


def test_a_second_verification_question_is_accepted() -> None:
    answer = with_extra_question("Is the report signed on every page?", "c2", "verification")

    assert problems(answer) == []


def test_a_number_the_split_kept_with_its_dot_still_matches() -> None:
    assert problems(water_answer(), number="7.") == []


@pytest.mark.parametrize(
    ("text", "threshold", "written"),
    [
        ("At least EUR 5 million of savings.", 5_000_000, "5 million"),
        ("At least 2,5 thousand trees.", 2_500, "2,5 thousand"),
        ("At least two billion litres.", 2_000_000_000, "two billion"),
        ("At most 30kg of residue.", 30, "30"),
        ("At least 30 % of the roofs.", 30, "30%"),
    ],
)
def test_a_threshold_with_a_scale_word_or_a_glued_unit_passes(
    text: str, threshold: float, written: str
) -> None:
    answer, objective = numeric_answer(text, threshold, written)

    assert problems(answer, objective) == []


@pytest.mark.parametrize(
    ("text", "threshold", "written", "problem"),
    [
        ("At least EUR 5 million of savings.", 5, "5 million", "is not 5"),
        ("At least EUR 5 million of savings.", 5, "5", "is not in the quote"),
        ("At least 1,000 trees.", 1, "1", "is not in the quote"),
        ("At least 1 000 trees.", 1, "1", "is not in the quote"),
        ("At least 2.5 audits.", 5, "5", "is not in the quote"),
        ("At least twenty-one sites.", 1, "one", "is not in the quote"),
    ],
)
def test_a_part_of_a_number_is_not_the_threshold(
    text: str, threshold: float, written: str, problem: str
) -> None:
    answer, objective = numeric_answer(text, threshold, written)

    found = problems(answer, objective)

    assert len(found) == 1
    assert problem in found[0]


@pytest.mark.parametrize("empty", [".", "- ", "(%)"])
def test_a_quote_without_a_word_or_a_number_is_not_a_quote(empty: str) -> None:
    answer = water_answer()
    answer["evidence"]["quote"] = empty

    assert problems(answer) == [f"evidence: the quote `{empty}` is not found in objective"]


def test_a_question_without_a_word_is_reported() -> None:
    assert problems(with_extra_question(" ? ")) == ["question 6: it asks nothing"]
