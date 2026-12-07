# Spec Delta

## ADDED Requirements

### Requirement: Spend limits and prices live in settings
The settings SHALL hold these defaults, each overridable as `ESGCHECK_<NAME>`: `max_model_requests` 500; `max_run_cost_usd` 5.00; `model_input_usd_per_mtok` 2.00 and `model_output_usd_per_mtok` 10.00 for the main model; `ocr_input_usd_per_mtok` 0.10 and `ocr_output_usd_per_mtok` 0.50 for the scan model. Prices are US dollars per million tokens.

#### Scenario: Defaults
- **WHEN** the settings are loaded with no override
- **THEN** the six settings have the values listed above

#### Scenario: Override a price
- **GIVEN** `ESGCHECK_MODEL_OUTPUT_USD_PER_MTOK=20` and a card answer with 1000 input and 500 output tokens
- **WHEN** the document is catalogued
- **THEN** the logged price is `$0.0120`

### Requirement: Spend settings are validated
A limit or a price that is not a finite number of zero or more SHALL stop the run before anything is sent, with exit code 1 and an `error:` line that names the variable. `max_model_requests` SHALL be a whole number.

#### Scenario: Bad values
- **GIVEN** `ESGCHECK_MAX_MODEL_REQUESTS=-1`, or `ESGCHECK_MAX_MODEL_REQUESTS=2.5`, or `ESGCHECK_MAX_RUN_COST_USD=nan`, or `ESGCHECK_OCR_INPUT_USD_PER_MTOK=free`
- **WHEN** the command is run
- **THEN** it ends with exit code 1 and the `error:` line names that variable
