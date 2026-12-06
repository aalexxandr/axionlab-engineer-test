# value-normalization Specification

## Purpose

Gives numbers, percentages and dates found in any text one normal form, so that a value written differently in a quote and in a document (grouping, decimal comma, month name) is recognised as the same value.

## Requirements

### Requirement: Numbers in normal form
The system SHALL find numbers in a text and return each with its position and its normal form: an optional minus sign, digits without grouping, and `.` as the decimal separator with no trailing zeros. Spaces (including non-breaking and thin spaces), `.` and `,` SHALL be accepted as group separators when the groups have three digits.

#### Scenario: Space-grouped integer
- **WHEN** the text `total 8 359 426 kWh` is normalised
- **THEN** one number with normal form `8359426` is found

#### Scenario: European decimal
- **WHEN** the text `1.234,50` is normalised
- **THEN** one number with normal form `1234.5` is found

#### Scenario: English decimal
- **WHEN** the text `1,234.5` is normalised
- **THEN** one number with normal form `1234.5` is found

#### Scenario: Decimal comma without grouping
- **WHEN** the text `12,5` is normalised
- **THEN** one number with normal form `12.5` is found

#### Scenario: Negative number
- **WHEN** the text `-3,20` is normalised
- **THEN** one number with normal form `-3.2` is found

### Requirement: Ambiguous numbers give both readings
The system SHALL return both readings for a number with a single `.` or `,` followed by exactly three digits and no other separator, because it can be a group or a decimal separator.

#### Scenario: Dot with three digits
- **WHEN** the text `1.234` is normalised
- **THEN** the number has the readings `1234` and `1.234`

#### Scenario: Comma with three digits
- **WHEN** the text `1,234` is normalised
- **THEN** the number has the readings `1234` and `1.234`

### Requirement: Dotted identifiers are not numbers
The system SHALL NOT read a token made of three or more digit groups that is not a valid grouping (for example `4.1.2` or `0.2.1.11`) as a number.

#### Scenario: Section number
- **WHEN** the text `see 4.1.2` is normalised
- **THEN** no number is found in `4.1.2`

### Requirement: Percentages
The system SHALL return a number followed by `%`, with or without a space before it, as a percentage whose normal form is the number's normal form followed by `%`.

#### Scenario: Percentage with a space and a decimal comma
- **WHEN** the text `61,5 %` is normalised
- **THEN** one percentage with normal form `61.5%` is found

#### Scenario: Plain number is not a percentage
- **WHEN** the text `61 employees` is normalised
- **THEN** a number `61` is found and no percentage

### Requirement: Dates in normal form
The system SHALL find dates and return them as `YYYY-MM-DD`: ISO dates, numeric day-first dates with `.`, `/` or `-` as separator, and dates with a month name in Dutch, French or English, including the forms `30 January 2026`, `January 30, 2026` and `1er mars 2025`. A day or month out of range SHALL not give a date.

#### Scenario: Day-first numeric date
- **WHEN** the text `signed 30.01.2026` is normalised
- **THEN** one date with normal form `2026-01-30` is found

#### Scenario: Dutch month name
- **WHEN** the text `15 maart 2025` is normalised
- **THEN** one date with normal form `2025-03-15` is found

#### Scenario: French month name with ordinal
- **WHEN** the text `1er mars 2025` is normalised
- **THEN** one date with normal form `2025-03-01` is found

#### Scenario: English month first
- **WHEN** the text `January 30, 2026` is normalised
- **THEN** one date with normal form `2026-01-30` is found

#### Scenario: ISO date
- **WHEN** the text `2026-01-30` is normalised
- **THEN** one date with normal form `2026-01-30` is found and no numbers

#### Scenario: Invalid date
- **WHEN** the text `31.13.2025` is normalised
- **THEN** no date is found

### Requirement: Same value, different writing
The system SHALL treat two writings as the same value when they share at least one normal form of the same kind (number, percentage, date).

#### Scenario: Grouped and plain number
- **WHEN** `8 359 426` is compared with `8359426`
- **THEN** they are the same value

#### Scenario: Date written two ways
- **WHEN** `30/01/2026` is compared with `30 januari 2026`
- **THEN** they are the same value

#### Scenario: Different values
- **WHEN** `12,5` is compared with `125`
- **THEN** they are not the same value
