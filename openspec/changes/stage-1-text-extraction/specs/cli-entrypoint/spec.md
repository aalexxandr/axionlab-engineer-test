# Spec Delta

## ADDED Requirements

### Requirement: The run extracts the data room
The system SHALL extract the whole data room after the inputs and settings are checked and before the CSV is written, log the extraction report, and still write the CSV when some files are broken, unsupported or not recognised; such files SHALL NOT change the exit code.

#### Scenario: Data room with one CSV
- **GIVEN** a valid objectives file and a folder `room/` with the file `a.csv` containing `x;y` and `1;2`
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 0
- **AND** the error output has an `info:` line containing `files 1` and `csv 1`
- **AND** `out.csv` contains exactly the header line

#### Scenario: Broken file in the data room
- **GIVEN** a folder `room/` with `bad.pdf` containing the bytes `not a pdf`
- **WHEN** the user runs the program
- **THEN** the exit code is 0
- **AND** the error output has a `warning:` line containing `bad.pdf`
- **AND** the output contains no traceback
- **AND** `out.csv` contains exactly the header line

#### Scenario: Scanned page without a key
- **GIVEN** no Anthropic key and a folder `room/` with a PDF whose only page is an image
- **WHEN** the user runs the program
- **THEN** the exit code is 0
- **AND** the error output has a `warning:` line saying that 1 scanned page was not recognised
