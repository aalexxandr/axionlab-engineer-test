"""Whether each evidence element is covered, year by year."""

from evidence_fakes import condition, objective

from esgcheck.evidence.coverage import coverage
from esgcheck.evidence.model import Concern, Fact


def kept(
    year: int = 2022,
    reliability: str = "primary_record",
    matches: bool = True,
    company: Concern = "yes",
    elements: tuple[str, ...] = ("e1.1",),
) -> Fact:
    return Fact(
        "c1",
        year,
        elements,
        "s",
        "a.csv",
        "row 1",
        "q",
        "supports",
        matches,
        "",
        company,
        "company",
        reliability,
    )


def states(*facts: Fact) -> list[tuple[str, int, str]]:
    parse = objective(condition("c1", "water")).parse
    assert parse is not None
    return [(c.element, c.year, c.state) for c in coverage(parse, (2022, 2023), facts)]


def test_an_element_without_facts_is_missing_in_every_year() -> None:
    assert states() == [("e1.1", 2022, "missing"), ("e1.1", 2023, "missing")]


def test_only_the_company_saying_so_is_company_only_for_that_year() -> None:
    assert states(kept(reliability="self_declared")) == [
        ("e1.1", 2022, "company_only"),
        ("e1.1", 2023, "missing"),
    ]


def test_a_record_covers_even_beside_a_company_statement() -> None:
    assert states(kept(reliability="self_declared"), kept(), kept(2023, "third_party")) == [
        ("e1.1", 2022, "covered"),
        ("e1.1", 2023, "covered"),
    ]


def test_a_fact_that_does_not_match_the_evidence_line_covers_nothing() -> None:
    assert states(kept(matches=False))[0] == ("e1.1", 2022, "missing")


def test_a_fact_about_another_company_covers_nothing() -> None:
    assert states(kept(company="no"))[0] == ("e1.1", 2022, "missing")
    assert states(kept(company="unclear"))[0] == ("e1.1", 2022, "covered")


def test_a_fact_covers_only_the_elements_it_lists() -> None:
    assert states(kept(elements=()))[0] == ("e1.1", 2022, "missing")
