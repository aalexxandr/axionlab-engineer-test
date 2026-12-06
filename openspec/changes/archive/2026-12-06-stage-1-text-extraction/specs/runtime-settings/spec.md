# Spec Delta

## ADDED Requirements

### Requirement: Extraction defaults live in settings
The system SHALL provide these settings with these defaults: scan render resolution `200` dpi; minimum text-layer characters for a text page `20`; OCR prompt version `ocr_page_v1`; extra attempts on temporary model errors `3`.

#### Scenario: Extraction defaults without any override
- **GIVEN** an environment with no `ESGCHECK_*` variables
- **WHEN** the settings are loaded
- **THEN** the scan render resolution is `200` and the minimum text-layer characters is `20`
- **AND** the OCR prompt version is `ocr_page_v1` the model retries are `3`, the largest page image is `7000000` bytes and `8000` pixels on its longest side, the longest model answer is `8192` tokens and the model timeout is `120` seconds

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
