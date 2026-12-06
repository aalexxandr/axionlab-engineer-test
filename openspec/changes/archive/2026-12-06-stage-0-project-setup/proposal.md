# Proposal

## Why

The repository has process files (skills, agents, OpenSpec) but no Python project. Every later stage needs a package that runs from one command, a test and quality-check setup, and one place for settings and keys. Doing this first lets every later change start with a failing test and a green `make check`.

## What Changes

- Python package `esgcheck` with `python -m esgcheck <objectives.md> <dataroom/> <output.csv>`. At this stage the pipeline is a stub: the command validates its arguments and writes a CSV that has the agreed header and no data rows.
- Settings module: model IDs, the pinned Jev version (`jev-1.14.0`, aliases such as `jev-latest` are rejected), thresholds and caps, the cache directory and the parallelism limit, all with defaults in one place. API keys are read from the environment (`ANTHROPIC_API_KEY`, `TYPESAFE_API_KEY`), optionally from `.env`. A missing key never stops the stub; it is reported as "not available".
- Logging setup (stage, objective, number of model calls, elapsed time) so later stages can use it as it is.
- Project tooling: `pyproject.toml` (pip-only dependencies, pinned Python version), `tests/` with synthetic fixtures, `ruff`, `mypy --strict`, and one command (`make check`) that runs `pytest`, `ruff check`, `ruff format --check` and `mypy --strict`.
- `.env.example`, README with the one-line run command and the key setup, `.gitignore` completed.
- Study notes on the Jev documentation (input limits, no batch endpoint, error codes, version choice), written to the local tracker, not to the repository.

## Capabilities

### New Capabilities
- `cli-entrypoint`: the command line interface: arguments, input validation, output CSV header, exit codes and error messages.
- `runtime-settings`: the settings and secrets: defaults for models, thresholds and caps, key loading from environment and `.env`, and behaviour when keys are missing.

### Modified Capabilities

None.

## Impact

- New files: `pyproject.toml`, `Makefile`, `src/esgcheck/` (or `esgcheck/`, see design), `tests/`, `.env.example`, README text.
- Dependencies (pip only): runtime `python-dotenv` and `typesafe-sdk` (the Jev client); dev `pytest`, `ruff`, `mypy`. Heavier packages (PyMuPDF, `anthropic`, `openpyxl`) are added by the stages that use them.
- No effect on the data room or on any CSV content.

## Out of Scope

- Text extraction, catalogue, objective parsing, evidence search, calculations, final status rules, journal and any model call (stages 1–8).
- Calibration of thresholds: stage 0 only gives them starting values from the plan.
- Any call to Jev or Anthropic, including a live check that the key and the version work (task 6.1, needs a key).
- Evaluation script and README sections on limits and Jev findings (stages 9–10).

## Done When

The command runs on an empty stub and writes a CSV with the correct header; the four automated checks pass with one command; a wrong argument count, a missing objectives file or a missing data room folder gives a short message and a non-zero exit code, with no traceback.
