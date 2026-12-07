# Spec Delta

## ADDED Requirements

### Requirement: The run catalogues the data room and builds the perimeter
After extraction and before the CSV is written, the system SHALL catalogue the data room, identify its company, build the perimeter, and log the `catalogue:` and `perimeter:` lines. Failures of these steps, a missing key or a rejected key SHALL NOT change the exit code, and the CSV SHALL still be written.

#### Scenario: Run with recorded answers
- **GIVEN** a data room with one CSV, recorded answers for its card, for the company and for the perimeter, and an Anthropic key
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 0
- **AND** the error output has `info:` lines starting with `catalogue:` and `perimeter:`, in that order, after the `extraction:` line
- **AND** `out.csv` contains exactly the header line

#### Scenario: Run without a key
- **GIVEN** no Anthropic key and a data room with one CSV
- **WHEN** the user runs the program
- **THEN** the exit code is 0
- **AND** the error output has a `warning:` line saying that the catalogue has no model data and a `warning:` line saying that the perimeter was not built
- **AND** `out.csv` contains exactly the header line

#### Scenario: Rejected key
- **GIVEN** a model that answers 401
- **WHEN** the user runs the program on a data room with two CSV files
- **THEN** the exit code is 0
- **AND** the output contains no traceback

#### Scenario: Empty data room
- **GIVEN** an empty folder `room/`
- **WHEN** the user runs the program
- **THEN** the exit code is 0 and the catalogue line contains `cards 0`
- **AND** no model request is sent
