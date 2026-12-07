# Spec Delta

## ADDED Requirements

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
