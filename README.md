# esgcheck

`esgcheck` checks a company's data room against a list of sustainability objectives. For every objective and year it writes one CSV row with a status (`met`, `not met` or `needs review`), the proving documents, a confidence and a short reason.

> **Status:** project skeleton. The command runs, validates its inputs and writes the CSV header; the document analysis is added stage by stage.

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
| `ANTHROPIC_API_KEY` | Claude Sonnet 5.5: reading scans, cataloguing documents, extracting evidence |
| `TYPESAFE_API_KEY` | Jev (TypeSafe): an independent second model that answers yes/no questions over the original text |

Values in the process environment win over `.env`. A missing key never stops the program: it is reported as `not available`. Without the Jev key, the program warns and later stages will cap the confidence of `met` rows.

Models, the pinned Jev version (`jev-1.14.0`), thresholds and caps are settings with defaults. Any of them can be overridden with `ESGCHECK_<NAME>`, as listed in `.env.example`. Moving Jev aliases such as `jev-latest` are rejected, so that two runs use the same model.

## Run

```
python -m esgcheck <objectives.md> <dataroom/> <output.csv>
```

With uv, put `uv run` in front. Example:

```
uv run python -m esgcheck objectives.md dataroom/ out.csv
```

The output is a UTF-8 CSV with the columns `objective_no, year, status, value, proving_document, confidence, reason`. Progress, warnings and the elapsed time go to standard error. Wrong arguments exit with code 2 and a usage message; unusable inputs or settings exit with code 1 and one line starting with `error:`. An existing output file is only replaced when the run succeeds.

## Develop

One command runs the four automated checks (`pytest`, `ruff check`, `ruff format --check`, `mypy --strict`):

```
make check
```

With a plain pip environment that is already activated, use `make check RUN=`.

The project follows spec-driven development with OpenSpec: the specs in `openspec/` describe the behaviour, and every behaviour has a test written first. Tests never call a model: they use synthetic documents and recorded responses.
