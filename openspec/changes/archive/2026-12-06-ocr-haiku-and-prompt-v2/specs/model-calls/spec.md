## MODIFIED Requirements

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
