# Tasks

Each numbered group is one review and test cycle (see `CLAUDE.md`). Work on the branch `stage-1-text-extraction`; record `base` before each group. Before writing code against PyMuPDF, `openpyxl` or `anthropic`, check the current API in their documentation through Context7. All test files are synthetic and generated inside the tests; no data room text.

## 1. Dependencies and extraction settings

- [x] 1.1 Add `pymupdf`, `openpyxl`, `anthropic` to the runtime dependencies and `types-openpyxl` to `dev`; verify `uv sync` succeeds, `python -c "import pymupdf, openpyxl, anthropic"` exits with 0 and `make check` stays green.
- [x] 1.2 Test first, then code: the four extraction defaults (scenario "Extraction defaults without any override"); verify with a literal expected value per setting.
- [x] 1.3 Test first, then code: validation of `ESGCHECK_SCAN_DPI` (72–600), `ESGCHECK_SCAN_MIN_CHARS` and `ESGCHECK_MODEL_MAX_RETRIES` (whole numbers from 0) and `ESGCHECK_OCR_PROMPT_VERSION` (existing prompt file; add a placeholder `esgcheck/prompts/ocr_page_v1.md` that group 7 rewrites); verify each scenario of "Extraction settings are validated" has a test through `main` with exit code 1 and the variable name in the error.
- [x] 1.4 Add the four new variables, commented out, to `.env.example` and extend the stage 0 consistency test; verify the test fails when one is missing.

## 2. Value normal form

- [x] 2.1 Test first, then code: numbers (space, non-breaking and thin space grouping, European and English decimals, decimal comma, negative); verify each scenario of "Numbers in normal form" with its literal normal form.
- [x] 2.2 Test first, then code: ambiguous numbers give both readings, dotted identifiers such as `4.1.2` give no number; verify the scenarios of both requirements.
- [x] 2.3 Test first, then code: percentages with and without a space; verify both scenarios of "Percentages".
- [x] 2.4 Test first, then code: dates (ISO, day-first numeric with `.` `/` `-`, Dutch, French and English month names with abbreviations, `1er`, month-first English with comma, invalid day or month), and dates are not also read as numbers; verify every scenario of "Dates in normal form" plus one abbreviation per language.
- [x] 2.5 Test first, then code: `same_value` on the three scenarios of "Same value, different writing"; verify with literal pairs.

## 3. Data room walk, PDF text layer and the report

- [ ] 3.1 Test first, then code: the data model and the walk over the data room (subfolders, relative POSIX paths, SHA-256, dotfiles skipped, unsupported extensions listed); verify the three scenarios of "Every data room file is visited" and "Unsupported format".
- [ ] 3.2 Test first, then code: PDF text layer per page with addresses `page <n>` and source `text_layer`; verify "Two-page PDF" on a PDF written by PyMuPDF in the test.
- [ ] 3.3 Test first, then code: scan detection and blank pages without any model call yet (scanned pages flagged `not_recognized` for now); verify "Blank page", "Image-only page" and "Page with a short caption and an image" with `scan_min_chars` from settings.
- [ ] 3.4 Test first, then code: damaged, password-protected and empty files become report errors while other files are extracted, and an unexpected exception in one file is caught at the file level; verify the scenarios of "Broken and unsupported files do not stop extraction".
- [ ] 3.5 Test first, then code: report counts and the `info:` summary line with `files`, per-type counts, `pages`, `scanned`, `errors`, plus one `warning:` line per file with an error and no traceback; verify "Report line" and "Error line".

## 4. Excel workbooks

- [ ] 4.1 Test first, then code: one unit per non-empty row with address `<sheet>!<row>`, text `<cell>: <value>` joined by ` | `, hidden sheets flagged; verify "Row text and address", "Hidden sheet" and "Empty rows skipped".
- [ ] 4.2 Test first, then code: value rendering (whole numbers without `.0`, decimals, dates, datetimes, booleans, line breaks in text) and cell comments; verify "Number and date cells" and "Comment on a cell".
- [ ] 4.3 Test first, then code: a test helper that writes a minimal XLSX with a stored formula value, then stored values used for formulas; verify "Stored value present".
- [ ] 4.4 Test first, then code: recomputation of formulas without a stored value (arithmetic, parentheses, unary minus, `SUM`, `AVERAGE`, `MIN`, `MAX`, ranges, other sheets, chains of formulas) and the unresolved cases (unsupported function, cycle, text operand, division by zero); verify "Missing stored value, simple formula" and "Missing stored value, unsupported function" plus one test per unresolved case, with expected values computed by hand.
- [ ] 4.5 Test first, then code: business numbers of rows; verify the four scenarios of "Business number of a row", plus a row whose identifier is in the second non-empty cell.

## 5. CSV files

- [ ] 5.1 Test first, then code: delimiter detection among `;`, `,` and tab, units with address `row <n>` and text `<column>: <value>`; verify "Semicolon CSV with European numbers" and one test per delimiter.
- [ ] 5.2 Test first, then code: UTF-8 with BOM, Windows-1252 fallback and header-only files; verify "Windows-1252 file" and "Header only".

## 6. Model-call layer

- [ ] 6.1 Test first, then code: `ModelClient` over a fake transport sends the model ID from settings and the prompt from the versioned file; verify "Overridden model ID".
- [ ] 6.2 Test first, then code: disk cache keyed by model ID, prompt version, prompt text and input bytes, atomic writes, damaged entry treated as a miss with a warning, failures and empty answers not cached; verify the four scenarios of "Answers are cached by content" and "Error then success".
- [ ] 6.3 Test first, then code: retries on 429, 529, 5xx and connection errors with an injected sleep, no retry on 401/403 (`key rejected`), `model_max_retries` respected including `0`; verify "One overload then success" and "Rejected key".
- [ ] 6.4 Test first, then code: no key means no request and an `Unavailable` result; call and cache counters; the key never in cache files or log; verify "No key", "Key not in the cache" and "Counts after a cached run".
- [ ] 6.5 Implement the live transport over the `anthropic` SDK with its own retries switched off and errors mapped by HTTP status; verify with a unit test that fakes the SDK client (no network) that a 529 status becomes a retryable error and a 401 a rejected key.

## 7. Scanned pages

- [ ] 7.1 Write the prompt `esgcheck/prompts/ocr_page_v1.md` with `prompt-engineering-patterns` (verbatim transcription, original language, numbers as printed, tables as ` | ` rows, `[illegible]`, no comments); verify the file loads through the prompt loader and the settings check accepts its version.
- [ ] 7.2 Test first, then code: render scanned pages to PNG at `scan_dpi`, re-render smaller when the PNG exceeds the image size limit; verify with a synthetic image page that the PNG has the expected pixel size for the DPI and that a tiny limit triggers a smaller render.
- [ ] 7.3 Test first, then code: transcription through `ModelClient` with recorded answers, unit source `ocr` and flag `numbers_unverified`; no key or failed call gives `not_recognized`, one `warning:` line with the number of unrecognised pages and a report error for failures; verify the three scenarios of "Scanned pages are transcribed by the model" and "Second run uses the cache" end to end with a temporary cache.

## 8. CLI integration and the real data room

- [ ] 8.1 Test first, then code: `main` extracts the data room with an injected transport, logs the report and still writes the header-only CSV; verify the three scenarios of "The run extracts the data room" and that every stage 0 CLI test still passes.
- [ ] 8.2 Update the README (supported formats, what happens to scanned pages without a key, the new settings, the cache folder, the limitation on month-first numeric dates); verify every command in it still runs as written.
- [ ] 8.3 Integration check, not a unit test (local data, never committed): run `python -m esgcheck objectives.md dataroom/ out.csv` on the real data room twice with an Anthropic key; verify the report shows 63 files, 0 errors and every scanned page recognised, that a unit of the data return workbook carries a business number such as `4.1.2`, and that the second run shows `calls 0`. Record page count, call count, time and cost in `plan.md`.

## Workflow follow-up

- After every group has passed review and manual testing and 8.3 meets the done-when criterion, run `openspec-archive-change`, then tick the P0 items of stage 1 in `plan.md`.
- Propose `stage-1b-scan-cross-check` (second OCR with `rapidocr`, totals reconciliation) after the first end-to-end run, as decided on 2026-12-06.
- Merge into `main` only with the owner's approval.
