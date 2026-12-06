# Spec Delta

## Purpose

Establishes which legal entities and sites were under the company's operational control on which dates, from legal and factual events in the documents rather than from the boundary the company declares, and records where the declared boundary differs.

## ADDED Requirements

### Requirement: Perimeter from structure documents
The system SHALL build the perimeter with one model request over the full text, with unit addresses, of every document whose card is `own` and has the structure flag. If no card qualifies, the perimeter SHALL be empty and a `warning:` line SHALL say so.

#### Scenario: Only own structure documents are sent
- **GIVEN** three cards:
  - `sale.pdf`: `own`, structure flag `true`;
  - `waste.xlsx`: `own`, structure flag `false`;
  - `other.pdf`: `other`, structure flag `true`
- **WHEN** the perimeter is built with a recording transport
- **THEN** the request text contains the text of `sale.pdf` and contains neither `waste.xlsx` nor `other.pdf`

#### Scenario: No structure documents
- **GIVEN** cards none of which has the structure flag
- **WHEN** the perimeter is built
- **THEN** no perimeter request is sent and the perimeter is empty
- **AND** the log has a `warning:` line saying that no document describes the company structure

### Requirement: Control periods with their events
The system SHALL record, for each entity or site, the start and end dates of operational control. Each date SHALL come with:
- the event behind it: `acquisition`, `incorporation`, `opening`, `sale`, `closure`, `transfer_of_control` or `other`;
- the document path, the unit address and a verbatim quote.

A missing start date SHALL mean control from before every year assessed; a missing end date SHALL mean control still ongoing.

#### Scenario: Site sold during a year
- **GIVEN** `sale.pdf`, whose page 2 reads `The transfer of the Kessel site to Varno BV closed on 14 May 2024.`
- **AND** a recorded perimeter answer:
  - entity `Kessel site`, start unknown, end `2024-05-14`, event `sale`;
  - quote `The transfer of the Kessel site to Varno BV closed on 14 May 2024.` at `page 2`
- **WHEN** the perimeter is built
- **THEN** the perimeter has `Kessel site` with control ending on `2024-05-14` by `sale`, sourced to `sale.pdf` `page 2`

#### Scenario: Closure of operations is not the end of control
- **GIVEN** a recorded answer with two events for `Kessel site`:
  - `closure` on `2023-11-30`, with a quote that says operations stopped;
  - `sale` on `2024-05-14`
- **AND** an end of control on `2024-05-14`
- **WHEN** the perimeter is built
- **THEN** control of `Kessel site` ends on `2024-05-14` and both events are kept

### Requirement: Perimeter quotes are checked
The system SHALL keep a perimeter event only when its quote is found in the cited unit of the cited document, after both texts are normalised: runs of white space become one space and letters become lower case. Dates and numbers inside the quote SHALL also match when written differently, through the value normal form. An event that fails the check SHALL be discarded and logged as a `warning:` line with the document and the address. An entity left without any event SHALL be dropped.

#### Scenario: Quote with different spacing and case
- **GIVEN** unit text `Sale  closed on\n14 May 2024`
- **AND** the quote `sale closed on 14 May 2024`
- **WHEN** the perimeter is built
- **THEN** the event is kept

#### Scenario: Invented quote
- **GIVEN** a recorded event whose quote `The site was sold in March 2024.` does not appear in `sale.pdf`
- **WHEN** the perimeter is built
- **THEN** the event is discarded and the log has a `warning:` line containing `sale.pdf`

#### Scenario: Quote at the wrong address
- **GIVEN** a quote that appears on `page 1` of `sale.pdf` but is cited at `page 2`
- **WHEN** the perimeter is built
- **THEN** the event is kept with the address corrected to `page 1`

#### Scenario: Document that was not sent
- **GIVEN** a recorded event that cites `invented.pdf`, which is not in the data room
- **WHEN** the perimeter is built
- **THEN** the event is discarded with a `warning:` line

### Requirement: Declared boundary is kept apart
The system SHALL record separately what the company declares as its reporting boundary. For each statement it keeps the entity or site, the years, `included` or `excluded`, the document, the address and a quote. Quotes SHALL be checked as for events. A declared boundary SHALL NOT change any control period.

#### Scenario: Declared exclusion does not shorten control
- **GIVEN** a control period for `Kessel site` ending on `2024-05-14`
- **AND** a declared statement `excluded` for `Kessel site` for the years `2024` and `2025`, with a checked quote
- **WHEN** the perimeter is built
- **THEN** control of `Kessel site` still ends on `2024-05-14`
- **AND** the declared statement is kept with its source

### Requirement: Per-year view
The system SHALL compute in code, for a given year, whether each entity or site was under operational control on at least one day. It SHALL also compute the first and last day of control within that year.

#### Scenario: Part of a year
- **GIVEN** `Kessel site` with control ending on `2024-05-14` and an unknown start
- **WHEN** the per-year view of `2024` is computed
- **THEN** `Kessel site` is under control from `2024-01-01` to `2024-05-14`

#### Scenario: Year after the sale
- **GIVEN** the same control period
- **WHEN** the per-year view of `2025` is computed
- **THEN** `Kessel site` is not under control in `2025`

#### Scenario: Acquisition during a year
- **GIVEN** `Lindau plant` with control starting on `2025-07-01` and no end
- **WHEN** the per-year view of `2025` is computed
- **THEN** `Lindau plant` is under control from `2025-07-01` to `2025-12-31`

### Requirement: Discrepancies are recorded
For each year that a declared statement names, the system SHALL compare the statement with the per-year view. It SHALL record a discrepancy in two cases:
- an `excluded` entity was under control on at least one day of that year;
- an `included` entity was under control on no day of it.

Each discrepancy SHALL be logged as a `warning:` line that names the entity, the year, the declared value and the control dates.

#### Scenario: Declared excluded, controlled for part of the year
- **GIVEN** `Kessel site` controlled until `2024-05-14` and declared `excluded` for `2024` and `2025`
- **WHEN** the discrepancies are computed
- **THEN** there is exactly one discrepancy: `Kessel site`, year `2024`, declared `excluded`, under control `2024-01-01` to `2024-05-14`
- **AND** there is none for `2025`

#### Scenario: Declared included, never controlled in the year
- **GIVEN** `Lindau plant` controlled from `2025-07-01` and declared `included` for `2024`
- **WHEN** the discrepancies are computed
- **THEN** there is one discrepancy for `Lindau plant`, year `2024`, declared `included`, not under control

#### Scenario: Entity only in the declared boundary
- **GIVEN** a declared statement `included` for `Orvel depot` for `2025` and no control period for `Orvel depot`
- **WHEN** the discrepancies are computed
- **THEN** there is no discrepancy, and the log has an `info:` line saying that `Orvel depot` has no control events

### Requirement: Self-declared basis is flagged
The system SHALL flag a control period `self_declared_basis` when every kept event behind it comes from documents whose card is `self_declared`. Such a period SHALL be kept.

#### Scenario: Period only from a questionnaire
- **GIVEN** a control period whose only event is quoted from a card marked `self_declared`
- **WHEN** the perimeter is built
- **THEN** the period has the flag `self_declared_basis`

### Requirement: Perimeter failures do not stop the run
If the perimeter request fails, or its answer fails the check twice, the system SHALL go on with an empty perimeter and log one `warning:` line with the cause. The same SHALL happen when there is no Anthropic key.

#### Scenario: No key
- **GIVEN** no Anthropic key
- **WHEN** the perimeter is built
- **THEN** no request is sent, the perimeter is empty and the log has a `warning:` line saying the perimeter was not built

#### Scenario: Invalid answer twice
- **GIVEN** a model that answers the perimeter request with `[]` twice
- **WHEN** the perimeter is built
- **THEN** the perimeter is empty and the log has a `warning:` line saying the answer did not pass the check

### Requirement: Perimeter input limit
The system SHALL NOT send a perimeter request longer than the setting `perimeter_max_input_chars`. When the structure documents exceed the limit, documents SHALL be left out whole, largest first, until the rest fits. Each one left out SHALL be named in a `warning:` line.

#### Scenario: Too many structure documents
- **GIVEN** `ESGCHECK_PERIMETER_MAX_INPUT_CHARS=5000`, a structure document `small.pdf` of 1000 characters and a structure document `big.xlsx` of 8000 characters
- **WHEN** the perimeter is built with a recording transport
- **THEN** the request contains `small.pdf` and not `big.xlsx`
- **AND** the log has a `warning:` line containing `big.xlsx`

### Requirement: Perimeter report
The system SHALL log one `info:` line that starts with `perimeter:` and holds:
- the number of entities and sites;
- the number of declared statements;
- the number of discarded events;
- the number of discrepancies.

#### Scenario: Report line
- **GIVEN** a perimeter with 2 entities, 1 declared statement, 1 discarded event and 1 discrepancy
- **WHEN** the perimeter is built
- **THEN** the log has an `info:` line containing `perimeter: entities 2`, `declared 1`, `discarded 1` and `discrepancies 1`
