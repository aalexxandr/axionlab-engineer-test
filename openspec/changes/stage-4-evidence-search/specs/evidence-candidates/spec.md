# Spec Delta

## Purpose

Finds the rows, pages and documents that are likely to matter for each condition of an objective, through paths that do not depend on one another, so that one path's miss does not lose a document.

## ADDED Requirements

### Requirement: Keyword fragments are found by code
For each condition, code SHALL search every page and row of the data room for the condition's keywords of all languages, ignoring case, accents and runs of white space. A keyword of 5 or more characters SHALL match anywhere in a word; a shorter one only at the start of a word. A candidate SHALL be one page or row, never a whole file.

#### Scenario: Match inside a compound word
- **GIVEN** the keyword `water` and a CSV whose row 3 contains `Grondwaterverbruik 2023`
- **WHEN** the candidates are found
- **THEN** row 3 of that file is a candidate and the other rows are not

#### Scenario: Short keyword only at a word start
- **GIVEN** the keyword `gas`, a row containing `Gasmeter` and a row containing `Vegas office`
- **WHEN** the candidates are found
- **THEN** only the `Gasmeter` row is a candidate

#### Scenario: Accents and case
- **GIVEN** the keyword `énergie` and a page containing `ENERGIE VERTE`
- **WHEN** the candidates are found
- **THEN** that page is a candidate

#### Scenario: No match
- **GIVEN** a keyword that no page or row contains
- **WHEN** the candidates are found
- **THEN** the condition has no keyword candidates and the run goes on

### Requirement: Fragments are ranked by rarity and capped
A fragment's score SHALL be the sum, over the distinct keywords it matches, of `ln((N + 1) / (n + 1))`, where `N` is the number of pages and rows in the data room and `n` the number that match that keyword. Per condition only the `candidate_cap` highest scores SHALL be kept; equal scores keep data-room order.

#### Scenario: Rare word wins
- **GIVEN** `candidate_cap` is `1`, keywords `report` and `turbidity`, ten rows containing `report` and one other row containing `turbidity`
- **WHEN** the candidates are found
- **THEN** the only candidate is the `turbidity` row

#### Scenario: Cap respected
- **GIVEN** `candidate_cap` is `3` and ten rows that match
- **WHEN** the candidates are found
- **THEN** the condition has exactly 3 keyword candidates, the first three rows

### Requirement: Rows named by metric codes are always candidates
Code SHALL take as codes the parse's reference codes and every code written in the objective's text that equals a row's business number and has two or more dots or starts with a letter. It SHALL also take the codes of a written range (`A to B`, `A-B`, `A–B`) that differ only in their last number. Rows with these business numbers SHALL be candidates of every condition, outside the cap.

#### Scenario: Code missing from the parse
- **GIVEN** an objective text containing `see metric 3.4.1`, a parse with no reference codes and a sheet row with business number `3.4.1`
- **WHEN** the candidates are found
- **THEN** that row is a candidate of every condition

#### Scenario: Range of codes
- **GIVEN** an objective text containing `metrics 3.4.1 to 3.4.3` and rows `3.4.1`, `3.4.2`, `3.4.3` and `3.4.4`
- **WHEN** the candidates are found
- **THEN** the rows `3.4.1`, `3.4.2` and `3.4.3` are candidates and `3.4.4` is not

#### Scenario: A threshold is not a code
- **GIVEN** an objective text containing `at most 5.0 per year`, no reference codes and a row with business number `5.0`
- **WHEN** the candidates are found
- **THEN** that row is not a candidate through its code

### Requirement: Documents are suggested from the catalogue
For each parsed objective the system SHALL send one model request with the conditions, the evidence items and the catalogue cards, and SHALL take from it candidate documents per condition and per evidence item. A document named in the answer that does not exist SHALL be dropped. If the request is unavailable, the other candidates SHALL be kept and the log SHALL have a `warning:` line.

#### Scenario: Suggested document
- **GIVEN** a recorded answer that names document `D2` for condition `c1`
- **WHEN** the candidates are found
- **THEN** the second document of the data room is a candidate of `c1`

#### Scenario: Unknown document
- **GIVEN** two documents and a recorded answer that names `D9` and `D1`
- **WHEN** the candidates are found
- **THEN** only the first document is taken

#### Scenario: Request fails
- **GIVEN** a model that answers 400 to the suggestion request
- **WHEN** the candidates are found
- **THEN** the keyword and code candidates are kept
- **AND** the log has a `warning:` line with the objective's number
