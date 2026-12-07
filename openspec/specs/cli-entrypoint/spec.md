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
- **AND** no model request about the data room is sent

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

### Requirement: The run reports its spend
Before it ends, a run SHALL log one `spend:` line with the requests sent, the input and output tokens, the estimated cost in US dollars and the number of requests refused by a limit, and one further `spend:` line for each prompt that was requested.

#### Scenario: Totals of a run
- **GIVEN** the default prices, an Anthropic key and a model that answers every request with 1000 input and 500 output tokens, in a run that sends 2 requests
- **WHEN** the run finishes
- **THEN** the log has a line with `spend: requests 2, input tokens 2000, output tokens 1000, cost about $0.0140, refused 0`

#### Scenario: Per prompt
- **GIVEN** a run that sends one request with each of two prompts
- **WHEN** the run finishes
- **THEN** there is one `spend:` line naming each of the two prompt versions with `requests 1`

#### Scenario: No key
- **GIVEN** no Anthropic key
- **WHEN** the run finishes
- **THEN** the log has `spend: requests 0` with `cost about $0.0000`

### Requirement: A limit does not fail the run
A run that reaches a request or cost limit SHALL finish like a run with unavailable answers: it writes the output CSV, reports its spend and ends with exit code 0.

#### Scenario: Run stopped by the limit
- **GIVEN** `ESGCHECK_MAX_MODEL_REQUESTS=0`, an Anthropic key, one document and an objectives file with one objective
- **WHEN** the command is run with an empty cache
- **THEN** it ends with exit code 0 and the output CSV has its header
- **AND** the `spend:` line shows `requests 0` and a `refused` number above 0
