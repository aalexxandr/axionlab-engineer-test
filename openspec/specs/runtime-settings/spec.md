# runtime-settings Specification

## Purpose

Defines where model IDs, thresholds, caps and API keys live, how they are loaded and what happens when a key is missing, so that no stage hard-codes them and the program still runs without optional services.

## Requirements

### Requirement: Defaults live in settings
The system SHALL provide these settings with these defaults: model ID `claude-sonnet-5-5`; Jev version `jev-1.14.0`; Jev upper threshold `0.7`; Jev lower threshold `0.3`; candidate fragment cap per condition `15`; confidence cap for a conclusion based on absence `0.75`; confidence cap when Jev is not available `0.6`; cache folder `.cache`; maximum parallel model requests `4`.

#### Scenario: Defaults without any override
- **GIVEN** an environment with no `ESGCHECK_*` variables
- **WHEN** the settings are loaded
- **THEN** the model ID is `claude-sonnet-5-5`
- **AND** the Jev upper and lower thresholds are `0.7` and `0.3`
- **AND** the candidate cap is `15`, the absence cap is `0.75` and the no-Jev cap is `0.6`
- **AND** the cache folder is `.cache` and the parallel limit is `4`
- **AND** the Jev version is `jev-1.14.0`

### Requirement: Overrides from the environment
The system SHALL let the environment variable `ESGCHECK_<SETTING>` (setting name in upper case) override the default of a setting, and SHALL reject an override that cannot be read as the setting's type or that breaks a range rule.

#### Scenario: Valid override
- **GIVEN** the environment variable `ESGCHECK_CANDIDATE_CAP=20`
- **WHEN** the settings are loaded
- **THEN** the candidate cap is `20`

#### Scenario: Override in the .env file
- **GIVEN** a `.env` file with the line `ESGCHECK_CANDIDATE_CAP=7` and no such variable in the environment
- **WHEN** the settings are loaded
- **THEN** the candidate cap is `7`
- **AND** with the environment variable `ESGCHECK_CANDIDATE_CAP=9` the candidate cap is `9`

#### Scenario: Empty override
- **GIVEN** the environment variable `ESGCHECK_CANDIDATE_CAP=` (empty)
- **WHEN** the settings are loaded
- **THEN** the candidate cap is the default `15`

#### Scenario: Value of the wrong type
- **GIVEN** the environment variable `ESGCHECK_CANDIDATE_CAP=many`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 1
- **AND** the error output starts with `error:` and names `ESGCHECK_CANDIDATE_CAP`

#### Scenario: Thresholds out of order
- **GIVEN** `ESGCHECK_JEV_LOWER_THRESHOLD=0.8` and the default upper threshold `0.7`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 1
- **AND** the error output says that the lower threshold must be below the upper threshold

#### Scenario: Probability out of range
- **GIVEN** `ESGCHECK_JEV_UPPER_THRESHOLD=1.5`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_JEV_UPPER_THRESHOLD`

### Requirement: Jev version is pinned
The system SHALL accept as the Jev version only a versioned identifier of the form `jev-<major>.<minor>.<patch>` and SHALL reject moving aliases such as `jev-latest` and `jev-preview`, so that two runs use the same model.

#### Scenario: Another pinned version
- **GIVEN** the environment variable `ESGCHECK_JEV_VERSION=jev-1.13.0`
- **WHEN** the settings are loaded
- **THEN** the Jev version is `jev-1.13.0`

#### Scenario: Alias rejected
- **GIVEN** the environment variable `ESGCHECK_JEV_VERSION=jev-latest`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 1
- **AND** the error output starts with `error:`, names `ESGCHECK_JEV_VERSION` and says that a pinned version such as `jev-1.14.0` is required

#### Scenario: Malformed version
- **GIVEN** the environment variable `ESGCHECK_JEV_VERSION=jev-1.14`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_JEV_VERSION`

### Requirement: Keys from the environment
The system SHALL read `ANTHROPIC_API_KEY` and `TYPESAFE_API_KEY` from the process environment, and from a `.env` file in the current folder when it exists; a value in the process environment SHALL win over `.env`. An empty value counts as missing.

#### Scenario: Key only in .env
- **GIVEN** a `.env` file with the line `ANTHROPIC_API_KEY=test-key-1` and no such variable in the environment
- **WHEN** the settings are loaded
- **THEN** the Anthropic key is `test-key-1`

#### Scenario: Environment wins over .env
- **GIVEN** `.env` with `ANTHROPIC_API_KEY=from-file` and the environment variable `ANTHROPIC_API_KEY=from-env`
- **WHEN** the settings are loaded
- **THEN** the Anthropic key is `from-env`

#### Scenario: Empty value
- **GIVEN** the environment variable `TYPESAFE_API_KEY=` (empty)
- **WHEN** the settings are loaded
- **THEN** the Jev key is reported as not available

#### Scenario: Empty environment value falls back to .env
- **GIVEN** the environment variable `TYPESAFE_API_KEY=` (empty) and a `.env` line `TYPESAFE_API_KEY=from-file`
- **WHEN** the settings are loaded
- **THEN** the Jev key is `from-file`

#### Scenario: .env is not valid UTF-8
- **GIVEN** a `.env` file whose bytes are not valid UTF-8
- **WHEN** the user runs the stub run
- **THEN** the exit code is 1
- **AND** the error output starts with `error:`, names the `.env` file and says it is not valid UTF-8 text
- **AND** the output contains no traceback and none of the file's content

#### Scenario: Line without a name in .env
- **GIVEN** a `.env` file whose only line is `abc123` with no `=`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 0
- **AND** the error output contains a warning that the line in `.env` was ignored
- **AND** the warning does not contain the text `abc123`

### Requirement: Missing keys never stop the run
The system SHALL treat a missing key as "not available", report which keys are available in the log without printing their values, and run the stub to completion.

#### Scenario: No keys at all
- **GIVEN** an environment with neither key and no `.env`
- **WHEN** the user runs the stub run
- **THEN** the exit code is 0
- **AND** the error output says that the Anthropic key and the Jev key are not available

#### Scenario: Keys never printed
- **GIVEN** `ANTHROPIC_API_KEY=secret-value-1` and `TYPESAFE_API_KEY=secret-value-2`
- **WHEN** the user runs the stub run
- **THEN** neither `secret-value-1` nor `secret-value-2` appears in the standard output or the standard error
- **AND** the error output says that both keys are available

### Requirement: Extraction defaults live in settings
The system SHALL provide these settings with these defaults: scan render resolution `200` dpi; minimum text-layer characters for a text page `20`; scan transcription model `claude-haiku-5-5`; OCR prompt version `ocr_page_v2`; extra attempts on temporary model errors `3`.

#### Scenario: Extraction defaults without any override
- **GIVEN** an environment with no `ESGCHECK_*` variables
- **WHEN** the settings are loaded
- **THEN** the scan render resolution is `200` and the minimum text-layer characters is `20`
- **AND** the scan transcription model is `claude-haiku-5-5` and the OCR prompt version is `ocr_page_v2`
- **AND** the model retries are `3`, the largest page image is `7000000` bytes and `8000` pixels on its longest side, the longest model answer is `8192` tokens and the model timeout is `120` seconds

#### Scenario: The scan model is overridden on its own
- **GIVEN** `ESGCHECK_OCR_MODEL_ID=claude-scan-model` and `ESGCHECK_MODEL_ID=claude-test-model`
- **WHEN** the settings are loaded
- **THEN** the scan transcription model is `claude-scan-model` and the general model is `claude-test-model`

### Requirement: Extraction settings are validated
The system SHALL accept `ESGCHECK_SCAN_DPI` only as a whole number from 72 to 600, `ESGCHECK_SCAN_MIN_CHARS` and `ESGCHECK_MODEL_MAX_RETRIES` only as whole numbers from 0, and `ESGCHECK_OCR_PROMPT_VERSION` only as the name of an existing prompt file.

#### Scenario: Resolution out of range
- **GIVEN** `ESGCHECK_SCAN_DPI=5000`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output starts with `error:` and names `ESGCHECK_SCAN_DPI`

#### Scenario: No retries
- **GIVEN** `ESGCHECK_MODEL_MAX_RETRIES=0`
- **WHEN** the settings are loaded
- **THEN** the model retries are `0`

#### Scenario: Negative value
- **GIVEN** `ESGCHECK_SCAN_MIN_CHARS=-1`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_SCAN_MIN_CHARS`

#### Scenario: Unknown prompt version
- **GIVEN** `ESGCHECK_OCR_PROMPT_VERSION=ocr_page_v99`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_OCR_PROMPT_VERSION`

### Requirement: Image and model limits are validated
The system SHALL accept `ESGCHECK_SCAN_MAX_IMAGE_BYTES` only as a whole number from 10000 to 7500000 (the API allows 10 MB of base64, about 7.5 MB of bytes), `ESGCHECK_SCAN_MAX_EDGE` only as a whole number from 500 to 8000 (the API allows 8000 pixels), `ESGCHECK_MODEL_MAX_TOKENS` only as a whole number from 256 to 64000, and `ESGCHECK_MODEL_TIMEOUT_SECONDS` only as a whole number from 5 to 3600.

#### Scenario: Model limit out of range
- **GIVEN** `ESGCHECK_MODEL_MAX_TOKENS=100`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_MODEL_MAX_TOKENS`

### Requirement: Catalogue and perimeter defaults live in settings
The system SHALL provide these settings with these defaults:

| Setting | Default |
|---|---|
| card prompt version | `catalogue_card_v1` |
| company prompt version | `catalogue_company_v1` |
| unreadable-file prompt version | `catalogue_file_name_v1` |
| perimeter prompt version | `perimeter_v1` |
| largest input of one card request | `120000` characters |
| largest input of the perimeter request | `400000` characters |

#### Scenario: Defaults without any override
- **GIVEN** an environment with no `ESGCHECK_*` variables
- **WHEN** the settings are loaded
- **THEN** the card, company, unreadable-file and perimeter prompt versions are `catalogue_card_v1`, `catalogue_company_v1`, `catalogue_file_name_v1` and `perimeter_v1`
- **AND** the card input limit is `120000` and the perimeter input limit is `400000`

### Requirement: Catalogue and perimeter settings are validated
The system SHALL accept as each new prompt version only the name of an existing prompt file. `ESGCHECK_CATALOGUE_MAX_INPUT_CHARS` and `ESGCHECK_PERIMETER_MAX_INPUT_CHARS` SHALL be accepted only as whole numbers from 1000 to 2000000.

#### Scenario: Unknown card prompt
- **GIVEN** `ESGCHECK_CATALOGUE_CARD_PROMPT_VERSION=catalogue_card_v99`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output starts with `error:` and names `ESGCHECK_CATALOGUE_CARD_PROMPT_VERSION`

#### Scenario: Prompt name with a path
- **GIVEN** `ESGCHECK_PERIMETER_PROMPT_VERSION=../secret`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_PERIMETER_PROMPT_VERSION`

#### Scenario: Input limit too small
- **GIVEN** `ESGCHECK_CATALOGUE_MAX_INPUT_CHARS=10`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_CATALOGUE_MAX_INPUT_CHARS`

#### Scenario: Input limit not a number
- **GIVEN** `ESGCHECK_PERIMETER_MAX_INPUT_CHARS=lots`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_PERIMETER_MAX_INPUT_CHARS`

### Requirement: Objective parsing defaults live in settings
The system SHALL provide these settings with these defaults:

| Setting | Default |
|---|---|
| objective parse prompt version | `objective_parse_v2` |
| objectives split prompt version | `objectives_split_v1` |
| largest input of one objectives request | `60000` characters |
| keyword languages | `en, nl, fr` |
| default data years | `2024, 2025` |
| longest Jev question | `300` characters |

#### Scenario: Defaults without any override
- **GIVEN** an environment with no `ESGCHECK_*` variables
- **WHEN** the settings are loaded
- **THEN** the parse and split prompt versions are `objective_parse_v2` and `objectives_split_v1`
- **AND** the objectives input limit is `60000`, the keyword languages are `en, nl, fr`, the default data years are `2024, 2025` and the longest Jev question is `300`

#### Scenario: Lists from the environment
- **GIVEN** `ESGCHECK_KEYWORD_LANGUAGES=en, de` and `ESGCHECK_DEFAULT_DATA_YEARS=2023,2022`
- **WHEN** the settings are loaded
- **THEN** the keyword languages are `en, de` and the default data years are `2022, 2023`

### Requirement: Objective parsing settings are validated
The system SHALL accept as each new prompt version only the name of an existing prompt file. `ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS` SHALL be a whole number from 1000 to 2000000 and `ESGCHECK_JEV_QUESTION_MAX_CHARS` a whole number from 20 to 2000. `ESGCHECK_KEYWORD_LANGUAGES` SHALL be a comma-separated list of distinct two-letter lower-case codes. `ESGCHECK_DEFAULT_DATA_YEARS` SHALL be a comma-separated list of distinct years from 1900 to 2100.

#### Scenario: Unknown parse prompt
- **GIVEN** `ESGCHECK_OBJECTIVE_PARSE_PROMPT_VERSION=objective_parse_v99`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output starts with `error:` and names `ESGCHECK_OBJECTIVE_PARSE_PROMPT_VERSION`

#### Scenario: Language code too long
- **GIVEN** `ESGCHECK_KEYWORD_LANGUAGES=en,dutch`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_KEYWORD_LANGUAGES`

#### Scenario: Repeated language
- **GIVEN** `ESGCHECK_KEYWORD_LANGUAGES=en,nl,en`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_KEYWORD_LANGUAGES`

#### Scenario: Year that is not a year
- **GIVEN** `ESGCHECK_DEFAULT_DATA_YEARS=2024,25`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_DEFAULT_DATA_YEARS`

#### Scenario: Question limit too small
- **GIVEN** `ESGCHECK_JEV_QUESTION_MAX_CHARS=5`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_JEV_QUESTION_MAX_CHARS`

#### Scenario: Input limit not a number
- **GIVEN** `ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS=many`
- **WHEN** the user runs the program
- **THEN** the exit code is 1
- **AND** the error output names `ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS`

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
