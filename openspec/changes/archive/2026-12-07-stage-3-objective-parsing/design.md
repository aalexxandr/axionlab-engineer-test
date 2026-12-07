# Design

## Context

The CLI already checks that the objectives file exists, but never reads it. Stages 1–2 provide the structured text request path that this change reuses (`ModelClient.ask_json` with a JSON schema, a check function, one corrected retry, a content-hash cache, `map_parallel`), the strict quote matcher (`esgcheck/quotes.py`, values compared through `esgcheck/values.py`), versioned prompt files and the logging helpers with an `objective=` field.

The objectives file of the task is Markdown: a counting-rules section, objectives under numbered headings, and a definitions section. Unseen objectives may come in the same layout, but the layout is not guaranteed.

See `proposal.md` for the motivation and the scope, and the delta specs for the required behaviour.

## Goals / Non-Goals

**Goals:**
- Give later stages one checked, typed description of each objective. Stage 4 needs the keywords, reference codes, evidence items and absence questions. Stage 5 needs the numeric conditions with their bases and deadlines. Stage 6 needs the semantic conditions, the verification questions and the logic. Stage 7 needs the logic and the reading dates.
- Keep the parse independent of the data room. The model sees only the objectives file, so the Jev questions and keywords cannot be shaped by document content.
- Accept a parse only as a whole. A parse that drops a condition could turn into a false `met` later.

**Non-Goals:**
- Persisting the parse as a file. It lives in memory and in the model cache, and the log shows it until the stage 8 journal exists.
- Expanding metric ranges (`3.4.1 to 3.4.3`) into codes by code. The model lists the codes; stage 4 decides how to match them.

## Decisions

### D1. Components and who does them

| Component | Done by | Why |
|---|---|---|
| Split by headings, counting-rules and definitions sections | code | A Markdown heading is a fixed pattern |
| Split fallback for other layouts | Sonnet, one call; code checks the line ranges | Recognising objectives in free text is text work. Line ranges are cheap to check |
| Data years | code | The years are written next to `data` or `FY`; a pattern finds them, and a wrong guess by a model would shift every row |
| Reading rule, conditions, logic, evidence items, norms, questions, keywords, reference codes, special cases | Sonnet, one call per objective | Reading the rules of an objective and translating keywords is text work |
| Quote, threshold, date, logic, reference, question and keyword checks | code | Rules that code can decide; project rule that every model quote is checked |
| Per-year reading dates, periods, deadlines, question placeholders | code | Date arithmetic |
| Jev | not used | This stage writes the questions; asking them is stage 4.4 and stage 6. Jev answers questions over documents, and here there is no document to ask about |

### D2. Split by code

A line is an objective heading when it matches `^#{1,6}\s+(\d+[A-Za-z]?)\s*[.)]\s+(\S.*?)\s*#*\s*$`. Emphasis markers (`**`, `__`, `*`, backtick) are removed from a heading before it is read, so `**5. Title**` is an objective. The number is kept as written (`15`, `4a`). The objective text runs from its heading line to the line before the next heading whose level is the same or higher (fewer or equal `#`).

The counting-rules and definitions sections are headings whose case-folded title matches one of the word stems kept as module constants:
- counting rules: a word of the title is `count`, `counts`, `counted` or `counting` (so `Country` does not match), or starts with `scor` or `assess`, or the title is `rules`;
- definitions: a word of the title starts with `definition`, `glossar` or is `terms`.

These are generic layout stems, not task content, so they stay in code rather than in settings. Any other layout goes to the model fallback.

Only headings without a number are section headings, so an objective titled with one of these words (`Risk assessment`) stays an objective. A heading whose section holds an objective heading is not a section either: it is a title above the objectives. Nor is a sub-heading inside an objective: it belongs to that objective. When the split fails, the sections found by headings are kept, so the data years are still read from them. When no split is usable, the split method is `none`.

The fallback is triggered by: no objective heading, a duplicate number, or no counting-rules section. A missing definitions section is not a trigger, because a file may have no definitions; the definitions text is then empty.

*Alternative:* always let the model split. Rejected: it costs a call, and code is exact on the layout we know.

### D3. Split fallback

The request text is the whole file with each line prefixed by its 1-based number (`0007| …`). The answer gives `counting_rules` and `definitions` as `{start, end}` or `null`, and `objectives` as `[{number, title, start, end}]`. The check verifies that:
- every range lies within the file and has start ≤ end;
- no two ranges overlap;
- objective numbers are unique, and titles are not empty;
- the first line of each objective range contains its number as a separate token (`(?<![\w.])<number>(?![\w])`).

A file over `objectives_max_input_chars` is not sent (spec: "Input limit for objective requests").

### D4. Data years

Pattern over the counting-rules text, case-insensitive:
- `\b(\d{4})\s+data\b`;
- `\bdata(?:\s+year)?\s+(\d{4})\b`;
- `\bFY\s?(\d{4})\b`.

Only years from 1900 to 2100 count. The result is sorted and has no duplicates. A year that is merely mentioned (`adopted in 2019`) does not count. The fallback is `default_data_years`, with a warning.

*Alternative:* the model returns the years with a quote. Rejected: code can decide this, and the model's answer per objective should not be able to change the years of all rows. The cost is that a counting section in another language falls back to the default years (recorded in `KNOWN_LIMITATIONS.md`).

### D5. The parse request

The input text has fixed headed blocks, so quotes can name their source:

```
== objective ==
<objective text>
== counting_rules ==
<counting-rules text>
== definitions ==
<definitions text>
keyword languages: en, nl, fr
```

The schema (abridged) is:

```
number, title
reading: {kind: point|period, month, day, year_offset, source, quote}
conditions: [{id, type: numeric|semantic, quote, statement,
              numeric: {quantity, kind: share|rate|count|amount, comparator, threshold,
                        threshold_text, unit, numerator, denominator} | null,
              deadline: {month, day, year_offset, quote} | null,
              evidence_items: [id], definitions: [term],
              external_norms: [{name, used_for}],
              keywords: {<lang>: [..]}}]
logic: {op: all|any, items: [<condition id> | <logic>]}
evidence: {quote, items: [{id, document_type, elements: [{id, text}]}]}
questions: [{kind: absence|verification, target: <condition or element id>, text}]
reference_codes: [{code, quote}]
special_cases: [{text, quote}]
```

Every quote has a `source` (`objective`, `counting_rules` or `definitions`). Quotes from the counting rules matter for the reading rule, because the task file states it there.

The cache key is the existing one: model, prompt version, prompt text, input text and schema. Changing the keyword languages changes the input text, so it misses the cache as it should.

The parse request does not use structured output: the API refuses this schema ("compiled grammar is too large"), also in simplified and in halved form. The schema is sent as text after the prompt in the system message. Code checks the shape, as it does for every answer; a wrong shape or text around the JSON gets the one corrected retry. The schema stays part of the cache key. The split request keeps structured output.

*Alternative:* split the parse into several structured requests. Rejected: even half of the schema is refused, so it takes three or more requests per objective, with condition and evidence ids to keep consistent between them.

### D6. Checks in code

The checks are one pure function per answer. It returns a list of problems that name the element, for example `condition c1: quote not found in objective`. The existing client sends this list back in the one corrected retry.

- **Quotes.** Both sides are stripped of `*`, `_` and backticks, then matched with the strict matcher of `quotes.py`. That matcher normalises spacing and case and compares values. The matcher becomes available on plain text: a small public function next to `find_quote_unit`, with no behaviour change for stage 2.
- **Thresholds.** `threshold_text` must be inside the condition's quote after the same normalisation. Its value is read with `find_values`; exactly one value is expected, and a percent sign is ignored for the comparison. If it holds no digit, a fixed English word table from `zero` to `ten` is used. The value must equal `threshold` (compared as normalised decimal strings, so `5.0` equals `5`).
- **Dates.** `date(2000, month, day)` must exist. The year 2000 is a leap year, so 29 February is allowed in a rule.
- **Logic.** A walk collects the leaves. They must equal the set of condition ids, with no repeats. Depth is limited to 4.
- **References.** Evidence item ids and element ids must be unique. Conditions may only name existing items. Definition terms must occur, case-folded, in the definitions text.
- **Questions.** Required coverage: one absence question per condition and per element, and at least one verification question per semantic condition. Every question must end with `?` and fit the length limit. Its placeholders, read with `string.Formatter().parse`, may only be `year` and `reading_date`. Malformed braces fail.
- **Keywords.** Cleaned first (trim, lower case, deduplicate, drop words under 3 characters). The check then runs on the cleaned lists, and the cleaned lists are what is kept.
- **Reference codes.** Each must match `[A-Za-z0-9]+(\.[A-Za-z0-9]+)*`, and its quote is checked.

### D7. Per-year dates

`point`: `date(year + year_offset, month, day)`. A 29 February in a non-leap year becomes 28 February. `period`: from 1 January to 31 December of the data year, with 31 December as the reading date. Deadlines use the `point` arithmetic. Question placeholders are filled with `str.format(year=…, reading_date=<ISO date>)`.

These are plain functions over the parsed objects, so stages 4–7 call them per year. Nothing is precomputed into the parse.

### D8. Data model

These are frozen dataclasses in `esgcheck/objectives/model.py`:
- `ObjectivesFile`: data years, counting-rules text, definitions text, split method, objectives;
- `Objective`: number, title, text, status `parsed` or `unavailable`, cause, and a `Parse` or `None`;
- the parse itself: `Parse`, `ReadingRule`, `Condition`, `NumericSpec`, `Deadline`, `Logic`, `EvidenceItem`, `Element`, `Norm`, `Question`, `ReferenceCode`, `SpecialCase`.

Later stages depend on these types, not on the JSON.

### D9. Prompts

`objective_parse_v2.md` (v1 was replaced after the first run on a real file) and `objectives_split_v1.md` are written with `prompt-engineering-patterns`:
- the role and the inputs;
- condition granularity: split at every requirement that can be checked on its own, and keep alternatives as `any`;
- whether the required thing is of the defined kind is a condition of its own; other definitions add none;
- one figure that several kinds of case add up to is one condition, and counting rules are not conditions;
- a trigger on a company-wide figure is a numeric "nothing is required" route joined by `any`, so that code compares it; a trigger that picks out single items stays inside one semantic condition;
- numeric versus semantic;
- the base or denominator exactly as the objective or a definition states it;
- a deadline inside a condition is different from the reading rule;
- external norms include obligations that are implied but not defined ("what the law requires");
- Jev questions are standalone, ask about "this document", say "yes" when the condition holds, and use `{year}`;
- keywords are words a document would contain, in each requested language, and not generic words;
- verbatim quotes with their source;
- `null` instead of a guess.

The examples are invented and do not come from the task file.

### D10. CLI

`_check_inputs` reads the objectives file with `utf-8-sig`. A decode error becomes an input error (exit 1, `error:` naming the file), before anything is written. The text is passed on. The objectives are parsed after `build_perimeter` and before the CSV is written, and the result is kept for later stages.

### D11. Test seams

These are the seams agreed for the project ("parsing of `objectives.md`" plus the model layer). All of them go through public functions, with recorded answers from a scripted transport. Tests never touch the network.

1. **Split by code:** synthetic Markdown in, objectives and sections out.
2. **Split fallback:** a recorded line-range answer in, objectives out, or a warning.
3. **Data years:** counting-rules text in, years and a warning out.
4. **Answer check:** recorded JSON in, the list of problems or a parse out. One test per spec scenario.
5. **Per-year dates:** a parse and a year in, dates out. The expected dates are written by hand.
6. **Parse run:** the sample file with a recording transport. The request content, parallel order, unavailable objectives, cache and report lines.
7. **CLI:** `main` with an injected transport.

## Risks / Trade-offs

- **[The model splits conditions too coarsely or too finely. Stage 6 then asks Jev the wrong questions.]** → Manual reading of all ten real parses in task 7.3, with fixes in the prompt only. The per-condition log lines make this review quick.
- **[An all-or-nothing check makes a whole objective `unavailable` because of one small slip, such as a quote with a typo.]** → The retry names each problem. The live run counts unavailable objectives. An unavailable objective is visible and later becomes `needs review` (reason 7), never a silent `not met`.
- **[Keywords miss the words the documents use.]** → Three languages, synonyms asked in the prompt. Stage 4 also uses the catalogue and the Jev absence check (4.4), so keywords are one of three paths.
- **[The data-year pattern is English only.]** → The fallback to settings with a warning; recorded in `KNOWN_LIMITATIONS.md`.
- **[The heading words for the sections do not match a new file.]** → The model fallback; a test with a file without headings.
- **[The threshold number-word table is English and stops at ten.]** → A threshold written in words beyond it fails the check twice and the objective becomes `unavailable`, which is visible. Extending the table is cheap if it happens.
- **[The model's reading rule contradicts a deadline in the objective text.]** → Both are kept with their quotes; stage 7 uses the reading rule and stage 5 the deadline. The prompt explains the difference.

## Migration Plan

Additive. The CSV contract does not change. New settings have defaults. One behaviour changes: an objectives file that is not UTF-8 now stops the run with exit code 1, where before it was ignored.

## Open Questions

- The default `jev_question_max_chars` (300) is a first estimate. The real questions in task 7.3 will show whether it needs tuning; only the default would change.
