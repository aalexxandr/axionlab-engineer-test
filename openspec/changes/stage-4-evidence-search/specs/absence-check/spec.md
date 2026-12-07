# Spec Delta

## Purpose

Makes "there is no evidence" a checked statement: before missing evidence is accepted, every readable document is asked about it, and what is flagged is read again.

## ADDED Requirements

### Requirement: What is checked for absence
For each objective with evidence and each data year, the system SHALL check every evidence element that is `missing` or `company_only`, and every condition without any kept fact for that year. It SHALL use the parse's absence question of that element or condition, with the year and reading date filled in. Nothing else SHALL be checked.

#### Scenario: Only the missing element
- **GIVEN** elements `mains meter` (covered) and `reuse meter` (missing) for `2022`
- **WHEN** the absence check runs
- **THEN** the question of `reuse meter` is asked and the question of `mains meter` is not

#### Scenario: Nothing missing
- **GIVEN** every element covered and every condition with a fact
- **WHEN** the absence check runs
- **THEN** no request is sent

### Requirement: Every readable document is asked
Jev SHALL be asked every question about every readable document of the data room, whatever company or reliability its card gives. The questions about one document SHALL go together. A document is flagged for a question when the probability of yes is at least `jev_absence_threshold`.

#### Scenario: One request per document
- **GIVEN** three documents and two questions
- **WHEN** the absence check runs
- **THEN** three Jev requests are sent, each holding one document and both questions

#### Scenario: Card of another company
- **GIVEN** a document catalogued as another company
- **WHEN** the absence check runs
- **THEN** it is asked too

#### Scenario: Threshold
- **GIVEN** `jev_absence_threshold` is `0.3` and answers `0.29` for document 1 and `0.30` for document 2
- **WHEN** the absence check runs
- **THEN** only document 2 is flagged

### Requirement: Flagged documents are read again in full
For each objective the system SHALL send the flagged documents in full to the model with the questions' elements, and SHALL check the returned facts exactly like extraction facts and add them. Coverage SHALL then be computed again.

#### Scenario: Found on re-read
- **GIVEN** the extraction found nothing for `reuse meter`, Jev flags document 3 and the re-read returns a fact with a quote from it
- **WHEN** the absence check runs
- **THEN** `reuse meter` is `covered` and the fact is among the objective's facts

#### Scenario: Flag without a find
- **GIVEN** a flagged document and a re-read that returns no fact
- **WHEN** the absence check runs
- **THEN** the element is `absent`

#### Scenario: Invented quote on re-read
- **GIVEN** a re-read fact whose quote is not in the document
- **WHEN** the absence check runs
- **THEN** the fact is discarded and the element is `absent`

### Requirement: Without Jev the model scans the documents in batches
Documents that Jev could not check (no key, rejected key, limit, or failure after retries) SHALL be checked by the main model in batches of at most `absence_batch_chars` characters, each batch with all open questions, answering which document answers which question. The result SHALL record the checker: `jev`, `model` or `mixed`.

#### Scenario: No Jev key
- **GIVEN** no TypeSafe key, `absence_batch_chars` large enough for all documents and one missing element
- **WHEN** the absence check runs
- **THEN** one batch request is sent to the main model, and the element's checker is `model`
- **AND** the log has one `warning:` line saying that Jev is not available

#### Scenario: Jev fails for one document
- **GIVEN** three documents and Jev failing only for the second
- **WHEN** the absence check runs
- **THEN** the batch request holds only the second document and the checker is `mixed`

### Requirement: Absence is confirmed only when everything was checked
An element or condition SHALL be `absent` only when every readable document was checked for its question and every flagged document was read again. Otherwise it SHALL be `unconfirmed` with a cause. Files and scanned pages that could not be read SHALL be listed with the result.

#### Scenario: Re-read fails
- **GIVEN** a flagged document and a re-read request that is refused by the request limit
- **WHEN** the absence check runs
- **THEN** the element is `unconfirmed` with a cause that names `ESGCHECK_MAX_MODEL_REQUESTS`

#### Scenario: Neither checker available
- **GIVEN** no TypeSafe key and a model that fails the batch request
- **WHEN** the absence check runs
- **THEN** the element is `unconfirmed`

#### Scenario: Unread file
- **GIVEN** a data room with one `.docx` file and everything else checked
- **WHEN** the absence check runs
- **THEN** the element is `absent` and the result lists the `.docx` file as unread

### Requirement: A document dropped by one path is still found
A document that the catalogue suggestion does not name SHALL still be able to supply facts through keyword candidates or through the absence check.

#### Scenario: Left out of the suggestions
- **GIVEN** a recorded suggestion that names no document, no keyword match, an extraction without facts, and Jev flagging the document that holds the proof
- **WHEN** the evidence is searched
- **THEN** the objective has the fact from that document
