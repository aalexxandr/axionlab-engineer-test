# Spec Delta

## ADDED Requirements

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
