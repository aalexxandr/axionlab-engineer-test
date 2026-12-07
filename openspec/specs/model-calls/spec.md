# model-calls Specification

## Purpose

Defines how the system calls Claude Sonnet: which model it uses, how answers are cached on disk by content, how failures and a missing key are handled, so that every stage that needs the model behaves the same way and repeated runs cost nothing.

## Requirements

### Requirement: Model and prompt come from settings and files
The system SHALL send every scan transcription request with the OCR model ID from the settings and with a prompt read from a versioned prompt file; the prompt version SHALL be part of the request record in the log.

#### Scenario: Overridden model ID
- **GIVEN** `ESGCHECK_OCR_MODEL_ID=claude-test-model` and an Anthropic key
- **WHEN** a scanned page is transcribed
- **THEN** the request is sent with the model `claude-test-model`

#### Scenario: The general model does not change the scan model
- **GIVEN** `ESGCHECK_MODEL_ID=other-model` and `ESGCHECK_OCR_MODEL_ID=scan-model`
- **WHEN** a scanned page is transcribed
- **THEN** the request is sent with the model `scan-model`

### Requirement: Limits come from settings
The system SHALL send every request with the answer limit `model_max_tokens` and SHALL wait for an answer at most `model_timeout_seconds`; an answer cut off by the limit SHALL be an error, never text.

#### Scenario: Answer limit from settings
- **GIVEN** `ESGCHECK_MODEL_MAX_TOKENS=1234`
- **WHEN** a scanned page is transcribed
- **THEN** the request is sent with the limit `1234`

#### Scenario: Answer cut off
- **GIVEN** a model whose answer stops because of the token limit
- **WHEN** a page is transcribed
- **THEN** the page is not recognised, the answer is not cached and the cause says that the answer was cut off

### Requirement: Answers are cached by content
The system SHALL store each successful answer in the cache folder under a key computed from the model ID, the prompt version and the bytes of the input, and SHALL reuse it on the next request with the same key without calling the model. File names and modification times SHALL NOT be part of the key.

#### Scenario: Second run uses the cache
- **GIVEN** a scanned page transcribed once
- **WHEN** the same data room is extracted again
- **THEN** no model call is made and the unit text is the same

#### Scenario: Renamed file uses the cache
- **GIVEN** a scanned PDF transcribed once as `a.pdf`
- **WHEN** the same bytes are extracted as `b.pdf`
- **THEN** no model call is made

#### Scenario: New model ID misses the cache
- **GIVEN** a scanned page transcribed with model ID `m1`
- **WHEN** it is extracted again with model ID `m2`
- **THEN** one model call is made

#### Scenario: Deeply nested cache entry
- **GIVEN** a cache entry whose file holds 100 000 opening brackets
- **WHEN** the page is extracted again
- **THEN** the entry is treated as damaged (a `warning:` line), the model is called and the run goes on

#### Scenario: Damaged cache entry
- **GIVEN** a cache entry for a page whose file holds the text `{broken`
- **WHEN** the page is extracted again
- **THEN** the model is called again and the entry is replaced
- **AND** the log has a `warning:` line about the damaged cache entry

### Requirement: Failed answers are not cached
The system SHALL NOT store an error or an empty answer in the cache.

#### Scenario: Error then success
- **GIVEN** a first run in which the model answered with an error
- **WHEN** the data room is extracted again and the model answers normally
- **THEN** the model is called and its answer is used

### Requirement: Retries on temporary errors
The system SHALL retry a request that fails with a rate limit (429), an overload (529), a server error (5xx) or a connection error, with growing waits, up to the setting `model_max_retries` extra attempts, and SHALL not retry other errors.

#### Scenario: One overload then success
- **GIVEN** a model that answers 529 once and then normally
- **WHEN** a page is transcribed
- **THEN** the answer is used and two requests were sent

#### Scenario: Empty answer
- **GIVEN** a model that answers with only white space
- **WHEN** a page is transcribed
- **THEN** the page is not recognised and nothing is cached

#### Scenario: Rejected key stops later requests
- **GIVEN** a model that answers 401 to the first request
- **WHEN** a second page is transcribed in the same run
- **THEN** no second request is sent and the cause again says that the key was rejected

#### Scenario: Rejected key
- **GIVEN** a model that answers 401
- **WHEN** a page is transcribed
- **THEN** exactly one request is sent and the page is not recognised
- **AND** the error recorded for the file says that the key was rejected

### Requirement: Missing key means the model is unavailable
The system SHALL make no model request when there is no Anthropic key and SHALL report the result as unavailable, never as an empty answer.

#### Scenario: No key
- **GIVEN** no Anthropic key
- **WHEN** a scanned page is extracted
- **THEN** no request is sent and the page has the flag `not_recognized`

### Requirement: Keys stay secret
The system SHALL NOT write an API key into cache files or into the log.

#### Scenario: Key not in the cache
- **GIVEN** `ANTHROPIC_API_KEY=secret-value-3` and a transcribed page
- **WHEN** the cache folder is searched for `secret-value-3`
- **THEN** it is not found

### Requirement: Calls are counted
The system SHALL count the model requests actually sent and the answers served from the cache, and SHALL include both numbers in the extraction report line as `calls <n>` and `cached <n>`.

#### Scenario: Counts after a cached run
- **GIVEN** a data room with two scanned pages already in the cache
- **WHEN** it is extracted again
- **THEN** the report line contains `calls 0` and `cached 2`

### Requirement: Text requests use the main model
The system SHALL send every text request (catalogue cards, company identification, perimeter) with the main model ID `model_id` from the settings. The request SHALL carry a prompt read from a versioned prompt file and a JSON schema for the answer.

#### Scenario: Main model for a card
- **GIVEN** `ESGCHECK_MODEL_ID=text-model` and `ESGCHECK_OCR_MODEL_ID=scan-model`
- **WHEN** a document is catalogued
- **THEN** the card request is sent with the model `text-model`

#### Scenario: Schema is sent
- **WHEN** a document is catalogued with a recording transport
- **THEN** the request carries a JSON schema for the card answer

### Requirement: Structured answers are checked before use
The system SHALL check every answer to a text request: valid JSON, the schema, and the caller's rules. An answer that fails SHALL be retried once, with the problems named in the request. An answer that fails twice SHALL be unavailable. An answer that fails the check SHALL NOT be stored in the cache.

#### Scenario: Invalid answer not cached
- **GIVEN** a model that answers a card request with `{"oops": 1}` twice
- **WHEN** the data room is catalogued twice
- **THEN** the second run sends the requests again

#### Scenario: Valid answer after retry is cached
- **GIVEN** a model whose first answer is not JSON and whose second answer is a valid card
- **WHEN** the data room is catalogued twice
- **THEN** the second run sends no card request

### Requirement: Text cache key covers the whole request
The system SHALL compute the cache key of a text request from these parts, and from nothing else:
- the model ID;
- the prompt version;
- the prompt text;
- the JSON schema;
- the input text.

A change in any of these SHALL miss the cache. File names and modification times SHALL NOT be part of the key.

#### Scenario: Same document, different name
- **GIVEN** a document catalogued once as `a.csv`
- **WHEN** the same bytes are catalogued as `b.csv`
- **THEN** no card request is sent

#### Scenario: Edited document text
- **GIVEN** a CSV catalogued once
- **WHEN** one of its values is changed and the data room is catalogued again
- **THEN** one card request is sent for it

### Requirement: Parallel requests within the limit
The system SHALL send independent text requests in parallel, never more at once than `max_parallel_requests`. Call and cache counts SHALL be exact under parallel use.

#### Scenario: Limit respected
- **GIVEN** `ESGCHECK_MAX_PARALLEL_REQUESTS=2` and a data room of six documents
- **WHEN** the data room is catalogued with a transport that records how many requests are open at once
- **THEN** never more than 2 requests are open at once
- **AND** the catalogue line contains `calls 7` (six cards and one company request)

#### Scenario: Results do not depend on order
- **GIVEN** a transport that answers in a random order
- **WHEN** the data room is catalogued
- **THEN** each card holds the answer recorded for its own document

### Requirement: Rejected key stops text requests
The system SHALL send no further text requests in a run once the key was rejected, and SHALL treat each remaining request as unavailable with the cause `the Anthropic API key was rejected`.

#### Scenario: 401 on the first card
- **GIVEN** a model that answers 401 and a data room of three documents with `ESGCHECK_MAX_PARALLEL_REQUESTS=1`
- **WHEN** the data room is catalogued
- **THEN** exactly one request is sent and all three cards are `unavailable`
