# cli-entrypoint Specification

## Purpose

Defines the command line interface of `esgcheck`: how it is started, how it validates its inputs, what the output CSV looks like and how failures are reported. Later stages fill the CSV with rows; this contract does not change.

## Requirements

### Requirement: One-command invocation
The system SHALL run as `python -m esgcheck <objectives> <dataroom> <output>` with exactly three positional arguments and exit with code 0 when it finishes.

#### Scenario: Stub run on valid inputs
- **GIVEN** a file `objectives.md` containing the text `# Objectives`, an existing empty folder `room/`, and no file `out.csv`
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 0
- **AND** the file `out.csv` exists

#### Scenario: Help text
- **WHEN** the user runs `python -m esgcheck --help`
- **THEN** the exit code is 0
- **AND** the output names the three arguments `objectives`, `dataroom` and `output`

### Requirement: Output CSV header
The system SHALL write the output as UTF-8 CSV, comma-delimited, whose first line is exactly `objective_no,year,status,value,proving_document,confidence,reason`.

#### Scenario: Header with no data rows
- **GIVEN** the stub run from "Stub run on valid inputs"
- **WHEN** the run finishes
- **THEN** `out.csv` contains exactly one line: `objective_no,year,status,value,proving_document,confidence,reason`

#### Scenario: Existing output is replaced
- **GIVEN** `out.csv` already contains the text `old`
- **WHEN** the user runs the stub run again
- **THEN** `out.csv` contains only the header line and not the text `old`

#### Scenario: Output folder is created
- **GIVEN** the output path `results/run1/out.csv` and no folder `results/`
- **WHEN** the user runs the stub run with this output path
- **THEN** the file `results/run1/out.csv` exists and contains the header line

### Requirement: Argument validation
The system SHALL reject a wrong number of arguments with exit code 2 and a usage message, without writing any output file and without a traceback.

#### Scenario: Too few arguments
- **WHEN** the user runs `python -m esgcheck objectives.md room/`
- **THEN** the exit code is 2
- **AND** the error output contains the word `usage`
- **AND** no output file is created

#### Scenario: Too many arguments
- **WHEN** the user runs `python -m esgcheck a.md room/ out.csv extra`
- **THEN** the exit code is 2
- **AND** the error output contains the word `usage`

### Requirement: Input validation
The system SHALL check its inputs before writing anything and, on failure, exit with code 1, print one line starting with `error:` on standard error that names the offending path and the cause, and leave the output path untouched.

#### Scenario: Objectives file missing
- **GIVEN** no file `missing.md`
- **WHEN** the user runs `python -m esgcheck missing.md room/ out.csv`
- **THEN** the exit code is 1
- **AND** the error output starts with `error:` and contains `missing.md`
- **AND** the output contains no traceback
- **AND** `out.csv` is not created

#### Scenario: Objectives path is a folder
- **GIVEN** a folder `objectives.md/`
- **WHEN** the user runs `python -m esgcheck objectives.md/ room/ out.csv`
- **THEN** the exit code is 1
- **AND** the error output says that the objectives path is not a file

#### Scenario: Data room folder missing
- **GIVEN** a valid objectives file and no folder `nowhere/`
- **WHEN** the user runs `python -m esgcheck objectives.md nowhere/ out.csv`
- **THEN** the exit code is 1
- **AND** the error output starts with `error:` and contains `nowhere`
- **AND** `out.csv` is not created

#### Scenario: Data room path is a file
- **GIVEN** a valid objectives file and a regular file `room.txt`
- **WHEN** the user runs `python -m esgcheck objectives.md room.txt out.csv`
- **THEN** the exit code is 1
- **AND** the error output says that the data room path is not a folder

#### Scenario: Output path is a folder
- **GIVEN** an existing folder `out.csv/`
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 1
- **AND** the error output says that the output path is a folder

#### Scenario: Existing output survives a failed run
- **GIVEN** `out.csv` contains the text `keep`
- **WHEN** the user runs `python -m esgcheck missing.md room/ out.csv`
- **THEN** the exit code is 1
- **AND** `out.csv` still contains the text `keep`

### Requirement: Empty data room warning
The system SHALL accept an empty data room folder, print a warning line starting with `warning:` on standard error and still write the header-only CSV.

#### Scenario: Empty folder
- **GIVEN** an existing empty folder `room/`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 0
- **AND** the error output contains a line starting with `warning:` that says the data room has no files

### Requirement: Run logging
The system SHALL log the start and the end of a run to standard error with the elapsed time in seconds, and SHALL provide a logging helper that carries stage, objective and call count for later stages.

#### Scenario: Elapsed time reported
- **WHEN** the stub run finishes
- **THEN** the error output contains one line with the word `elapsed` followed by a number of seconds

#### Scenario: Stage and objective fields
- **GIVEN** a log record emitted with stage `extract`, objective `3` and call count `2`
- **WHEN** the record is formatted
- **THEN** the line contains `stage=extract`, `objective=3` and `calls=2`
