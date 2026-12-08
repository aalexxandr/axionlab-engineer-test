# esgcheck

`esgcheck` checks a company's data room against a list of sustainability objectives. For every objective and year it writes one CSV row with a status (`met`, `not met` or `needs review`), the proving documents, a confidence and a short reason.

> **Status:** the command validates its inputs, reads the whole data room into addressed text (PDF, Excel and CSV, scanned pages through the model), builds a catalogue of the documents and the company perimeter, turns the objectives file into checkable conditions and searches the data room for the evidence each condition needs. The CSV still holds only the header: the status rules are added stage by stage.

## Install

Python 3.12, 3.13 or 3.14 is required.

With [uv](https://docs.astral.sh/uv/) (recommended):

```
uv sync --extra dev
```

With plain pip:

```
python3.13 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Only pip packages are used. No system packages are needed.

## Keys

Copy `.env.example` to `.env` and fill in the keys. `.env` is never committed.

```
cp .env.example .env
```

| Variable | Used for |
|---|---|
| `ANTHROPIC_API_KEY` | Claude: reading scans (Haiku 5.5 by default, `ESGCHECK_OCR_MODEL_ID`), cataloguing documents, parsing the objectives, extracting evidence (Sonnet 5.5) |
| `TYPESAFE_API_KEY` | Jev (TypeSafe): an independent second model that answers yes/no questions over the original text |

Values in the process environment win over `.env`. A missing key never stops the program: it is reported as `not available`. Without the Jev key, the program warns, Claude looks through the documents in its place when evidence seems to be missing, and later stages will cap the confidence of `met` rows.

Models, the pinned Jev version (`jev-1.14.0`), thresholds and caps are settings with defaults. Any of them can be overridden with `ESGCHECK_<NAME>`, as listed in `.env.example`. Moving Jev aliases such as `jev-latest` are rejected, so that two runs use the same model.

## What the data room reader supports

| Format | What is read | Address of a piece of text |
|---|---|---|
| `.pdf` with a text layer | text page by page | `page 3` |
| `.pdf` scans (pages that are mostly an image) | transcribed by Claude Haiku, numbers flagged `numbers_unverified` | `page 3` |
| `.xlsx` | every sheet, hidden ones included, row by row; stored formula values, recomputed (simple formulas only) when missing; cell comments; the business number of a row such as `4.1.2` | `Sheet!12` |
| `.csv` | delimiter `;`, `,` or tab detected; UTF-8, UTF-16/32 with a mark, Windows-1252 | `row 5` |

Any other file (for example `.xls`, `.xlsm`, `.docx`, images) is listed as unsupported in the log and not read. A damaged, empty or password-protected file is reported with a short cause and never stops the run. Hidden files and folders (names starting with `.`) and Office lock files (`~$...`) are skipped without a line; symbolic links to files are read, links to folders are not followed and broken links are ignored.

Scanned pages need `ANTHROPIC_API_KEY`. Without it the run still works: those pages stay empty with the flag `not_recognized` and the log has one `warning:` line with the number of pages not recognised. If the model fails for a page, the warning names the file, the page and the cause.

Model answers are cached in `.cache/model/` (inside the folder the command is run from; `ESGCHECK_CACHE_DIR` changes it) under a hash of the model, the prompt and the page image, so a second run of the same data room makes no model call (the log line shows `calls 0 | cached N`). Delete the folder to start over. The extraction itself (PDF, Excel, CSV) is cheap and is redone on every run.

Known limits of the reader:
- Dates written only with digits are read day first (`03/04/2025` is 3 April 2025). Month-first numeric dates are not supported; dates with a month name are read in Dutch, French and English.
- Number formats of Excel cells are not carried over: a percentage cell shows its value (`0.153`, not `15.3 %`).
- Only simple Excel formulas are recomputed (`+ - * /`, parentheses, `SUM`, `AVERAGE`, `MIN`, `MAX`, ranges, other sheets); anything else keeps the formula text with the flag `formula_unresolved`.
- Numbers read from scans are not yet cross-checked by a second reader.
- Whole files are read into memory; there is no streaming for very large files.

## The catalogue and the perimeter

After the data room is read, the run builds two things for the later stages. Both use Claude Sonnet 5.5 and need `ANTHROPIC_API_KEY`; neither writes anything to the CSV yet.

**The catalogue** has one card per document: who it is about, who issued it, its reliability (`third_party`, `primary_record` or `self_declared`: the company's own statement can support `not met` but never `met`), the document date and the period of its data (two separate fields), its languages, a short summary, topics, and for workbooks and CSV files an outline of sheets and rows. The data room's company is found from the names in the cards, and each card is marked `own`, `other` or `unknown`. A file that cannot be read (unsupported, damaged or a scan with no recognised page) gets a card from its path alone. A document that is longer than `ESGCHECK_CATALOGUE_MAX_INPUT_CHARS` is shortened, and its card says so.

**The perimeter** lists the entities and sites of the company with the dates of operational control, each date backed by an event and a quote that code has checked against the document: a quote that is not in the document is discarded. Dates are never taken from the document's date. The boundary the company declares for its own reporting is kept apart, and where it differs from the control dates (for example a site declared as excluded for a year in which it was controlled part of the time) the run logs a `warning:`. Only own documents that describe the company structure are sent, up to `ESGCHECK_PERIMETER_MAX_INPUT_CHARS`; larger documents are left out whole, with a warning.

The log shows two lines after `extraction:`, `catalogue: cards … | own … other … unknown … | third_party … | file_name … | unavailable … | calls … | cached …` and `perimeter: entities … | declared … | discarded … | discrepancies …`.

Cost: one Sonnet call per readable document, one for the company, one for the unreadable files (more when there are very many) and one for the perimeter, run in parallel (`ESGCHECK_MAX_PARALLEL_REQUESTS`). The `calls` figure counts every request sent, so retries after a temporary failure raise it. Answers are cached like the scans, so a second run makes no call.

Without a key nothing is sent: every card has the status `code_only` (path and outline only), the perimeter is empty, and the log has two `warning:` lines. A rejected key or a failed request is a warning, never an error: the run goes on and exits with code 0.

Prompts are versioned files in `esgcheck/prompts/` and are chosen by settings (`ESGCHECK_CATALOGUE_CARD_PROMPT_VERSION`, `ESGCHECK_CATALOGUE_COMPANY_PROMPT_VERSION`, `ESGCHECK_CATALOGUE_FILE_NAME_PROMPT_VERSION`, `ESGCHECK_PERIMETER_PROMPT_VERSION`).

## The objectives

The objectives file is Markdown in UTF-8, with or without a byte order mark. Code splits it by its headings: a heading `<number>. <title>` (or `<number>)`) is one objective, and the sections with the counting rules and the definitions are found by their headings. The data years are read from the counting rules; when none is named there, `ESGCHECK_DEFAULT_DATA_YEARS` is used, with a warning. If the headings do not give this structure, Claude Sonnet 5.5 says on which lines the objectives and the two sections are written (it only locates text, it does not rewrite it).

Each objective is then parsed by one Sonnet request into:
- the date on which it is read (a day, or the whole data year);
- its conditions, numeric (comparator, threshold, unit, base) or semantic, with deadlines, and how they combine (`all` / `any`);
- the documents its evidence line asks for and what each must show;
- the standards or laws it relies on without defining them;
- yes/no questions for Jev, and search keywords in the languages of `ESGCHECK_KEYWORD_LANGUAGES`;
- cited indicator codes and special cases.

Code checks every answer: its shape, that each quote is in the objectives file, that a threshold is written in its quote with the same value, that every condition is used in the logic, and so on. An answer that fails is asked for once more with the problems named; if it fails again, the objective is `unavailable`, with a warning, and the others are unaffected. Nothing from a rejected answer is used.

The log shows one line `objectives: found …, parsed …, unavailable …, years …, split code|model|none, calls …, cached …`, then for each parsed objective one line with its reading rule and logic and one per condition, marked `objective=<number>`. Read these lines to see how an objective was understood. The parse is not written to a file of its own yet.

Cost: one Sonnet call per objective, plus one when the model has to split the file, in parallel and cached like the other calls. Without a key the file is still split by its headings and the data years are read, but no objective is parsed: one `warning:` line says so (and a file the headings cannot split then gives no objectives). `ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS` limits what is sent: the whole file for the split, and for a parse the objective together with the counting rules and the definitions. Over the limit nothing is sent and nothing is shortened.

The prompts are chosen by `ESGCHECK_OBJECTIVE_PARSE_PROMPT_VERSION` and `ESGCHECK_OBJECTIVES_SPLIT_PROMPT_VERSION`; `ESGCHECK_JEV_QUESTION_MAX_CHARS` limits the length of a question.

## The evidence

For each parsed objective the run looks for the facts that bear on its conditions in each data year:

- **Candidates** are found three ways: by the keywords of the conditions in the text, by the reference codes of spreadsheet rows, and by asking Claude which documents of the catalogue may matter. A candidate cannot be passed over in silence: each one gives a fact or is rejected with a reason, and what an answer skips is asked once more.
- **Extraction** is one request per objective over the whole data room (kept in the provider's prompt cache, so that only the first request pays for it in full). A data room over `ESGCHECK_EVIDENCE_MAX_DATAROOM_CHARS` is cut down to each objective's candidate documents, with a warning.
- **Code checks every fact**: the quote must be in the page or row it names, a number must be in the quote, a date must be written there. What fails is discarded and kept apart with the reason.
- **Absence is checked** before anything is called missing: Jev is asked about every readable document, and a document it flags (`ESGCHECK_JEV_ABSENCE_THRESHOLD`) is read again by Claude. Without Jev, Claude scans the documents in batches. A gap is `absent` only when everything was checked, otherwise `unconfirmed`. Files and scanned pages nobody could read are listed.

The run logs one `evidence:` line with the totals (`jev cached` counts cached answers, one per question, while `jev calls` counts requests) and then, for each objective and year, the documents and places of the facts and the evidence elements still without proof:

```
info: evidence: objectives searched 2, unavailable 0 | facts 1, discarded 0 | absence: found 0, absent 7, unconfirmed 0 | unread 0 | calls 4, cached 0 | jev calls 1, jev cached 0
info: documents: water.csv (row 2) | without proof: e1.1 mains meter: absent objective=7 year=2022
```

Cost: for each objective one request for the catalogue suggestions, one extraction (a second when candidates were skipped) and, when documents were flagged, a re-read (several when they exceed `ESGCHECK_REREAD_MAX_INPUT_CHARS`); and, when something is missing, at least one Jev request per readable document (none for answers already cached), more for long documents and many questions (`ESGCHECK_JEV_MAX_STATE_CHARS`, `ESGCHECK_JEV_MAX_REQUEST_CHARS`). Without Jev, Claude's scan sends one request per batch of `ESGCHECK_ABSENCE_BATCH_CHARS`.

Limits that change what is looked at: `ESGCHECK_CANDIDATE_CAP` bounds the keyword candidates of a condition; a flagged document larger than `ESGCHECK_REREAD_MAX_INPUT_CHARS` is not read again, which leaves its gaps `unconfirmed`.

Evidence answers may be long (`ESGCHECK_EVIDENCE_MAX_TOKENS`, `ESGCHECK_EVIDENCE_TIMEOUT_SECONDS`, `ESGCHECK_EVIDENCE_EFFORT`). Jev answers are cached in `.cache/jev/`. The prompts are chosen by `ESGCHECK_EVIDENCE_CANDIDATES_PROMPT_VERSION`, `ESGCHECK_EVIDENCE_EXTRACT_PROMPT_VERSION` and `ESGCHECK_ABSENCE_SCAN_PROMPT_VERSION`.

## What a run costs

Every model answer is logged with its tokens and estimated price, and a run ends with its totals, also when it is interrupted:

```
info: spend: requests 2, input tokens 2000, output tokens 1000, cost about $0.0140, refused 0
info: spend: prompt objective_parse_v2: requests 2, input tokens 2000, output tokens 1000, cost about $0.0140
```

Two limits stop a run from spending more than expected:

| Setting | Default | Meaning |
| --- | --- | --- |
| `ESGCHECK_MAX_MODEL_REQUESTS` | 500 | requests sent in one run, Jev's and retries included |
| `ESGCHECK_MAX_RUN_COST_USD` | 5.00 | no further request once the estimated cost has reached it |

A run that reaches a limit sends nothing more, logs one warning, treats as unavailable what it could not send and has no cached answer for, writes the CSV and exits with code 0; `refused` counts what was not sent. Accepted answers stay cached, so a second run with a higher limit does not pay for them again; an answer that was rejected or cut off is requested and paid for again. With either limit at `0` nothing is sent: a free run over the cached answers (the keys must still be set, `TYPESAFE_API_KEY` too for Jev's cached answers to be read).

The price is an estimate from `ESGCHECK_MODEL_INPUT_USD_PER_MTOK`, `ESGCHECK_MODEL_OUTPUT_USD_PER_MTOK`, `ESGCHECK_OCR_INPUT_USD_PER_MTOK`, `ESGCHECK_OCR_OUTPUT_USD_PER_MTOK`, `ESGCHECK_MODEL_CACHE_WRITE_USD_PER_MTOK`, `ESGCHECK_MODEL_CACHE_READ_USD_PER_MTOK` and `ESGCHECK_JEV_INPUT_USD_PER_MTOK` (US dollars per million tokens, of the main model, of the scan model and of Jev); change them when you change a model ID. It is not the bill: a request that fails or times out is counted without tokens, although the provider may charge it, and requests already open when the cost limit is reached are completed, so a run can end above it. The limits are per run; for a limit across runs, set a spend limit in the Anthropic console.

## Run

```
python -m esgcheck <objectives.md> <dataroom/> <output.csv>
```

With uv, put `uv run` in front. Example:

```
uv run python -m esgcheck objectives.md dataroom/ out.csv
```

The output is a UTF-8 CSV with the columns `objective_no, year, status, value, proving_document, confidence, reason`. Progress, the extraction report, warnings and the elapsed time go to standard error. Wrong arguments exit with code 2 and a usage message; unusable inputs or settings exit with code 1 and one line starting with `error:`. An existing output file is only replaced when the run succeeds.

## Develop

One command runs the four automated checks (`pytest`, `ruff check`, `ruff format --check`, `mypy --strict`):

```
make check
```

With a plain pip environment that is already activated, use `make check RUN=`.

The project follows spec-driven development with OpenSpec: the specs in `openspec/` describe the behaviour, and every behaviour has a test written first. Tests never call a model: they use synthetic documents and recorded responses.
