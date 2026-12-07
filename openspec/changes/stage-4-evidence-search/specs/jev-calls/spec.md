# Spec Delta

## Purpose

Defines how the system calls Jev, the independent second model: which version, over what text, how answers are cached, and how failures, a missing key, size limits and spend are handled.

## ADDED Requirements

### Requirement: Questions go over original document text
A Jev request SHALL use the pinned `jev_version`, SHALL give as state the extracted text of the document with its addresses, and SHALL ask yes/no questions taken from the parsed objective. No summary or answer of the main model SHALL be part of the request. The answer to a question is the probability of yes, from 0 to 1.

#### Scenario: Request content
- **GIVEN** a CSV document and the question `Does this document report reused water for 2022?`
- **WHEN** Jev is asked with a recording transport
- **THEN** the request has the version `jev-1.14.0`, the rows of the file as state and that question
- **AND** it holds neither the catalogue summary nor any extracted fact

#### Scenario: Malformed answer
- **GIVEN** an answer that lacks one of the questions or gives it a probability of `1.7`
- **WHEN** Jev is asked
- **THEN** the document is not checked by Jev

### Requirement: Large inputs are split
A document longer than `jev_max_state_chars` SHALL be split between pages or rows into several states, and a question holds for the document when it holds for any of them. Questions SHALL be split over several requests so that a request stays within `jev_max_request_chars`.

#### Scenario: Long document
- **GIVEN** `jev_max_state_chars` is `1000` and a document of ten rows of 200 characters each
- **WHEN** Jev is asked
- **THEN** three requests are sent, no row is cut, and answers `0.1`, `0.8`, `0.2` give the document `0.8`

### Requirement: Jev answers are cached by content
The cache key SHALL cover the Jev version, the state and the questions, and no file name. A cached answer SHALL be used without a request.

#### Scenario: Second run
- **GIVEN** a document asked once
- **WHEN** it is asked again with the same questions
- **THEN** no request is sent

### Requirement: Jev failures never stop the run
Rate limits, overload, server and connection errors SHALL be retried up to `model_max_retries` times by the system alone. A rejected key SHALL stop further Jev requests. A missing key SHALL send nothing. In each case the result is "not checked", never "no".

#### Scenario: Overload then success
- **GIVEN** a Jev that answers 529 once and then normally
- **WHEN** it is asked
- **THEN** two requests are sent and the answer is used

#### Scenario: Rejected key
- **GIVEN** a Jev that answers 401 and three documents asked one at a time
- **WHEN** they are asked
- **THEN** exactly one request is sent and none is checked
- **AND** the key value is not in the log

### Requirement: Jev requests count against the run limits
Every Jev request, retries included, SHALL count towards `max_model_requests`, and its input tokens, priced at `jev_input_usd_per_mtok`, towards `max_run_cost_usd`. The `spend:` lines SHALL include them under the name `jev`.

#### Scenario: Limit zero
- **GIVEN** `ESGCHECK_MAX_MODEL_REQUESTS=0` and a question not in the cache
- **WHEN** Jev is asked
- **THEN** nothing is sent and the document is not checked

#### Scenario: Price
- **GIVEN** the default price and an answer reporting 100000 input tokens
- **WHEN** the run finishes
- **THEN** there is a `spend:` line for `jev` with `requests 1` and `cost about $0.0042`
