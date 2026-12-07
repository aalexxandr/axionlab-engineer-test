# objective-parsing Specification

## Purpose

Turns the objectives file into objectives that later stages can check: for each objective, the date on which it is read, its conditions with thresholds and bases, the logic that joins them, what its evidence line demands, the external norms it relies on, the questions for Jev, and keywords for searching the data room. It must work on objectives the system has never seen.

## Requirements

### Requirement: Objectives are split from headings by code
The system SHALL take each Markdown heading of the form `<number>. <title>` (`.` or `)` after the number) as one objective, with its text up to the next heading of the same or a higher level. It SHALL find the counting-rules and definitions sections by their headings. Objective numbers SHALL be kept as written. No model request SHALL be sent for this split.

#### Scenario: Sample file
- **GIVEN** this synthetic objectives file, called **the sample file** in all scenarios of this spec:
  ```
  # Fund goals

  ## Scoring rules

  - Score the 2022 data and the 2023 data. The programme was adopted in 2019.
  - Objective 2 looks at the situation on 31 December of the data year; the
    others look at the whole data year.

  ## Objectives

  ### 2. Board training

  - **Pass when:** Every board member attends a training in the data year.
  - **Proof:** The training register

  ### 7. Water reuse

  - **Pass when:** At least 30% of water used in the data year is reused, and
    the meter report is signed no later than 31 March of the next year.
  - **Proof:** The water meter report, with mains and reuse meters

  ## Definitions

  - **Water used.** All water drawn from the mains.
  ```
- **WHEN** the objectives are split
- **THEN** there are two objectives: number `2` with title `Board training` and number `7` with title `Water reuse`, in this order
- **AND** the counting-rules text contains `Score the 2022 data` and the definitions text contains `All water drawn from the mains`
- **AND** the split method is `code` and no model request was sent

#### Scenario: Objective text stops at a higher heading
- **GIVEN** the sample file
- **WHEN** the objectives are split
- **THEN** the text of objective `7` contains `mains and reuse meters` and does not contain `All water drawn from the mains`

#### Scenario: Number with a closing parenthesis
- **GIVEN** the sample file with the heading `### 7. Water reuse` replaced by `### 7) Water reuse`
- **WHEN** the objectives are split
- **THEN** objective `7` has the title `Water reuse`

### Requirement: Model fallback for the split
When code finds no objective, finds an objective number twice, or finds no counting-rules section, the system SHALL send one model request with the whole file and its line numbers. It SHALL use the returned line ranges only after checking them. If the check fails twice, or no answer is available, the run SHALL go on with no objectives and a `warning:` line.

#### Scenario: File without headings
- **GIVEN** a file whose lines 1–9 are:
  ```
  Fund goals
  Counting: assess 2022 data.
  Goal 4 - Solar panels
  Met when: panels are installed in the data year.
  Evidence: installation report
  Goal 5 - Bicycle sheds
  Met when: every site has a shed.
  Evidence: site photos
  Terms: none
  ```
- **AND** a recorded split answer:
  - counting rules: lines 2–2;
  - definitions: lines 9–9;
  - objective `4` titled `Solar panels`: lines 3–5;
  - objective `5` titled `Bicycle sheds`: lines 6–8
- **WHEN** the objectives are split
- **THEN** there are two objectives, `4` and `5`, and the split method is `model`
- **AND** the text of objective `5` contains `every site has a shed` and does not contain `panels are installed`

#### Scenario: Overlapping ranges twice
- **GIVEN** the file of "File without headings"
- **AND** two recorded split answers that both give objective `4` lines 3–6 and objective `5` lines 6–8
- **WHEN** the objectives are split
- **THEN** two requests are sent and there are no objectives
- **AND** the log has a `warning:` line saying that no objectives were found

#### Scenario: Range that does not start at its number
- **GIVEN** the file of "File without headings"
- **AND** a recorded split answer that gives objective `5` lines 7–8, then a corrected answer that gives lines 6–8
- **WHEN** the objectives are split
- **THEN** two requests are sent and objective `5` starts with the line `Goal 5 - Bicycle sheds`

#### Scenario: Duplicate number
- **GIVEN** the sample file with a second heading `### 7. Water quality` added after objective `7`
- **AND** no Anthropic key
- **WHEN** the objectives are split
- **THEN** no model request is sent, there are no objectives
- **AND** the log has a `warning:` line that names the duplicate number `7`

#### Scenario: Empty file
- **GIVEN** an objectives file containing only `# Objectives`
- **AND** no Anthropic key
- **WHEN** the objectives are split
- **THEN** there are no objectives and the log has a `warning:` line saying that no objectives were found

### Requirement: Data years from the counting rules
The system SHALL take as data years, in ascending order without duplicates, every four-digit year in the counting-rules text that is written directly before or after the word `data` (as in `2022 data` or `data year 2022`) or directly after `FY` (as in `FY2022` or `FY 2022`). If there is none, it SHALL use the setting `default_data_years` and log a `warning:` line.

#### Scenario: Years written with data
- **GIVEN** the sample file
- **WHEN** the objectives are split
- **THEN** the data years are `2022, 2023`, and `2019` is not among them

#### Scenario: Fiscal years
- **GIVEN** a counting-rules section containing `Score FY2021 and FY 2022 figures.`
- **WHEN** the objectives are split
- **THEN** the data years are `2021, 2022`

#### Scenario: No year in the counting rules
- **GIVEN** a counting-rules section containing `Score the latest year.` and the default data years `2024, 2025`
- **WHEN** the objectives are split
- **THEN** the data years are `2024, 2025`
- **AND** the log has a `warning:` line saying that the default data years are used

### Requirement: One parse request per objective
The system SHALL send one model request per objective. It SHALL hold the objective's own text, the whole counting-rules text, the whole definitions text and the configured keyword languages, and no text of another objective. Requests SHALL run in parallel within `max_parallel_requests`. Results SHALL keep the order of the file.

#### Scenario: Request content
- **GIVEN** the sample file and a recording transport
- **WHEN** the objectives are parsed
- **THEN** two parse requests are sent
- **AND** the request for objective `7` contains `At least 30%`, `Score the 2022 data`, `All water drawn from the mains` and `keyword languages: en, nl, fr`
- **AND** it does not contain `Every board member`

### Requirement: Input limit for objective requests
A parse request whose text would exceed `objectives_max_input_chars` SHALL NOT be sent and SHALL NOT be shortened; its objective SHALL be `unavailable` with a cause that names the limit. A split request for a file over the limit SHALL NOT be sent either, and the run SHALL go on with no objectives and a `warning:` line.

#### Scenario: Objective over the limit
- **GIVEN** `objectives_max_input_chars` is `1000` and the sample file with 2000 characters added to the text of objective `7`
- **WHEN** the objectives are parsed with a recording transport
- **THEN** only the request for objective `2` is sent
- **AND** objective `7` is `unavailable` with a cause that contains `objectives_max_input_chars`

### Requirement: Parsed objective
A parsed objective SHALL hold: number, title, reading rule, conditions, logic, evidence line with items, external norms, Jev questions, keywords per condition and language, reference codes and special cases. Every element of the answer SHALL be checked by code before the objective is used.

#### Scenario: Water objective from a recorded answer
- **GIVEN** the sample file and a recorded answer for objective `7` with:
  - reading rule `period`, from the counting rules, quote `the others look at the whole data year`;
  - condition `c1`, `numeric`: quantity `reused water`, kind `share`, comparator `>=`, threshold `30` written `30%`, unit `%`, numerator `water reused`, denominator `water used as defined`, quote `At least 30% of water used in the data year is reused`, evidence item `e1`, definitions `["Water used"]`, no norm;
  - condition `c2`, `semantic`: `the meter report is signed by the deadline`, deadline 31 March with year offset 1, quote `signed no later than 31 March of the next year`, evidence item `e1`;
  - logic `all` of `c1` and `c2`;
  - evidence quote `The water meter report, with mains and reuse meters`, item `e1` of type `water meter report` covering `mains meter` and `reuse meter`;
  - an absence question for `c1`, for `c2`, for `mains meter` and for `reuse meter`, and the verification question `Is the meter report for {year} signed?` for `c2`;
  - for `c1` and for `c2`, at least one keyword in each of `en`, `nl` and `fr`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `parsed` with these conditions, this logic and this evidence item

### Requirement: Reading rule
The reading rule SHALL be either `point` (the state on a day given by month, day and a year offset of 0 to 2 from the data year) or `period` (events of the whole data year). It SHALL name its source (`objective` or `counting_rules`) and carry a verbatim quote. Month and day SHALL form a real date.

#### Scenario: Read on 31 December
- **GIVEN** a recorded answer for objective `2` with reading rule `point`, month `12`, day `31`, year offset `0`, source `counting_rules`, quote `Objective 2 looks at the situation on 31 December of the data year`
- **WHEN** the objectives are parsed
- **THEN** objective `2` is `parsed` with that reading rule

#### Scenario: Impossible day
- **GIVEN** two recorded answers for objective `2` with reading rule `point`, month `2`, day `30`
- **WHEN** the objectives are parsed
- **THEN** objective `2` is `unavailable` with the cause `the model answer did not pass the check`

### Requirement: Quotes are checked against the objectives file
Every quote in an answer SHALL be found in the text of its source: the objective, the counting rules or the definitions. Spacing, letter case and Markdown emphasis markers (`*`, `_`, backtick) SHALL be ignored, and numbers and dates SHALL be compared by value. A quote that is not found SHALL fail the check.

#### Scenario: Quote without emphasis markers
- **GIVEN** a recorded answer for objective `7` whose evidence quote is `PROOF: the water meter report`
- **WHEN** the objectives are parsed
- **THEN** the quote is found in the line `- **Proof:** The water meter report, with mains and reuse meters` and the objective is `parsed`

#### Scenario: Invented quote, then corrected
- **GIVEN** a first recorded answer for objective `7` whose condition `c1` has the quote `At least 40% of all water is reused`, and a second answer with the quote `At least 30% of water used in the data year is reused`
- **WHEN** the objectives are parsed
- **THEN** two requests are sent for objective `7`, the second one names the quote that was not found, and the objective is `parsed`

#### Scenario: Quote from another objective
- **GIVEN** two recorded answers for objective `7` whose condition `c1` has the quote `Every board member attends a training`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

### Requirement: Numeric conditions
A numeric condition SHALL have a quantity, a kind (`share`, `rate`, `count` or `amount`), a comparator (`>=`, `>`, `<=`, `<` or `==`), a threshold number, the threshold as written, a unit and a numerator. A `share` or `rate` SHALL have a denominator. The written threshold SHALL be in the condition's quote and SHALL have the threshold's value; number words from `zero` to `ten` SHALL count as numbers.

#### Scenario: Written threshold with another value
- **GIVEN** two recorded answers for objective `7` whose condition `c1` has threshold `40` written `30%`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

#### Scenario: Threshold written as a word
- **GIVEN** an objective whose text is `- **Pass when:** Zero spills in the data year.` and a recorded answer with a `count` condition, comparator `==`, threshold `0` written `Zero`, quote `Zero spills in the data year`
- **WHEN** the objectives are parsed
- **THEN** the objective is `parsed` with threshold `0`

#### Scenario: Share without a denominator
- **GIVEN** two recorded answers for objective `7` whose condition `c1` has kind `share` and denominator `null`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

### Requirement: Logic over conditions
The logic SHALL be a tree of `all` and `any` groups whose leaves are condition ids. Every condition SHALL appear exactly once, and every leaf SHALL name an existing condition. Condition ids SHALL be unique.

#### Scenario: Alternative conditions
- **GIVEN** a recorded answer with conditions `c1`, `c2`, `c3` and logic `all` of `c1` and (`any` of `c2` and `c3`)
- **WHEN** the objectives are parsed
- **THEN** the objective is `parsed` with that logic

#### Scenario: Condition left out of the logic
- **GIVEN** two recorded answers with conditions `c1` and `c2` and logic `all` of `c1`
- **WHEN** the objectives are parsed
- **THEN** the objective is `unavailable`

#### Scenario: Unknown condition in the logic
- **GIVEN** two recorded answers with conditions `c1` and `c2` and logic `all` of `c1`, `c2` and `c9`
- **WHEN** the objectives are parsed
- **THEN** the objective is `unavailable`

### Requirement: Evidence items and definitions
Every evidence item a condition names SHALL exist in the evidence line. Every evidence item SHALL name a document type and at least one element it must cover. Every definition term a condition names SHALL appear in the definitions text, ignoring case.

#### Scenario: Unknown evidence item
- **GIVEN** two recorded answers for objective `7` whose condition `c1` names evidence item `e2` while the evidence line has only `e1`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

#### Scenario: Unknown definition
- **GIVEN** two recorded answers for objective `7` whose condition `c1` names the definition `Reuse rate`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

### Requirement: External norms
Each condition SHALL list the external norms it relies on: standards, laws or templates that the objectives file names or implies but does not define. Each norm SHALL have a non-empty name and a non-empty description of what it is used for. The list MAY be empty.

#### Scenario: Legal obligation implied by the objective
- **GIVEN** an objective whose text is `- **Pass when:** Batteries are collected over and above the legal collection duty.` and a recorded answer whose only condition lists the norm `legal battery collection duty`, used for `what collection the law already requires`
- **WHEN** the objectives are parsed
- **THEN** the objective is `parsed` and its condition has that external norm

#### Scenario: Norm without a name
- **GIVEN** two recorded answers whose condition lists a norm with the name ``
- **WHEN** the objectives are parsed
- **THEN** the objective is `unavailable`

### Requirement: Condition deadlines
A condition MAY carry a deadline given by month, day, a year offset of 0 to 2 from the data year and a verbatim quote. Month and day SHALL form a real date.

#### Scenario: Deadline in the next year
- **GIVEN** the recorded answer of "Water objective from a recorded answer"
- **WHEN** the objectives are parsed
- **THEN** condition `c2` of objective `7` has the deadline 31 March with year offset `1`

### Requirement: Per-year dates
For each parsed objective and each data year, code SHALL compute the reading date and the counted period. A `point` rule SHALL give its day in the data year plus its offset. A `period` rule SHALL give the whole data year, with 31 December as the reading date. Code SHALL also compute each condition's deadline date in the same way.

#### Scenario: Point rule
- **GIVEN** objective `2` parsed with reading rule `point`, month `12`, day `31`, year offset `0`, and data years `2022, 2023`
- **WHEN** the per-year dates are computed
- **THEN** the reading dates are `2022-12-31` and `2023-12-31`

#### Scenario: Point rule in the following year
- **GIVEN** an objective parsed with reading rule `point`, month `6`, day `30`, year offset `1`
- **WHEN** the per-year dates are computed for data year `2022`
- **THEN** the reading date is `2023-06-30`

#### Scenario: Period rule
- **GIVEN** objective `7` parsed with reading rule `period`
- **WHEN** the per-year dates are computed for data year `2022`
- **THEN** the counted period is `2022-01-01` to `2022-12-31` and the reading date is `2022-12-31`
- **AND** the deadline of condition `c2` is `2023-03-31`

#### Scenario: 29 February
- **GIVEN** an objective parsed with reading rule `point`, month `2`, day `29`, year offset `0`
- **WHEN** the per-year dates are computed for data years `2023` and `2024`
- **THEN** the reading dates are `2023-02-28` and `2024-02-29`

### Requirement: Jev questions
The answer SHALL give one absence question per condition, one absence question per element of every evidence item, and at least one yes/no verification question per semantic condition, worded so that "yes" means the condition holds. Each question SHALL end with `?`, SHALL fit `jev_question_max_chars`, and SHALL use no placeholder other than `{year}` and `{reading_date}`.

#### Scenario: Semantic condition without a verification question
- **GIVEN** two recorded answers for objective `7` in which condition `c2` has no verification question
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

#### Scenario: Evidence element without an absence question
- **GIVEN** two recorded answers for objective `7` with no absence question for the element `reuse meter`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

#### Scenario: Unknown placeholder
- **GIVEN** two recorded answers for objective `7` with the question `Does {company} reuse water?`
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

#### Scenario: Question too long
- **GIVEN** `jev_question_max_chars` is `40` and two recorded answers with the question `Does this document report the volume of reused water for the year?`
- **WHEN** the objectives are parsed
- **THEN** the objective is `unavailable`

#### Scenario: Placeholders filled per year
- **GIVEN** objective `7` parsed with the verification question `Is the meter report for {year} signed by {reading_date}?`
- **WHEN** the questions are filled for data year `2022`
- **THEN** the question reads `Is the meter report for 2022 signed by 2022-12-31?`

### Requirement: Keywords per language
Each condition SHALL have keywords for every language in the setting `keyword_languages`. Code SHALL lower-case them, trim them, drop duplicates and drop keywords shorter than 3 characters. A condition left without a keyword in one of these languages SHALL fail the check.

#### Scenario: Keywords are cleaned
- **GIVEN** a recorded answer for objective `7` whose condition `c1` has the `en` keywords `["Reused Water", "reused water", "re", " meter "]`
- **WHEN** the objectives are parsed
- **THEN** the `en` keywords of `c1` are `["reused water", "meter"]`

#### Scenario: Language missing
- **GIVEN** two recorded answers for objective `7` whose condition `c1` has no `fr` keywords
- **WHEN** the objectives are parsed
- **THEN** objective `7` is `unavailable`

### Requirement: Reference codes and special cases
The answer SHALL list the reference codes the objective cites, such as the numbers of reporting-template metrics, each made of letters, digits and dots and backed by a verbatim quote. It SHALL list the special cases the objective states, such as exceptions and alternative ways to meet it, each with a verbatim quote. Both lists MAY be empty.

#### Scenario: Metric reference
- **GIVEN** an objective containing `- **Indicator:** Template 3.4.1` and a recorded answer with the reference code `3.4.1` and the quote `Template 3.4.1`
- **WHEN** the objectives are parsed
- **THEN** the objective is `parsed` with the reference code `3.4.1`

#### Scenario: Malformed reference code
- **GIVEN** two recorded answers with the reference code `3.4.1; 3.4.2`
- **WHEN** the objectives are parsed
- **THEN** the objective is `unavailable`

### Requirement: A failed parse never yields part of an objective
When an answer fails the check twice, or no answer is available, the objective SHALL be `unavailable` with a cause. It SHALL keep its number, title and text, and SHALL have no conditions. Other objectives SHALL be parsed as usual. The log SHALL have a `warning:` line naming the objective and the cause.

#### Scenario: One objective fails
- **GIVEN** the sample file, a valid recorded answer for objective `2` and two invalid answers for objective `7`
- **WHEN** the objectives are parsed
- **THEN** objective `2` is `parsed`, objective `7` is `unavailable` with title `Water reuse` and no conditions
- **AND** the log has a `warning:` line with `objective=7`

#### Scenario: No key
- **GIVEN** the sample file and no Anthropic key
- **WHEN** the objectives are parsed
- **THEN** no request is sent, both objectives are `unavailable` with the cause `no Anthropic API key`, and the data years are still `2022, 2023`
- **AND** the log has one `warning:` line saying that the objectives were not parsed for lack of a key

### Requirement: Objectives report
The system SHALL log one `info:` line starting with `objectives:` that gives the number of objectives found, parsed and unavailable, the data years, the split method, and the calls and cache hits of this step. For each parsed objective it SHALL log one `info:` line with its reading rule and condition counts, and one line per condition, each with the field `objective=<number>`.

#### Scenario: Report line
- **GIVEN** the sample file with valid recorded answers for both objectives
- **WHEN** the objectives are parsed
- **THEN** the log has an `info:` line containing `objectives: found 2`, `parsed 2`, `unavailable 0`, `years 2022, 2023`, `split code` and `calls 2`
- **AND** it has an `info:` line with `objective=7` that names condition `c1` with `>= 30`

#### Scenario: Second run from the cache
- **GIVEN** the sample file parsed once with valid answers
- **WHEN** it is parsed again
- **THEN** the objectives line contains `calls 0` and `cached 2`, and the parsed objectives are the same
