"""Candidate rows and pages that code finds for each condition of an objective."""

import pytest
from evidence_fakes import condition, objective, rows

from esgcheck.documents import Document, Unit
from esgcheck.evidence.candidates import find_fragments
from esgcheck.objectives.model import Objective


def found(wanted: Objective, *documents: Document, cap: int = 15) -> dict[str, list[str]]:
    """Per condition id, the candidates as `path address`."""
    candidates = find_fragments(wanted, documents, cap)
    return {
        identifier: [f"{item.path} {item.address}" for item in items]
        for identifier, items in candidates.items()
    }


def test_a_keyword_is_found_inside_a_compound_word() -> None:
    meters = rows("meters.csv", "Site;Gent", "Month;March", "Grondwaterverbruik 2023")

    assert found(objective(condition("c1", "water")), meters) == {"c1": ["meters.csv row 3"]}


def test_a_short_keyword_matches_only_at_the_start_of_a_word() -> None:
    sites = rows("sites.csv", "Gasmeter hall 2", "Vegas office")

    assert found(objective(condition("c1", "gas")), sites) == {"c1": ["sites.csv row 1"]}


def test_case_accents_and_runs_of_space_are_ignored() -> None:
    page = Document("a.pdf", "0" * 64, "pdf", (Unit("page 1", "ENERGIE   VERTE", "text_layer"),))

    assert found(objective(condition("c1", "énergie verte")), page) == {"c1": ["a.pdf page 1"]}


def test_a_condition_without_a_match_has_no_candidates() -> None:
    wanted = objective(condition("c1", "turbidity"), condition("c2", "meter"))

    assert found(wanted, rows("a.csv", "meter reading")) == {"c1": [], "c2": ["a.csv row 1"]}


def test_the_row_with_the_rare_word_is_ranked_first() -> None:
    texts = [f"annual report {number}" for number in range(10)] + ["turbidity test"]

    wanted = objective(condition("c1", "report", "turbidity"))

    assert found(wanted, rows("a.csv", *texts), cap=1) == {"c1": ["a.csv row 11"]}


def test_only_the_cap_is_kept_and_equal_scores_keep_the_order_of_the_data_room() -> None:
    first = rows("a.csv", "meter 1", "meter 2")
    second = rows("b.csv", *[f"meter {number}" for number in range(3, 11)])

    assert found(objective(condition("c1", "meter")), first, second, cap=3) == {
        "c1": ["a.csv row 1", "a.csv row 2", "b.csv row 1"]
    }


def test_a_row_named_by_a_code_of_the_text_is_a_candidate_of_every_condition() -> None:
    sheet = rows("a.csv", "Spills", "Water reused", ids=("3.3.9", "3.4.1"))
    wanted = objective(
        condition("c1", "turbidity"), condition("c2", "turbidity"), text="See metric 3.4.1."
    )

    assert found(wanted, sheet) == {"c1": ["a.csv row 2"], "c2": ["a.csv row 2"]}


def test_a_written_range_names_every_code_between_its_ends() -> None:
    sheet = rows("a.csv", "a", "b", "c", "d", ids=("3.4.1", "3.4.2", "3.4.3", "3.4.4"))
    wanted = objective(condition("c1", "turbidity"), text="Report metrics 3.4.1 to 3.4.3 yearly.")

    assert found(wanted, sheet) == {"c1": ["a.csv row 1", "a.csv row 2", "a.csv row 3"]}


@pytest.mark.parametrize("written", ["T.2-T.3", "T.2 – T.3", "t.2 to t.3"])
def test_a_range_of_lettered_codes(written: str) -> None:
    sheet = rows("a.csv", "a", "b", "c", ids=("T.1", "T.2", "T.3"))
    wanted = objective(condition("c1", "turbidity"), text=f"See {written}")

    assert found(wanted, sheet) == {"c1": ["a.csv row 2", "a.csv row 3"]}


def test_a_threshold_written_with_one_dot_is_not_a_code() -> None:
    sheet = rows("a.csv", "Sales", ids=("5.0",))
    wanted = objective(condition("c1", "turbidity"), text="At most 5.0 per year.")

    assert found(wanted, sheet) == {"c1": []}


def test_a_code_of_the_parse_counts_whatever_its_shape() -> None:
    sheet = rows("a.csv", "Sales", ids=("5.1",))
    wanted = objective(condition("c1", "turbidity"), text="Sales indicator.", codes=("5.1",))

    assert found(wanted, sheet) == {"c1": ["a.csv row 1"]}


def test_rows_named_by_a_code_do_not_use_up_the_cap() -> None:
    sheet = rows("a.csv", "meter", "meter two", "meter three", ids=("3.4.1", None, None))
    wanted = objective(condition("c1", "meter"), text="See 3.4.1")

    assert found(wanted, sheet, cap=1) == {"c1": ["a.csv row 1", "a.csv row 2"]}


def test_an_objective_that_was_not_parsed_has_no_candidates() -> None:
    unparsed = Objective("7", "Water reuse", "See 3.4.1")

    assert found(unparsed, rows("a.csv", "x", ids=("3.4.1",))) == {}


@pytest.mark.parametrize("language", ["nl", "fr"])
def test_the_keywords_of_every_language_are_searched(language: str) -> None:
    wanted = objective(condition("c1", "turbidity", **{language: ("afval",)}))

    assert found(wanted, rows("a.csv", "afval 2023")) == {"c1": ["a.csv row 1"]}


def test_the_score_adds_up_over_the_keywords_of_a_row() -> None:
    # rarity of alpha and of beta: ln(5/3) = 0.51 each, together 1.02; of gamma: ln(5/2) = 0.92
    sheet = rows("a.csv", "gamma", "alpha beta", "alpha", "beta")

    wanted = objective(condition("c1", "alpha", "beta", "gamma"))

    assert found(wanted, sheet, cap=1) == {"c1": ["a.csv row 2"]}


def test_a_keyword_of_two_languages_counts_once() -> None:
    # gamma: ln(5/2) = 0.92; alpha: ln(5/3) = 0.51, which would be 1.02 if it counted twice
    sheet = rows("a.csv", "alpha", "alpha", "gamma", "other")

    wanted = objective(condition("c1", "alpha", "gamma", fr=("alpha",)))

    assert found(wanted, sheet, cap=1) == {"c1": ["a.csv row 3"]}


def test_codes_on_two_lines_of_a_list_are_not_a_range() -> None:
    sheet = rows("a.csv", "a", "b", "c", ids=("3.4.1", "3.4.2", "3.4.3"))
    wanted = objective(condition("c1", "turbidity"), text="Metrics:\n- 3.4.1\n- 3.4.3")

    assert found(wanted, sheet) == {"c1": ["a.csv row 1", "a.csv row 3"]}


def test_a_range_keeps_the_zero_padding_of_its_ends() -> None:
    sheet = rows("a.csv", "a", "b", "c", ids=("3.4.01", "3.4.02", "3.4.03"))
    wanted = objective(condition("c1", "turbidity"), text="3.4.01 to 3.4.03")

    assert found(wanted, sheet) == {"c1": ["a.csv row 1", "a.csv row 2", "a.csv row 3"]}


def test_a_range_of_one_dot_codes_counts_when_the_parse_names_its_ends() -> None:
    sheet = rows("a.csv", "a", "b", "c", ids=("5.1", "5.2", "5.3"))
    wanted = objective(condition("c1", "turbidity"), text="5.1 to 5.3", codes=("5.1", "5.3"))

    assert found(wanted, sheet) == {"c1": ["a.csv row 1", "a.csv row 2", "a.csv row 3"]}


@pytest.mark.parametrize(
    "written",
    [
        "metrics 3.4.1 to\n3.4.3 of the sheet",
        "- **Indicator:** metrics 3.4.1\n  to 3.4.3 of the sheet",
        "metrics 3.4.1 –\n3.4.3 each year",
        "metrics **3.4.1** to **3.4.3**",
        "metrics `3.4.1` to `3.4.3`",
        "metrics _3.4.1_ to _3.4.3_",
        "metrics 3.4.1 to\n**3.4.3**",
        "metrics 3.4.1 to\n*3.4.3*",
    ],
)
def test_a_range_is_read_across_a_wrapped_line_and_through_emphasis(written: str) -> None:
    sheet = rows("a.csv", "a", "b", "c", ids=("3.4.1", "3.4.2", "3.4.3"))

    wanted = objective(condition("c1", "turbidity"), text=written)

    assert found(wanted, sheet) == {"c1": ["a.csv row 1", "a.csv row 2", "a.csv row 3"]}


@pytest.mark.parametrize(
    "written",
    ["* 3.4.1\n* 3.4.3", "- 3.4.1 -\n- 3.4.3", "up to 3.4.1\n\n3.4.3 is separate"],
)
def test_list_entries_and_paragraphs_are_not_joined_into_a_range(written: str) -> None:
    sheet = rows("a.csv", "a", "b", "c", ids=("3.4.1", "3.4.2", "3.4.3"))

    wanted = objective(condition("c1", "turbidity"), text=written)

    assert found(wanted, sheet) == {"c1": ["a.csv row 1", "a.csv row 3"]}
