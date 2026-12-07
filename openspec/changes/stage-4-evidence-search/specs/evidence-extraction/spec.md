# Spec Delta

## Purpose

Takes from the data room the facts that bear on each condition of each objective and year, accepts only facts that code can trace back to the source, and makes sure no candidate is passed over in silence.

## ADDED Requirements

### Requirement: One extraction request per objective over the whole data room
For each parsed objective the system SHALL send one request that covers all data years. Its shared part SHALL hold every readable document with an identifier, its catalogue facts and its addressed text, plus the counting rules and definitions. Its own part SHALL hold the conditions, evidence items, dates per year, the perimeter and the candidates. Documents of other companies SHALL be included and marked.

#### Scenario: Request content
- **GIVEN** a data room with two CSV files and objectives `2` and `7`
- **WHEN** the evidence is extracted with a recording transport
- **THEN** two extraction requests are sent with the same shared part, which holds the text of both files
- **AND** the own part of objective `7` does not hold the conditions of objective `2`

#### Scenario: Data room over the limit
- **GIVEN** `evidence_max_dataroom_chars` is `1000` and a data room of 5000 characters
- **WHEN** the evidence is extracted
- **THEN** each request holds only the documents among its own candidates, up to the limit
- **AND** the log has a `warning:` line that names the limit

### Requirement: Content of a fact
A fact SHALL name its condition, data year, covered evidence elements, statement of the value, document, address, verbatim quote, stance (`supports`, `contradicts` or `neutral`), whether it matches the evidence line and why, whether it concerns the reporting company (`yes`, `no` or `unclear`), who produced the number (`company`, `external` or `unknown`), the event date if any and the external norm if one is relied on.

#### Scenario: Fact from a recorded answer
- **GIVEN** a CSV row `2;Water reused;310;m3` and a recorded answer with one fact for condition `c1`, year `2022`, quoting `Water reused;310;m3`
- **WHEN** the evidence is extracted
- **THEN** objective `7` has that fact at the row's address

#### Scenario: Fact for an unknown condition
- **GIVEN** two recorded answers whose fact names condition `c9`, which the objective does not have
- **WHEN** the evidence is extracted
- **THEN** the objective's evidence is `unavailable`

### Requirement: Numbers carry their role
A fact for a numeric condition MAY carry a number with a unit and a role: `numerator`, `denominator`, `reported_value` or `component`. A `denominator` SHALL say whether its base is the one the condition defines (`yes`, `no` or `unknown`) and why. Contradictions between facts SHALL be listed with the facts they join.

#### Scenario: Denominator with another base
- **GIVEN** a recorded fact with role `denominator`, number `1000` and base `no` because it counts only one site
- **WHEN** the evidence is extracted
- **THEN** the fact keeps that role, number, base answer and reason

### Requirement: Quotes are checked against the document
A fact whose quote is not found in the named document SHALL be discarded and recorded with the reason; the address SHALL be corrected to the page or row where the quote really is. A fact with a number SHALL also be discarded when the number is not in its quote, compared by value.

#### Scenario: Invented quote
- **GIVEN** a recorded fact quoting `Water reused;999;m3` while the file says `310`
- **WHEN** the evidence is extracted
- **THEN** the fact is not among the facts and is recorded as discarded

#### Scenario: Wrong address
- **GIVEN** a recorded fact with address page 1 whose quote is on page 3
- **WHEN** the evidence is extracted
- **THEN** the fact has the address of page 3

#### Scenario: Number written differently
- **GIVEN** a fact with number `2468135` quoting `2 468 135`
- **WHEN** the evidence is extracted
- **THEN** the fact is kept

#### Scenario: Number not in the quote
- **GIVEN** a fact with number `400` quoting `Water reused;310;m3`
- **WHEN** the evidence is extracted
- **THEN** the fact is discarded

### Requirement: Event dates come from the source
An event date SHALL be kept only when it is written in the quote or in the page or row that holds it. Otherwise the fact SHALL be kept without an event date and marked so.

#### Scenario: Date not in the source
- **GIVEN** a fact with event date `2022-05-14` whose page holds no such date
- **WHEN** the evidence is extracted
- **THEN** the fact has no event date and is marked `date_not_in_source`

### Requirement: Code marks estimates and reliability
Code SHALL mark a fact as an estimate when the model says so, or when a word of `estimate_markers` is in its row, or within `estimate_window_chars` characters of its quote on a page. Code SHALL give each fact the reliability of its document from the catalogue, never from the extraction answer. A fact from a card of another company that the model says concerns the reporting company SHALL be marked `company_conflict`.

#### Scenario: Estimate word in the row
- **GIVEN** a row `Hours worked;670000;schatting` and a fact that the model did not mark as an estimate
- **WHEN** the evidence is extracted
- **THEN** the fact is marked as an estimate

#### Scenario: Marker far away on a page
- **GIVEN** `estimate_window_chars` is `50` and a page where `estimate` stands 400 characters after the quote
- **WHEN** the evidence is extracted
- **THEN** the fact is not marked as an estimate

#### Scenario: Reliability from the catalogue
- **GIVEN** a document catalogued as `self_declared`
- **WHEN** a fact is taken from it
- **THEN** the fact has reliability `self_declared`

### Requirement: Coverage of evidence elements is decided by code
For each evidence element and data year code SHALL report `covered` when a kept fact lists it, matches the evidence line, does not concern another company and its document is not `self_declared`; `company_only` when only `self_declared` documents do so; otherwise `missing`.

#### Scenario: Company statement only
- **GIVEN** one kept fact for element `reuse meter`, year `2022`, from a `self_declared` document
- **WHEN** coverage is computed
- **THEN** `reuse meter` is `company_only` for `2022` and `missing` for `2023`

#### Scenario: Wrong kind of document
- **GIVEN** one kept fact that does not match the evidence line
- **WHEN** coverage is computed
- **THEN** its element is `missing`

### Requirement: No candidate is skipped in silence
Each candidate of an objective SHALL be used by a kept fact (same page or row, or any place of a candidate document) or listed in the answer as rejected with a reason. For the rest the system SHALL send one follow-up request that names only them. Candidates still unanswered SHALL be recorded as `unanswered`.

#### Scenario: Skipped candidate
- **GIVEN** two keyword candidates and a recorded answer that uses one and says nothing about the other
- **WHEN** the evidence is extracted
- **THEN** one follow-up request names the other candidate and not the first

#### Scenario: Rejected candidate
- **GIVEN** a recorded answer that rejects the second candidate as `about waste, not water`
- **WHEN** the evidence is extracted
- **THEN** no follow-up request is sent

#### Scenario: Still unanswered
- **GIVEN** a follow-up answer that again says nothing about the candidate
- **WHEN** the evidence is extracted
- **THEN** the candidate is recorded as `unanswered` and no third request is sent

### Requirement: An objective without an answer has no evidence, not empty evidence
When the objective is not parsed, there is no key, a limit is reached or the extraction answer fails the check twice, the objective's evidence SHALL be `unavailable` with a cause. It SHALL NOT be reported as having no facts, and no coverage SHALL be computed for it. Other objectives SHALL go on.

#### Scenario: Failed extraction
- **GIVEN** two objectives and a model that answers 400 for the first extraction request
- **WHEN** the evidence is extracted
- **THEN** the first objective is `unavailable` with a cause and the second has its facts

#### Scenario: No key
- **GIVEN** no Anthropic key
- **WHEN** the evidence is extracted
- **THEN** no request is sent and every objective is `unavailable`
