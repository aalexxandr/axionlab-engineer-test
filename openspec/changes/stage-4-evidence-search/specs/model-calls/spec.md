# Spec Delta

## ADDED Requirements

### Requirement: A shared part is cached by the model provider
Requests that share a long first part SHALL mark it for Anthropic's prompt cache, and it SHALL be byte-identical between them. The first of them SHALL be completed before the others are sent, so that the others read the cache. The disk cache key SHALL cover both parts.

#### Scenario: First request goes alone
- **GIVEN** `ESGCHECK_MAX_PARALLEL_REQUESTS=4` and three requests with one shared part
- **WHEN** they are sent with a transport that records how many requests are open at once
- **THEN** the first one is the only open request until it is answered

#### Scenario: Changed shared part
- **GIVEN** a request answered once
- **WHEN** one character of its shared part changes
- **THEN** the disk cache is missed

#### Scenario: First answer comes from the disk cache
- **GIVEN** the first of three requests is in the disk cache
- **WHEN** they are sent
- **THEN** the next uncached request goes alone and the last follows it

### Requirement: Prompt cache tokens are counted and priced
Tokens written to and read from the prompt cache SHALL be counted and priced at `model_cache_write_usd_per_mtok` and `model_cache_read_usd_per_mtok`. When a run has any, its `spend:` lines SHALL give them after the output tokens as `cache written <n>, cache read <n>`.

#### Scenario: Price with cache tokens
- **GIVEN** the default prices and an answer with 1000 input, 500 output, 100000 cache-written and 0 cache-read tokens
- **WHEN** the run finishes
- **THEN** the price of that answer is `$0.2570`

#### Scenario: No cache tokens
- **GIVEN** a run without prompt cache tokens
- **WHEN** it finishes
- **THEN** its `spend:` lines have the same form as before

### Requirement: Evidence requests may give long answers
Evidence requests SHALL use `evidence_max_tokens`, `evidence_timeout_seconds` and `evidence_effort` instead of the general answer limit and timeout. An answer cut off by the limit SHALL be an error that names `ESGCHECK_EVIDENCE_MAX_TOKENS`.

#### Scenario: Cut-off evidence answer
- **GIVEN** a model whose evidence answer stops at the token limit
- **WHEN** the evidence is extracted
- **THEN** the objective is `unavailable` with a cause that names `ESGCHECK_EVIDENCE_MAX_TOKENS`
