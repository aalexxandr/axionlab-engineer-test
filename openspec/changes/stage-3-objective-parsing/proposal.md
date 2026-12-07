# Proposal

## Why

After stages 1 and 2 the system knows what is in the data room, but it still treats the objectives file as an opaque input. Evidence search (stage 4), the checks of stage 5 and the semantic checks of stage 6 all need each objective in a form they can work with:
- its separate conditions, numeric or semantic;
- the threshold, the unit and the definition of the base of each numeric condition;
- the date on which the objective is read, and any deadline inside a condition;
- what the evidence line demands, item by item;
- the external norms it relies on;
- the questions for Jev;
- search keywords in the data room's languages.

The system must do this for objectives it has never seen, so nothing may depend on an objective's number or wording.

This change implements stage 3 of the plan in full.

## What Changes

- **Splitting the objectives file by code.**
  - Code finds the Markdown headings of the form `<number>. <title>` and takes each one, with its text up to the next heading of the same or a higher level, as one objective.
  - It also finds the counting-rules section and the definitions section by their headings.
  - Objective numbers are kept as written (`15` stays `15`).
  - When code finds no objective, or finds a number twice, or finds no counting-rules section, one Sonnet call over the whole file returns line ranges for the objectives and the two sections. Code checks the ranges (inside the file, not overlapping, unique numbers, each range starts on a line that contains its number) and uses them. If that also fails, the run logs a warning and goes on with no objectives.
- **Data years from the counting rules, by code.** The years are the four-digit years written next to the word `data` or after `FY` in the counting-rules section. If there are none, the years come from a setting (default `2024, 2025`) with a `warning:` line.
- **One Sonnet call per objective.** It receives the objective's text, the whole counting-rules section and the whole definitions section. Code checks every answer. A failing answer gets one corrected retry; if it still fails, the objective is `unavailable` with a cause. A partial parse is never used. The answer holds:
  - the number and the title;
  - the **reading rule**: either "the state on a day" (month, day, and the offset in years from the data year) or "what happened during the data year". It comes with the section it was taken from and a verbatim quote;
  - the **conditions**, each with an id, a verbatim quote, the evidence items it relies on, the definitions it uses and the external norms it relies on. A condition can carry an optional **deadline** (month, day, year offset, quote).
    - a `numeric` condition has the quantity, its kind (`share`, `rate`, `count`, `amount`), a comparator, a threshold with the threshold as written, a unit, and the definitions of the numerator and of the base or denominator; `share` and `rate` must name a denominator;
    - a `semantic` condition says what must be established;
  - the **logic** that joins the conditions: nested `all` / `any` groups in which every condition appears exactly once;
  - the **evidence line**: its quote and its items. Each item names a document type and the elements it must cover;
  - the **external norms** (standards, laws or templates that are not defined in the file), each with its name and what it is used for;
  - the **Jev questions**, written from the condition and never from document content: an absence question for each condition and for each element of the evidence line, and one or more yes/no questions for each semantic condition, worded so that "yes" means the condition holds;
  - the **keywords** for each condition in each language of the setting `keyword_languages` (default `en`, `nl`, `fr`);
  - the **reference codes** that the objective cites (for example a metric number of a reporting template), used later to match business numbers of data room rows;
  - the **special cases** the objective states (exceptions and alternatives), each with a quote.
- **Checks by code** on every answer:
  - every quote must be found in the objective, counting-rules or definitions text it cites. Spacing, letter case and Markdown emphasis are ignored, and numbers and dates are compared by value;
  - a threshold's written form must be in its condition's quote, and its value must equal the threshold. Number words from `zero` to `ten` are accepted;
  - month and day must form a real date, and the year offset must be from 0 to 2;
  - condition ids must be unique, and the logic must use each condition exactly once;
  - every referenced evidence item must exist, and every definition term must appear in the definitions text;
  - each question must end with `?` and fit `jev_question_max_chars`. Its only placeholders may be `{year}` and `{reading_date}`;
  - each condition must have at least one keyword in each configured language after cleaning (lower case, duplicates and words under 3 characters removed).
- **Per-year dates by code.** For each objective and data year, code computes the reading date and the period counted. For each condition with a deadline, it computes the concrete deadline date. It fills `{year}` and `{reading_date}` in the questions.
- **Log.** One `objectives:` summary line: found, parsed, unavailable, years, and how the file was split (`code` or `model`). For each parsed objective, one `info:` line and one line per condition, with the `objective=` field. This lets the parse be checked by hand before the stage 8 journal exists.
- **CLI.** The run parses the objectives after the perimeter. An objectives file that is not valid UTF-8 is an input error: exit code 1 and an `error:` line. A file with no objectives gives a `warning:` line and exit code 0. Without an Anthropic key, splitting and data years still work by code, every objective is `unavailable` with the cause `no key`, and a warning is printed. The CSV stays header-only.
- **New settings:**
  - the parse and split prompt versions;
  - `objectives_max_input_chars`;
  - `keyword_languages`;
  - `default_data_years`;
  - `jev_question_max_chars`.

Out of scope:
- Asking Jev anything. Stage 3 only writes the questions; stage 4.4 and stage 6 ask them.
- Searching the data room with the keywords (stage 4.1), and matching reference codes to business numbers (stage 4).
- Evaluating conditions, thresholds or deadlines against facts (stages 5–7).
- CSV rows and the JSON journal (stage 8).
- Tests on other layouts of the objectives file (plan item P2). The model fallback for the split is in scope; a set of differently formatted files to test it is not.
- Choosing the keyword languages from the catalogue. They come from settings.
- Objectives written in a language other than English: the data-year rule by code reads English words only. Other layouts fall back to the default years with a warning.

Done when (stage 3 criterion of the plan, stated without task file content):
- the objective whose numeric threshold is a share of a headcount is split into its separate conditions (who the survey is sent to, what kind of survey counts, and the response share), and its numeric condition names its denominator as defined by the objective;
- an objective whose counting rule fixes the situation at the end of the data year gets 31 December of each data year as its reading date;
- the objective that excludes material whose sorting the law requires records that legal obligation as an external norm.

These are checked by a local run on the real objectives file. All ten parses are read by hand, and the result is recorded in `plan.md` and never committed. Errors are fixed in the prompt, not in code.

## Capabilities

### New Capabilities
- `objective-parsing`: splitting the objectives file into objectives, counting rules and definitions, with the model fallback; the data years; the parse of each objective into a reading rule, conditions, logic, evidence items, external norms, Jev questions, keywords, reference codes and special cases; the checks by code; per-year reading dates and deadlines; the `objectives:` report.

### Modified Capabilities
- `runtime-settings`: new settings for the two prompt versions, the input limit, the keyword languages, the default data years and the question length, with validation.
- `cli-entrypoint`: the run parses the objectives after the perimeter and logs them; an objectives file that is not UTF-8 is an input error; a file without objectives is a warning, not an error.

## Impact

- New package `esgcheck/objectives/`: splitting, data years, answer check, parse assembly, per-year dates, report. Two new prompt files: `objective_parse_v1.md` and `objectives_split_v1.md`.
- `esgcheck/quotes.py`: the existing strict matcher is reused on objective text, with Markdown emphasis removed before matching.
- `esgcheck/settings.py`, `.env.example`, README, `KNOWN_LIMITATIONS.md`: the new settings and limits.
- `esgcheck/cli.py`: reads the objectives file and calls the parser after the perimeter.
- No new dependencies.
- Tests use synthetic objectives files and recorded model answers only.
- Cost: one Sonnet call per objective (about 10–20), plus one call only when code cannot split the file. Repeated runs are served from the cache.
