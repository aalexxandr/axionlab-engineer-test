"""The data years, read from the counting rules by code."""

import pytest
from fakes import LogCapture, capture_logger

from esgcheck.objectives.years import data_years

DEFAULT = (2024, 2025)


def years(text: str) -> tuple[tuple[int, ...], LogCapture]:
    logger, log = capture_logger("objectives-years")
    return data_years(text, DEFAULT, logger), log


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Score the 2023 data and the 2022 data. Adopted in 2019.", (2022, 2023)),
        ("Score FY2021 and FY 2022 figures.", (2021, 2022)),
        ("The data year 2021 counts.", (2021,)),
        ("Use data 2020 and fy2020.", (2020,)),
        ("Score the **2022** data and the 2023\n  data.", (2022, 2023)),
        ("Score 1899 data, 2101 data and 2022 data.", (2022,)),
    ],
)
def test_years_written_with_data_or_fy(text: str, expected: tuple[int, ...]) -> None:
    found, log = years(text)

    assert found == expected
    assert log.lines == []


@pytest.mark.parametrize("text", ["Score the latest year.", "Adopted on 12 May 2017.", ""])
def test_without_a_data_year_the_default_is_used_with_a_warning(text: str) -> None:
    found, log = years(text)

    assert found == DEFAULT
    assert any(line.startswith("warning:") and "default data years" in line for line in log.lines)
