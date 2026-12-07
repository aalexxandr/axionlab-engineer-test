# Spec Delta

## ADDED Requirements

### Requirement: The run searches the evidence
After the objectives are parsed and before the CSV is written, the system SHALL search the evidence of every parsed objective and run the absence check. It SHALL log one `evidence:` line with the objectives searched and unavailable, facts kept and discarded, absence results, calls and cache hits, and for each objective and year its documents with addresses and its elements without proof. The CSV SHALL still hold only its header.

#### Scenario: Run with recorded answers
- **GIVEN** a synthetic objectives file, a data room with one CSV, recorded model and Jev answers and both keys
- **WHEN** the user runs `python -m esgcheck objectives.md room/ out.csv`
- **THEN** the exit code is 0, the error output has an `evidence:` line after the `objectives:` line
- **AND** it has a line with `objective=7` and `year=2022` that names the CSV and the row of the fact
- **AND** `out.csv` contains exactly the header line

#### Scenario: No keys
- **GIVEN** no Anthropic key and no TypeSafe key
- **WHEN** the user runs the program
- **THEN** the exit code is 0 and nothing is sent

#### Scenario: Second run
- **GIVEN** a run that finished with recorded answers
- **WHEN** the command is run again
- **THEN** the `evidence:` line shows `calls 0` and the same facts
