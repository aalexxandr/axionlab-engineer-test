## MODIFIED Requirements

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
