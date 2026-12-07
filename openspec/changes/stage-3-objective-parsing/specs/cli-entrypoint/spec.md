# Spec Delta

## ADDED Requirements

### Requirement: The objectives file is read as UTF-8 text
The system SHALL read the objectives file as UTF-8 text, with or without a byte order mark, before writing anything. If it is not valid UTF-8, the run SHALL exit with code 1 and print one line that starts with `error:` and names the file, without a traceback, and SHALL leave the output path untouched.

#### Scenario: Objectives file in another encoding
- **GIVEN** a file `objectives.md` whose bytes are the Latin-1 encoding of `# Objectifs généraux`
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 1
- **AND** the error output starts with `error:` and contains `objectives.md`
- **AND** `out.csv` is not created

#### Scenario: Byte order mark
- **GIVEN** the synthetic sample file of the objective-parsing spec saved as UTF-8 with a byte order mark, and no Anthropic key
- **WHEN** the user runs the program
- **THEN** the exit code is 0
- **AND** the `objectives:` line contains `found 2`

### Requirement: The run parses the objectives
After the perimeter is built and before the CSV is written, the system SHALL split and parse the objectives file and log the `objectives:` line. A file without objectives, a missing or rejected key, or failed parses SHALL NOT change the exit code, and the CSV SHALL still be written with only its header.

#### Scenario: Run with recorded answers
- **GIVEN** the synthetic sample file of the objective-parsing spec, a data room with one CSV, recorded answers for the card, the company, the perimeter and both objectives, and an Anthropic key
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 0
- **AND** the error output has an `info:` line starting with `objectives:` after the `perimeter:` line
- **AND** `out.csv` contains exactly the header line

#### Scenario: Stub objectives file
- **GIVEN** a file `objectives.md` containing only `# Objectives` and an empty folder `room/`
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 0
- **AND** the error output has a `warning:` line saying that no objectives were found
- **AND** `out.csv` contains exactly the header line

#### Scenario: Run without a key
- **GIVEN** the synthetic sample file of the objective-parsing spec and no Anthropic key
- **WHEN** the user runs the program
- **THEN** the exit code is 0
- **AND** the `objectives:` line contains `found 2`, `parsed 0` and `unavailable 2`
