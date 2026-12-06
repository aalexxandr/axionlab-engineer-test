# Spec Delta

## ADDED Requirements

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
