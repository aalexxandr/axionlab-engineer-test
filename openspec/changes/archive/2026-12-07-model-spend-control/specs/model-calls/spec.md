# Spec Delta

## ADDED Requirements

### Requirement: Usage of every answer is counted and priced
The system SHALL add up the input and output tokens of every answer the model gave, also of an answer that is then discarded, and SHALL estimate its price from the price settings: those of the scan model for a scan request, those of the main model for a text request. It SHALL log one line per answer with the prompt version, both token numbers and the price. An answer from the cache costs nothing.

#### Scenario: Price of a text answer
- **GIVEN** the default prices and a model that reports 1000 input and 500 output tokens for a card request
- **WHEN** one document is catalogued
- **THEN** the log has a line with `input tokens 1000`, `output tokens 500` and `$0.0070` for that request

#### Scenario: Price of a scan answer
- **GIVEN** the default prices and a model that reports 10000 input and 2000 output tokens for a scanned page
- **WHEN** the page is transcribed
- **THEN** the logged price is `$0.0020`

#### Scenario: Cut-off answer
- **GIVEN** a model whose answer stops at the token limit after 1000 input and 500 output tokens
- **WHEN** a page is transcribed
- **THEN** the page is not recognised
- **AND** the run's totals include 1000 input and 500 output tokens

#### Scenario: Failed request
- **GIVEN** a model that answers 529 once and then normally with 1000 input and 500 output tokens
- **WHEN** a page is transcribed
- **THEN** the totals show 2 requests, 1000 input tokens and 500 output tokens

#### Scenario: Cached answer
- **GIVEN** a page already in the cache
- **WHEN** it is extracted again
- **THEN** the totals show 0 requests and `$0.0000`

### Requirement: Request limit per run
The system SHALL send at most `max_model_requests` requests in one run, retries and repeated requests included, also when requests run in parallel. A request that would exceed the limit SHALL NOT be sent; its result SHALL be unavailable with a cause that names `ESGCHECK_MAX_MODEL_REQUESTS`. The log SHALL have one warning for the run. Cached answers SHALL still be used.

#### Scenario: Limit reached
- **GIVEN** `ESGCHECK_MAX_MODEL_REQUESTS=2`, `ESGCHECK_MAX_PARALLEL_REQUESTS=1` and three documents
- **WHEN** the data room is catalogued
- **THEN** exactly 2 requests are sent and the third card is `unavailable`
- **AND** the log has exactly one warning that names `ESGCHECK_MAX_MODEL_REQUESTS`

#### Scenario: Parallel requests
- **GIVEN** `ESGCHECK_MAX_MODEL_REQUESTS=3`, `ESGCHECK_MAX_PARALLEL_REQUESTS=4` and six documents
- **WHEN** the data room is catalogued
- **THEN** exactly 3 requests are sent

#### Scenario: A retry counts
- **GIVEN** `ESGCHECK_MAX_MODEL_REQUESTS=1` and a model that answers 529
- **WHEN** a page is transcribed
- **THEN** exactly 1 request is sent and the page is not recognised, with a cause that names `ESGCHECK_MAX_MODEL_REQUESTS`

#### Scenario: Limit zero
- **GIVEN** `ESGCHECK_MAX_MODEL_REQUESTS=0`, one scanned page in the cache and one that is not
- **WHEN** the data room is extracted
- **THEN** no request is sent, the cached page has its text and the other page is not recognised

### Requirement: Cost limit per run
The system SHALL send no further request once the estimated cost of the run has reached `max_run_cost_usd`. Requests already sent are completed and counted, so a run can end above the limit by what they cost. A refused request SHALL be unavailable with a cause that names `ESGCHECK_MAX_RUN_COST_USD`, with one warning for the run.

#### Scenario: Cost limit reached
- **GIVEN** `ESGCHECK_MAX_RUN_COST_USD=0.01`, `ESGCHECK_MAX_PARALLEL_REQUESTS=1`, three documents and a model whose every answer costs `$0.0070`
- **WHEN** the data room is catalogued
- **THEN** exactly 2 requests are sent and the third card is `unavailable`
- **AND** the log has exactly one warning that names `ESGCHECK_MAX_RUN_COST_USD`

#### Scenario: Cost limit zero
- **GIVEN** `ESGCHECK_MAX_RUN_COST_USD=0` and a scanned page that is not in the cache
- **WHEN** it is extracted
- **THEN** no request is sent
