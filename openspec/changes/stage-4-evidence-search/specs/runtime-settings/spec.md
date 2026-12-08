# Spec Delta

## ADDED Requirements

### Requirement: Evidence search settings and their defaults
The settings SHALL hold these defaults, each overridable as `ESGCHECK_<NAME>`: `jev_absence_threshold` 0.3; `estimate_window_chars` 200; `evidence_max_dataroom_chars` 1200000; `evidence_max_tokens` 24000; `evidence_timeout_seconds` 600; `evidence_effort` `high`; `absence_batch_chars` 60000; `reread_max_input_chars` 200000; `jev_max_state_chars` 60000; `jev_max_request_chars` 150000.

#### Scenario: Defaults
- **WHEN** the settings are loaded with no override
- **THEN** the ten settings have the values listed above

### Requirement: Evidence prices, words and prompts live in settings
The settings SHALL also hold `jev_input_usd_per_mtok` 0.042, `model_cache_write_usd_per_mtok` 2.50, `model_cache_read_usd_per_mtok` 0.10, `estimate_markers` (estimate words in English, Dutch and French) and the prompt versions of this stage, each overridable as `ESGCHECK_<NAME>`.

#### Scenario: Override the markers
- **GIVEN** `ESGCHECK_ESTIMATE_MARKERS=guess,ruw`
- **WHEN** a row containing `ruw geteld` is quoted
- **THEN** the fact is marked as an estimate

### Requirement: Evidence settings are validated
A threshold outside 0 to 1, a size or limit that is not a positive whole number, an unknown effort level, an empty marker list or a missing prompt file SHALL stop the run before anything is sent, with exit code 1 and an `error:` line naming the variable.

#### Scenario: Bad values
- **GIVEN** `ESGCHECK_JEV_ABSENCE_THRESHOLD=2`, or `ESGCHECK_EVIDENCE_MAX_TOKENS=0`, or `ESGCHECK_EVIDENCE_EFFORT=extreme`, or `ESGCHECK_ESTIMATE_MARKERS=,`
- **WHEN** the command is run
- **THEN** it ends with exit code 1 and the `error:` line names that variable
