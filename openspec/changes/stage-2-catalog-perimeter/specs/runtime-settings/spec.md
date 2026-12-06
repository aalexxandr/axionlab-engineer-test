# Spec Delta

## ADDED Requirements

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
