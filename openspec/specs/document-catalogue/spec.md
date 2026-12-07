# document-catalogue Specification

## Purpose

Describes every file of the data room before evidence is searched: what company it is about, who issued it, how reliable it is, which dates and period it covers and what it contains. Evidence search and the final status rules rely on these cards.

## Requirements

### Requirement: One card per extracted document
The system SHALL produce one card per document extracted in stage 1, from one model request that receives the document's full text with its unit addresses. A card SHALL hold the path, the subject entities, the issuer, the reliability type, the document date, the data period, the languages, a summary, the topics, a structure flag, the outline and the card status.

#### Scenario: Card from a recorded answer
- **GIVEN** a data room with `report.pdf`, whose one page reads `Brimlow NV annual waste report 2025`
- **AND** a recorded model answer with:
  - subject entities `["Brimlow NV"]` and issuer `Brimlow NV`;
  - reliability `primary_record`;
  - document date `2026-02-10` and data period `2025-01-01` to `2025-12-31`;
  - languages `["en"]`, topics `["waste"]` and structure flag `false`
- **WHEN** the data room is catalogued
- **THEN** the card of `report.pdf` has these values and the status `ok`

#### Scenario: The request carries addresses
- **GIVEN** a workbook `data.xlsx` with a sheet `S` whose row 4 has the business number `2.1.3`
- **WHEN** the data room is catalogued with a recording transport
- **THEN** the text sent for `data.xlsx` contains `S!4` and `2.1.3`

### Requirement: Reliability types
The system SHALL accept as the reliability type only `third_party`, `primary_record` or `self_declared`.
- `third_party`: the document is issued by a party independent of the company.
- `primary_record`: the company's own record, made in the course of business.
- `self_declared`: the company's own answers or statements made for investors, questionnaires or publicity.

#### Scenario: Unknown reliability value
- **GIVEN** a recorded answer with reliability `audited`, and then a corrected answer with `third_party`
- **WHEN** the document is catalogued
- **THEN** two requests are sent and the card's reliability is `third_party`

### Requirement: Document date and data period are separate
The system SHALL keep the document date and the data period as separate fields. Each SHALL be an ISO date or unknown, and a data period SHALL NOT start after it ends.

#### Scenario: Report written after its period
- **GIVEN** a recorded answer with document date `2026-03-01` and data period `2024-01-01` to `2024-12-31`
- **WHEN** the document is catalogued
- **THEN** the card's document date is `2026-03-01` and its period ends on `2024-12-31`

#### Scenario: Unknown document date
- **GIVEN** a recorded answer whose document date is `null`
- **WHEN** the document is catalogued
- **THEN** the card's document date is unknown and the card status is `ok`

#### Scenario: Period in the wrong order
- **GIVEN** a recorded answer with data period `2025-12-31` to `2025-01-01` and then the same answer with `null` dates in the retry
- **WHEN** the document is catalogued
- **THEN** two requests are sent and the card's period is unknown

#### Scenario: Date that is not a date
- **GIVEN** recorded answers whose document date is `31/02/2025` in both the first answer and the retry
- **WHEN** the document is catalogued
- **THEN** the card status is `unavailable` with the cause `the model answer did not pass the check`

### Requirement: Invalid answers are retried once
The system SHALL check every card answer: valid JSON, required fields, allowed values and valid dates. On a failed check it SHALL send one more request that names the problems. If that answer also fails, the card SHALL be `unavailable` and the run SHALL go on.

#### Scenario: Not JSON, then valid
- **GIVEN** a model that first answers `sorry, here it is:` and then a valid card
- **WHEN** the document is catalogued
- **THEN** the card status is `ok` and two requests were sent

#### Scenario: Not JSON twice
- **GIVEN** a model that answers `no` twice
- **WHEN** the data room of two documents is catalogued
- **THEN** that card is `unavailable`, the other card is `ok`
- **AND** the log has a `warning:` line with the path of the unavailable card

### Requirement: Outline of tables
The system SHALL give every workbook and CSV card an outline built by code. For each sheet it holds the name, the number of rows, whether it is hidden, and the first and last business number. The model SHALL only add section headings to the outline, each with the address where the section starts.

#### Scenario: Workbook outline
- **GIVEN** a workbook with:
  - a visible sheet `Main` of 40 rows with business numbers from `0.1` to `4.2.7`;
  - a hidden sheet `Notes` of 3 rows without business numbers
- **WHEN** the data room is catalogued
- **THEN** the outline lists `Main` with `40` rows, first `0.1` and last `4.2.7`
- **AND** it lists `Notes` with `3` rows, hidden

#### Scenario: Section headings from the model
- **GIVEN** a recorded answer with the section `Social` starting at `Main!12`
- **WHEN** the workbook is catalogued
- **THEN** the outline of `Main` holds the section `Social` at `Main!12`

#### Scenario: Section at an address that does not exist
- **GIVEN** a recorded answer with a section starting at `Main!999` in a sheet of 40 rows
- **WHEN** the workbook is catalogued
- **THEN** the section is dropped, the card status is `ok` and the log has a `warning:` line about the address

### Requirement: Large documents are shortened
The system SHALL NOT send a request for one card with more text than the setting `catalogue_max_input_chars`. A longer document SHALL be sent as its outline plus the beginning of each sheet or page range within the limit, and its card SHALL carry the flag `truncated`.

#### Scenario: Document over the limit
- **GIVEN** `ESGCHECK_CATALOGUE_MAX_INPUT_CHARS=2000` and a CSV of 500 rows
- **WHEN** the data room is catalogued with a recording transport
- **THEN** the text sent is at most 2000 characters
- **AND** the card has the flag `truncated`

### Requirement: The data room's company is identified
After the cards are made from document text, the system SHALL send one request with every distinct subject entity name of those cards and its number of documents. The answer gives the name of the data room's company group and the entity names that belong to it.

#### Scenario: Member name not among the subjects
- **GIVEN** a company answer that lists a member `Invented Co`, which is not one of the names sent
- **WHEN** the data room is catalogued
- **THEN** `Invented Co` is ignored and the log has a `warning:` line naming it

#### Scenario: Company request fails
- **GIVEN** a model that answers the cards but fails the company request with HTTP 500 on every attempt
- **WHEN** the data room is catalogued
- **THEN** every card's company is `unknown`
- **AND** the log has a `warning:` line saying the company could not be identified

#### Scenario: The answer names no member
- **GIVEN** a company answer with an empty list of members
- **WHEN** the data room is catalogued
- **THEN** every card's company is `unknown`, not `other`
- **AND** the log has a `warning:` line saying the company could not be identified

#### Scenario: No subject entities at all
- **GIVEN** cards none of which has a subject entity
- **WHEN** the data room is catalogued
- **THEN** no company request is sent and every card's company is `unknown`

### Requirement: Cards are marked own, other or unknown
The system SHALL mark each card from the group in code:
- `own`: at least one subject entity is a member of the group;
- `other`: there are subject entities and none is a member;
- `unknown`: the card has no subject entities, or is unavailable.

#### Scenario: Holding and operating company
- **GIVEN** cards with these subject entities:
  - `Brimlow NV` in 5 documents;
  - `Brimlow Holding BV` in 1 document;
  - `Ostrava Paints AG` in 1 document
- **AND** a recorded company answer: group `Brimlow`, members `Brimlow NV` and `Brimlow Holding BV`
- **WHEN** the data room is catalogued
- **THEN** the six Brimlow cards are `own` and the Ostrava card is `other`
- **AND** the log has an `info:` line containing `company: Brimlow`

#### Scenario: Document about the company and a customer
- **GIVEN** a card with subject entities `Brimlow NV` and `Kettering Foods Ltd`, and the group of the previous scenario
- **WHEN** the data room is catalogued
- **THEN** the card is `own`

#### Scenario: Names compared without case and spacing
- **GIVEN** the member `Brimlow NV` and a card with the subject entity `BRIMLOW  nv`
- **WHEN** the data room is catalogued
- **THEN** the card is `own`

### Requirement: Cards for unreadable files
The system SHALL give a card with the basis `file_name`, built from the relative path only, to:
- every unsupported file;
- every file with a read error;
- every document without any recognised text.

A document with some unrecognised scanned pages SHALL get its normal card, listing the addresses of those pages.

#### Scenario: Unsupported file
- **GIVEN** a data room with `notes/minutes 2025.docx`
- **WHEN** the data room is catalogued
- **THEN** there is a card for `notes/minutes 2025.docx` with the basis `file_name` and the relevance `possible`

#### Scenario: Partly recognised scan
- **GIVEN** a PDF whose `page 1` was transcribed and whose `page 2` has the flag `not_recognized`
- **WHEN** the data room is catalogued
- **THEN** it has one card, with the basis `text`, and the card lists the unrecognised page `page 2`

#### Scenario: Scan without a key
- **GIVEN** no Anthropic key and a PDF whose only page is an image
- **WHEN** the data room is catalogued
- **THEN** its card has the basis `file_name` and the relevance `possible`

### Requirement: Relevance of an unreadable file
A card with the basis `file_name` SHALL have the relevance `possible`, except when it has a guessed subject entity and the company step marks it `other`; then it SHALL have `not_relevant`. A guess SHALL be compared with the group without legal forms: it matches when it is a leading part of a member name or when it starts with the group name. A guess made only of a legal form SHALL count as no guess.

#### Scenario: Unreadable report of another company
- **GIVEN** a broken file `Ostrava_Paints_Report_2025.pdf`
- **AND** a recorded answer for its name with subject entity `Ostrava Paints AG`, which the company step marks `other`
- **WHEN** the data room is catalogued
- **THEN** its card has the relevance `not_relevant` and the company `other`

#### Scenario: Unreadable file of the company with a short name
- **GIVEN** the group `Brimlow` with the member `Brimlow NV`
- **AND** an unsupported file `Brimlow_waste_2025.docx` whose recorded guess is the subject `Brimlow`
- **WHEN** the data room is catalogued
- **THEN** its card has the company `own` and the relevance `possible`

#### Scenario: Unreadable file with no guess
- **GIVEN** an unsupported file `scan0017.tif` whose recorded guess has no subject entity
- **WHEN** the data room is catalogued
- **THEN** its card has the company `unknown` and the relevance `possible`

### Requirement: Catalogue without a key
Without an Anthropic key, the system SHALL send no request and SHALL still give every document a card with the status `code_only`. The card holds the path, the outline, reliability `unknown` and company `unknown`. One `warning:` line SHALL say that the catalogue has no model data.

#### Scenario: No key
- **GIVEN** no Anthropic key and a data room with one CSV
- **WHEN** the data room is catalogued
- **THEN** no request is sent
- **AND** the CSV's card has the status `code_only`, its outline, reliability `unknown` and company `unknown`

### Requirement: Catalogue report
The system SHALL log one `info:` line that starts with `catalogue:` and holds these counts:
- the number of cards;
- the counts of `own`, `other` and `unknown`;
- the counts of each reliability type;
- the number of cards with the basis `file_name`;
- the number of unavailable cards;
- the model calls and the cached answers.

#### Scenario: Report line
- **GIVEN** a data room of three documents whose recorded cards are `own` `self_declared`, `own` `primary_record` and `other` `third_party`
- **WHEN** the data room is catalogued
- **THEN** the log has an `info:` line containing `catalogue: cards 3`, `own 2`, `other 1`, `self_declared 1`, `primary_record 1` and `third_party 1`

#### Scenario: Second run from the cache
- **GIVEN** a data room catalogued once
- **WHEN** it is catalogued again with the same files
- **THEN** the catalogue line contains `calls 0` and the cards are the same
