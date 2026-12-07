"""The per-year view of control and the discrepancies with the declared boundary.

Every expected date is written by hand from the scenario, never computed.
"""

from datetime import date

from fakes import capture_logger

from esgcheck.perimeter.model import ControlledEntity, DeclaredStatement, Discrepancy
from esgcheck.perimeter.years import control_in_year, find_discrepancies


def entity(name: str, start: date | None = None, end: date | None = None) -> ControlledEntity:
    return ControlledEntity(name=name, kind="site", parent=None, start=start, end=end, events=())


def statement(name: str, years: tuple[int, ...], status: str) -> DeclaredStatement:
    return DeclaredStatement(name, years, status, "report.pdf", "page 1", "quote")  # type: ignore[arg-type]


KESSEL = entity("Kessel site", end=date(2024, 5, 14))
LINDAU = entity("Lindau plant", start=date(2025, 7, 1))


def test_part_of_a_year() -> None:
    assert control_in_year(KESSEL, 2024) == (date(2024, 1, 1), date(2024, 5, 14))


def test_the_year_after_the_sale() -> None:
    assert control_in_year(KESSEL, 2025) is None


def test_an_acquisition_during_a_year() -> None:
    assert control_in_year(LINDAU, 2025) == (date(2025, 7, 1), date(2025, 12, 31))
    assert control_in_year(LINDAU, 2024) is None


def test_no_dates_means_the_whole_year() -> None:
    assert control_in_year(entity("Orvel depot"), 2023) == (date(2023, 1, 1), date(2023, 12, 31))


def test_a_leap_year_interval_ends_on_the_29th_of_february() -> None:
    site = entity("Kessel site", end=date(2024, 2, 29))

    assert control_in_year(site, 2024) == (date(2024, 1, 1), date(2024, 2, 29))


def test_control_on_the_first_or_last_day_only_counts() -> None:
    assert control_in_year(entity("a", end=date(2024, 1, 1)), 2024) == (
        date(2024, 1, 1),
        date(2024, 1, 1),
    )
    assert control_in_year(entity("b", start=date(2024, 12, 31)), 2024) == (
        date(2024, 12, 31),
        date(2024, 12, 31),
    )


def test_a_period_inside_a_year() -> None:
    site = entity("c", start=date(2024, 3, 1), end=date(2024, 9, 30))

    assert control_in_year(site, 2024) == (date(2024, 3, 1), date(2024, 9, 30))


def discrepancies(
    entities: list[ControlledEntity], statements: list[DeclaredStatement]
) -> tuple[tuple[Discrepancy, ...], list[str]]:
    logger, handler = capture_logger("test-years")
    return find_discrepancies(entities, statements, logger), handler.lines


def test_declared_excluded_but_controlled_for_part_of_the_year() -> None:
    found, lines = discrepancies([KESSEL], [statement("Kessel site", (2024, 2025), "excluded")])

    assert found == (
        Discrepancy("Kessel site", 2024, "excluded", (date(2024, 1, 1), date(2024, 5, 14))),
    )
    [warning] = [line for line in lines if line.startswith("warning:")]
    for part in ("Kessel site", "2024", "excluded", "2024-01-01", "2024-05-14"):
        assert part in warning


def test_declared_included_but_never_controlled_in_the_year() -> None:
    found, lines = discrepancies([LINDAU], [statement("Lindau plant", (2024,), "included")])

    assert found == (Discrepancy("Lindau plant", 2024, "included", None),)
    assert any("Lindau plant" in line and "not under control" in line for line in lines)


def test_agreeing_statements_give_no_discrepancy() -> None:
    found, _ = discrepancies(
        [KESSEL, LINDAU],
        [
            statement("Kessel site", (2025,), "excluded"),
            statement("Kessel site", (2024,), "included"),
            statement("Lindau plant", (2025,), "included"),
        ],
    )

    assert found == ()


def test_an_entity_only_in_the_declared_boundary_gives_an_info_line() -> None:
    found, lines = discrepancies([KESSEL], [statement("Orvel depot", (2025,), "included")])

    assert found == ()
    assert any(
        line.startswith("info:") and "Orvel depot" in line and "no control events" in line
        for line in lines
    )


def test_names_are_matched_without_case_and_spacing() -> None:
    found, _ = discrepancies([KESSEL], [statement("KESSEL  site", (2024,), "excluded")])

    assert [d.year for d in found] == [2024]


def test_a_year_named_twice_gives_one_discrepancy() -> None:
    found, _ = discrepancies([KESSEL], [statement("Kessel site", (2024, 2024), "excluded")])

    assert len(found) == 1


def test_the_same_discrepancy_from_several_statements_is_recorded_once() -> None:
    found, lines = discrepancies(
        [KESSEL],
        [
            statement("Kessel site", (2024,), "excluded"),
            statement("kessel  site", (2024, 2025), "excluded"),
            statement("Kessel site", (2024,), "excluded"),
        ],
    )

    assert [(d.entity, d.year) for d in found] == [("Kessel site", 2024)]
    assert len([line for line in lines if line.startswith("warning:")]) == 1
