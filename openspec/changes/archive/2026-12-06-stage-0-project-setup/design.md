# Design

## Context

Greenfield repository: process files only, no Python code. The machine has Python 3.14 and `uv`, no `pip` on `PATH`. Requirements are in `specs/cli-entrypoint/spec.md` and `specs/runtime-settings/spec.md`; the motivation is in `proposal.md`.

## Goals / Non-Goals

**Goals:**
- A package every later stage can add modules to without reshaping it.
- One command (`make check`) for the four automated checks.
- Settings and keys in one module so no later stage hard-codes a model ID, a threshold or a key.

**Non-Goals:**
- Any pipeline logic and any model client. The stub only validates and writes the header.
- A plugin or config-file system. Settings come from defaults and `ESGCHECK_*` variables.

## Decisions

**Component roles.** All components of this change are plain code. Neither Sonnet nor Jev is involved, because nothing here needs text understanding; keys are only checked for presence.

**Layout: flat package `esgcheck/` at the repository root, tests in `tests/`.**
Why: `python -m esgcheck` works from the repository root with no install step beyond the dependencies, which is what the reviewers will do. Alternative: `src/` layout, which prevents accidental imports from the working folder but needs an editable install before the one-line command works.

**Python `>=3.12,<3.15`, development on 3.13 via `uv`.**
Why: task 6.2 checked that PyMuPDF, `rapidocr-onnxruntime`, `onnxruntime`, `openpyxl` and `anthropic` install on 3.13 and 3.14, and the full `make check` passes on 3.14, so reviewers with a system Python 3.14 are not blocked. 3.12 is the oldest supported version (not run here). Alternative: keep `<3.14`, which was a precaution against missing wheels that did not materialise.

**Dependency files: `pyproject.toml` only**, with runtime dependencies and a `dev` extra; `uv.lock` is committed for reproducible installs, and the README also gives the plain `pip install -e ".[dev]"` form.
Why: one source of truth. Alternative: a separate `requirements.txt`, which duplicates versions.

**Jev version: default `jev-1.14.0`, pinned by a format check (`jev-<major>.<minor>.<patch>`).**
Why: the TypeSafe documentation says aliases (`jev-latest`, `jev-preview`) move when a release ships; the plan requires a pinned version and repeatable runs. 1.14 has better multilingual support (the data room is nl/fr/en) and the same price and context limits as 1.13. Alternative: `jev-1.13.0`, kept as a fallback for the stage 9 comparison. The version is sent as the `model` field of each request; that is the concern of stage 4, not of this change.

**Runtime dependencies: `python-dotenv`** for `.env` reading and **`typesafe-sdk`** (import name `typesafe_sdk`, Python 3.10+) as the Jev client, so later stages can rely on Jev from the start. Stage 0 only installs it and checks that it imports; it makes no call.

Why `python-dotenv`: the format has quoting and comment rules that are not worth re-implementing. Alternative: a hand-written parser, rejected as an avoidable source of bugs. A line without `=` is reported by the helper as ignored, by line number only, never by content.

**Settings as one frozen dataclass built by `load_settings(env, cwd)`.**
`env` is a plain mapping, so tests pass a dict and never touch the real environment. `.env` is read from `cwd` and merged under `env` (process environment wins). Keys are held in a small wrapper whose `repr` and `str` hide the value, so a key cannot leak through a log line or a traceback by accident. Invalid overrides raise one `SettingsError` that the CLI turns into `error:` and exit code 1.

**CLI: `main(argv, env, stdout, stderr) -> int` plus a thin `__main__`.**
Why: the same function is tested in-process and, for a few scenarios, through `subprocess` with `python -m esgcheck`. Usage errors come from `argparse` (exit code 2); input errors are checked by our code before anything is written (exit code 1). `--help` is the standard `argparse` help.

**Output writing: render the CSV text first, then write to a temporary file in the target folder and rename.**
Why: a failed run must not leave a half-written or deleted output. Input validation runs before this step, so the earlier "existing output survives" scenario holds by construction.

**Logging: standard `logging` with one formatter that renders `stage=… objective=… calls=…` fields from a `LoggerAdapter`.** Elapsed time is logged by the CLI at the end of the run. Alternative: a logging library, rejected: not needed.

## Test seams

Seams relied on (see `CLAUDE.md`): CSV writing and error handling (CLI `main`), settings loading (`load_settings`), the log formatter. All tests use `tmp_path` and synthetic files; the real environment is never read. Extraction, quote verification, calculations, status rules and objective parsing are later changes.

## Risks / Trade-offs

- [Python 3.12–3.14 not installed on the reviewer's machine] → README gives the `uv` command that installs it; the pin is stated once in `pyproject.toml`.
- [`.env` in the working folder surprises users who run from another folder] → documented in the README; the log states whether a `.env` was read, without values.
- [Thresholds get tuned in later stages but defaults live here] → later changes modify the `runtime-settings` spec with a MODIFIED requirement instead of editing code only.
- [`jev-1.14.0` is new and the docs give it no stable label] → pinned on purpose, never an alias (aliases move without a code change). Stage 9 compares it once with `jev-1.13.0` on the same questions; switching is a settings change.
- [Jev key is not available yet] → everything in this change works without it. The version, the SDK dependency and the API behaviour are checked against the live service only when a key exists (task 6.1).

## Open Questions

- Whether the live API accepts `jev-1.14.0` for our account, and the real rate limits (kept in the TypeSafe console, not in the docs): answered in task 6.1 once a key exists, before stage 4.
