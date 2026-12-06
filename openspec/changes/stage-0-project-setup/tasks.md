# Tasks

Each numbered group is one review and test cycle (see `CLAUDE.md`). Work on a branch `stage-0-project-setup`; record `base` before each group.

## 1. Project skeleton and checks

- [x] 1.1 Create the branch `stage-0-project-setup` from `main`; verify with `git branch --show-current`.
- [x] 1.2 Add `pyproject.toml` (Python `>=3.12,<3.14`, runtime `python-dotenv` and `typesafe-sdk`, dev `pytest`, `ruff`, `mypy`, `ruff` and `mypy --strict` settings), an empty package `esgcheck/` and `tests/`; verify `uv sync` succeeds on Python 3.13 and `python -c "import typesafe_sdk"` exits with 0.
- [x] 1.3 Add a one-line smoke test that imports `esgcheck`, then a `Makefile` with `make check` running `pytest`, `ruff check`, `ruff format --check` and `mypy --strict`; verify `make check` is green, and that it fails when a deliberate type error is added and then removed.
- [x] 1.4 Extend `.gitignore` for `.venv/`, `.mypy_cache/`, `.pytest_cache/`, `.ruff_cache/`; verify `git status --short` shows none of them.

## 2. Settings

- [x] 2.1 Test first, then code: defaults of all settings listed in the spec (scenario "Defaults without any override").
- [x] 2.2 Test first, then code: `ESGCHECK_<SETTING>` overrides and errors for wrong type, thresholds out of order and probability out of range; verify each spec scenario has a test with a literal expected message fragment.
- [x] 2.3 Test first, then code: Jev version is pinned: default `jev-1.14.0`, `jev-1.13.0` accepted, `jev-latest`, `jev-preview` and `jev-1.14` rejected with an error naming `ESGCHECK_JEV_VERSION`; verify each spec scenario of "Jev version is pinned" has a test.
- [x] 2.4 Test first, then code: key loading from the mapping and from `.env`, environment wins, empty value is missing; verify with `tmp_path` fixtures and no real environment access.
- [x] 2.5 Test first, then code: key wrapper hides values in `str`, `repr` and in a formatted traceback; the `.env` line without `=` produces a warning with the line number and never the content.

## 3. Logging

- [ ] 3.1 Test first, then code: formatter renders `stage=extract objective=3 calls=2` from adapter fields and omits fields that are not set; verify with a captured log record.
- [ ] 3.2 Test first, then code: a helper that measures elapsed seconds and returns a line containing `elapsed` and a number; verify using an injected clock, not real time.

## 4. CLI entry point and CSV header

- [ ] 4.1 Test first, then code: `main` on valid inputs returns 0 and writes the header-only CSV, expected text written literally in the test (scenarios "Stub run on valid inputs" and "Header with no data rows").
- [ ] 4.2 Test first, then code: wrong argument count gives exit code 2, a `usage` message and no output file; `--help` names the three arguments.
- [ ] 4.3 Test first, then code: each input error scenario (objectives missing, objectives is a folder, data room missing, data room is a file, output is a folder) gives exit code 1, one `error:` line with the path, no traceback, and leaves an existing output untouched.
- [ ] 4.4 Test first, then code: output replaced on rerun, parent folders created, atomic write (a simulated write failure leaves the old file intact).
- [ ] 4.5 Test first, then code: empty data room warning; missing keys reported without values; keys never in output; invalid settings turn into `error:` with exit code 1.
- [ ] 4.6 Add `esgcheck/__main__.py` and verify `python -m esgcheck` end to end through `subprocess` for one success scenario and one failure scenario.

## 5. Documentation and examples

- [ ] 5.1 Check `.env.example` (already created: two key names with empty values, `ESGCHECK_JEV_VERSION=jev-1.14.0` and the other `ESGCHECK_*` overrides commented out) against the final setting names in code; verify copying it to `.env` leaves both keys reported as not available.
- [ ] 5.2 Write the README: what the program does in two sentences, installation with `uv` and with plain `pip`, key setup, the one-line run command, `make check`; verify by running every command in the README on a clean clone in a temporary folder.

## 6. Jev documentation study (not code)

This group has no code, so it skips the reviewer and tester agents; the result is read by the owner.

- [ ] 6.1 Read the Jev documentation (https://docs.typesafe.ai/introduction) and record in the local `plan.md` section 6: SDK `typesafe-sdk`, version `jev-1.14.0` (fallback `jev-1.13.0`), question types, no batch endpoint (many questions per request instead), 64k/32k limits, error codes 429/529 and price; verify each open Jev item in `plan.md` section 6 is either answered or marked as needing a key.
- [ ] 6.1a When a `TYPESAFE_API_KEY` exists, make one minimal live request with `ESGCHECK_JEV_VERSION` set to the default and record that the version is accepted, the `model` field in the response and the rate limits from the TypeSafe console; verify the result is written in `plan.md`. The request uses a synthetic one-sentence document, not data room text.
- [ ] 6.2 Check that `rapidocr-onnxruntime` and PyMuPDF install on the pinned Python in a temporary environment; record the result in `plan.md`, and relax or keep the Python pin accordingly.

## Workflow follow-up

- After groups 1–5 have passed review and manual testing, run `openspec-archive-change`, then tick stage 0 in `plan.md`.
- Merge into `main` only with the owner's approval.
