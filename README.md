# esgcheck

`esgcheck` checks a company's data room against a list of sustainability objectives. For every objective and year it writes one CSV row with a status (`met`, `not met` or `needs review`), the proving documents, a confidence and a short reason.

> **Status:** the command validates its inputs, reads the whole data room into addressed text (stage 1: PDF, Excel and CSV, scanned pages through the model) and logs an extraction report. The CSV still holds only the header: cataloguing, evidence search and the status rules are added stage by stage.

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
| `ANTHROPIC_API_KEY` | Claude: reading scans (Haiku 5.5 by default, `ESGCHECK_OCR_MODEL_ID`), cataloguing documents, extracting evidence (Sonnet 5.5) |
| `TYPESAFE_API_KEY` | Jev (TypeSafe): an independent second model that answers yes/no questions over the original text |

Values in the process environment win over `.env`. A missing key never stops the program: it is reported as `not available`. Without the Jev key, the program warns and later stages will cap the confidence of `met` rows.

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
