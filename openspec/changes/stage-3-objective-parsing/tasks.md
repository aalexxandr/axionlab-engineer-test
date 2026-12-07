# Tasks

Each numbered group is one review and test cycle (see `CLAUDE.md`). Work on the branch `stage-3-objective-parsing` and record `base` before each group. All tests use synthetic objectives files and recorded model answers, never task file text. Expected values (dates, cleaned keywords, problem lists) are written by hand from the spec scenarios. Each group updates `KNOWN_LIMITATIONS.md` with its own deliberate omissions.

## 1. Settings and prompt placeholders

- [x] 1.1 Test first, then code: the six new settings and their defaults (`objective_parse_prompt_version`, `objectives_split_prompt_version`, `objectives_max_input_chars`, `keyword_languages`, `default_data_years`, `jev_question_max_chars`). Verify "Defaults without any override" and "Lists from the environment" of the runtime-settings delta, with a literal expected value for each setting.
- [x] 1.2 Test first, then code: validation of the two prompt versions (existing prompt-name check), of the two limits, of the language list (distinct two-letter lower-case codes) and of the year list (distinct years 1900–2100, stored in ascending order). Add placeholder files `objective_parse_v1.md` and `objectives_split_v1.md`; groups 3 and 5 rewrite them. Verify every scenario of "Objective parsing settings are validated" through `main`, with exit code 1 and the variable name in the error.
- [x] 1.3 Add the new variables, commented out, to `.env.example`. Verify that the consistency test with `.env.example` passes with them and fails when one is missing.

## 2. Splitting the objectives file by code, and the data years

- [x] 2.1 Test first, then code: the data model of the split (`ObjectivesFile`, `Objective` with status and cause) and the heading split (D2): objective headings at any level with `.` or `)`, numbers as written, text up to the next heading of the same or a higher level, counting-rules and definitions sections found by heading word stems. Test headings must not copy headings of the task files. Verify "Sample file", "Objective text stops at a higher heading" and "Number with a closing parenthesis".
- [x] 2.2 Test first, then code: when the fallback is needed (no objective, a duplicate number, no counting-rules section). With no model available, the result is no objectives and a `warning:` line. Verify "Duplicate number" and "Empty file" with no key, and that a file without a definitions section is split by code with empty definitions.
- [x] 2.3 Test first, then code: the data years (D4). Verify "Years written with data", "Fiscal years" and "No year in the counting rules", plus `data year 2021` and a year outside 1900–2100 that is ignored.
- [x] 2.4 Record in `KNOWN_LIMITATIONS.md`: the heading words that identify the sections, and data years read from English wording only. Verify that both entries name the fallback that applies.

## 3. Split fallback by the model

- [x] 3.1 Write the prompt `objectives_split_v1.md` and its schema with `prompt-engineering-patterns`: numbered lines in, line ranges out, `null` for a missing section, an invented example. Verify that it loads and that the settings check accepts its version.
- [x] 3.2 Test first, then code: the line-numbered request text, the range check (D3), and the split built from checked ranges through `ask_json`. Verify "File without headings", "Overlapping ranges twice" and "Range that does not start at its number" with a scripted transport.
- [x] 3.3 Test first, then code: a file over `objectives_max_input_chars` is not sent; the result is a `warning:` line and no objectives. Verify with a limit of `1000` and a 2000-character file without headings, and a recording transport that receives nothing.

## 4. The parse: data model, checks and per-year dates (code only)

- [x] 4.1 Test first, then code: the parse types (D8) and the answer schema (D5). Building a parse from a valid answer keeps every field. Verify "Water objective from a recorded answer" and "Read on 31 December" by calling the check and the builder directly on recorded JSON.
- [x] 4.2 Test first, then code: quote matching on plain text with Markdown emphasis removed, as a public function in `quotes.py` next to the document matcher; the stage 2 quote tests must still pass. Then the quote check of every quoted element against its named source. Verify "Quote without emphasis markers", "Quote from another objective", and a quote whose source is `definitions` and is found only there.
- [x] 4.3 Test first, then code: the numeric checks (required fields, kinds, comparators, denominator for `share` and `rate`, written threshold inside the quote with the same value, number words `zero` to `ten`, `5.0` equals `5`). Verify "Written threshold with another value", "Threshold written as a word" and "Share without a denominator".
- [x] 4.4 Test first, then code: the reading rule and deadline checks (kinds, sources, real month and day, offset 0–2), the logic check (unique ids, every condition exactly once, no unknown leaf, depth ≤ 4), and the evidence, definition and norm checks. Verify "Impossible day", "Alternative conditions", "Condition left out of the logic", "Unknown condition in the logic", "Unknown evidence item", "Unknown definition", "Legal obligation implied by the objective", "Norm without a name" and "Deadline in the next year".
- [x] 4.5 Test first, then code: the question checks (coverage per condition, element and semantic condition, trailing `?`, length limit, placeholders `year` and `reading_date` only, malformed braces), the keyword cleaning and per-language check, and the reference codes and special cases. Verify "Semantic condition without a verification question", "Evidence element without an absence question", "Unknown placeholder", "Question too long", "Keywords are cleaned", "Language missing", "Metric reference" and "Malformed reference code".
- [x] 4.6 Test first, then code: the per-year dates (D7) and the filling of question placeholders. Verify "Point rule", "Point rule in the following year", "Period rule", "29 February" and "Placeholders filled per year", with dates written by hand.
- [x] 4.7 Record in `KNOWN_LIMITATIONS.md`: number words only in English and only up to ten; metric ranges are not expanded by code; the strict quote check applies to objective quotes as well. Verify that each entry says what happens when the limit is hit.

## 5. The parse run: prompt, requests and report

- [x] 5.1 Write the prompt `objective_parse_v1.md` with `prompt-engineering-patterns` (D9): condition granularity, numeric versus semantic, the base as defined, deadline versus reading rule, implied external norms, standalone Jev questions with "yes" meaning the condition holds, keywords per language, quotes with their source, `null` instead of a guess, invented examples only. Verify that it loads, that the settings check accepts its version, and that it contains no text from the task files (`grep` against `input_data/objectives.md` for every sentence of the prompt).
- [x] 5.2 Test first, then code: the request text (D5 blocks, `keyword languages:` line) and one request per objective through `map_parallel`, with results in file order. Verify "Request content" with a recording transport, and a transport that answers in a shuffled order. The schema goes with the prompt, not as structured output. Verify with a recording SDK client that the arguments have no `output_config` and that the system text holds the schema.
- [x] 5.3 Test first, then code: an objective over `objectives_max_input_chars` is not sent; a failed check twice or a failed request gives `unavailable` with its cause, a `warning:` line with `objective=<number>`, and no conditions; without a key nothing is sent. Verify "Objective over the limit", "Invented quote, then corrected", "One objective fails" and "No key".
- [x] 5.4 Test first, then code: the `objectives:` line, one line per parsed objective and one per condition, all with `objective=<number>`; the cache on a second run. Verify "Report line" and "Second run from the cache".
- [x] 5.5 Record in `KNOWN_LIMITATIONS.md`: an all-or-nothing parse, keywords only in the configured languages, and the parse kept in memory and in the log until stage 8. Verify that each entry names the setting or stage involved.

## 6. CLI integration and documentation

- [ ] 6.1 Test first, then code: the CLI reads the objectives file as `utf-8-sig` during the input check and reports a decode error as an input error. Verify "Objectives file in another encoding" and "Byte order mark", and that every earlier input-validation test still passes.
- [ ] 6.2 Test first, then code: `main` parses the objectives after the perimeter and logs the `objectives:` line after `perimeter:`; the CSV stays header-only. Update the scripted transports of the earlier CLI tests whose stub file `# Objectives` now triggers the split fallback, using recorded split answers with no objectives, without weakening what those tests check. Verify "Run with recorded answers", "Stub objectives file" and "Run without a key", and that the whole suite passes.
- [ ] 6.3 Update the README: what the objective parse produces, the new settings, the split fallback, what happens without a key, and the cost of one call per objective. Verify that every command in the README still runs as written.

## 7. The real objectives file

- [ ] 7.1 Integration check, not a unit test (local data, never committed): run `python -m esgcheck input_data/objectives.md input_data/dataroom/ out.csv` twice with an Anthropic key. Read the parse of all ten objectives in the log against the file by hand: conditions, logic, bases, reading rules, deadlines, evidence items, external norms, questions and keywords. Check the three points of the done-when criterion in the proposal. Check that the split method is `code` and that the second run shows `calls 0` on the `objectives:` line. Record in `plan.md` the calls, the time, every wrong parse and the prompt fix that resolved it; errors are fixed in the prompt (as `objective_parse_v2` if v1 has been committed), never in code.

## Workflow follow-up

- After every group has passed review and manual testing and 7.1 meets the done-when criterion, run `openspec-archive-change`, then tick the stage 3 items in `plan.md`.
- Merge into `main` only with the owner's approval.
