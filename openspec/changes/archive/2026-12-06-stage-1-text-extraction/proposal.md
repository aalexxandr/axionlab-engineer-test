# Proposal

## Why

Every later stage (catalogue, evidence search, quote verification, calculations) works on the text of the data room, and each one needs to point back to a precise place: a page, a sheet row with its business number, a CSV row. Today the CLI only checks its inputs and writes a header. This change turns every supported file of the data room into addressed text units, including scanned pages, and gives numbers and dates one normal form that both the model text and the later quote check use.

This change implements stage 1 of the plan, P0 part only. By the owner's decision (2026-12-06), the P1d part of stage 1 (second OCR with `rapidocr` and the reconciliation of totals in scans) is a separate later change, `stage-1b-scan-cross-check`, built after the first end-to-end run.

## What Changes

- New package module for extraction: one `Document` per data room file, made of `Unit`s. Each unit has an address (PDF page, Excel sheet and row with cell addresses, CSV row), an optional business number found in the row (forms such as `4.1.2`, `0.2.1.11`, `T.3`), its text and its source (`text_layer`, `ocr`, `cell`, `csv_row`).
- PDF with a text layer: text per page with the page number.
- Scanned PDF pages (no usable text layer and an image on the page): rendered with PyMuPDF and transcribed by Claude Sonnet. Units from OCR are marked `ocr` and their numbers as `unverified` (verification comes in `stage-1b-scan-cross-check`). Without an Anthropic key, or when the call fails, the page is recorded as not recognised with a warning, and the run goes on.
- Excel: every sheet, hidden ones included and marked, row by row, cell addresses, cell comments, stored values of formulas. A formula without a stored value is marked and recomputed when it uses only arithmetic and `SUM`, `AVERAGE`, `MIN`, `MAX` over the same workbook; otherwise it stays marked as unresolved.
- CSV: delimiter detected among `;`, `,` and tab; encoding UTF-8 (with or without BOM) with a Windows-1252 fallback; European numbers normalised.
- Value normal form: one function that finds numbers, percentages and dates in a text and returns their normal form (decimal number without grouping, percentage as a number with `%`, date as `YYYY-MM-DD`), including European and English number writing and month names in Dutch, French and English. Ambiguous writings (such as `1.234`) return both readings.
- A model-call layer for Sonnet: one place that builds requests, reads the model ID from settings, caches responses on disk under a content hash (input bytes, prompt version, model ID), and lets tests replace live calls with recorded responses.
- Extraction report: number of files by type, pages, scanned pages, pages recognised and not recognised, unsupported files and per-file errors; logged at the end of extraction and kept as a data object for the journal of stage 8.
- The CLI runs the extraction on the data room before writing the CSV. The CSV stays header-only in this stage. A broken or unsupported file never stops the run.
- New settings: render resolution for scans, minimum text-layer characters for a page to count as text, OCR prompt version.

Out of scope:
- Second OCR, reconciliation of totals in scans and confidence effects of unverified numbers (`stage-1b-scan-cross-check`).
- Document catalogue, company subject, reliability type and perimeter (stage 2).
- Quote verification itself (stage 5); this change only provides the normal form it will use.
- Formats other than PDF, XLSX and CSV (for example DOCX, XLS, images); they are listed in the report as unsupported.
- Prompt caching of the whole data room at Anthropic (stage 8).
- Any CSV rows.

Done when (stage 1 criterion of the plan, P0 part):
- all 63 files of the data room are turned into text (every scanned page transcribed when an Anthropic key is present);
- rows of the data return workbook are addressed by their business number, such as `4.1.2`.

The third criterion of stage 1, confirming the two key numbers of the scanned cancellation certificate by a second OCR or by totals, is the done-when criterion of `stage-1b-scan-cross-check`.

## Capabilities

### New Capabilities
- `document-extraction`: turning data room files (PDF, scanned PDF, XLSX, CSV) into addressed text units, handling of unsupported and broken files, and the extraction report.
- `value-normalization`: the normal form of numbers, percentages and dates found in text, shared by model input and quote verification.
- `model-calls`: how the system calls Claude Sonnet: model ID from settings, disk cache keyed by content hash, behaviour without a key or on errors, and replacement by recorded responses in tests.

### Modified Capabilities
- `cli-entrypoint`: the run now extracts the data room and logs the extraction report before writing the CSV; a broken data room file does not change the exit code.
- `runtime-settings`: new settings for the scan render resolution, the minimum text-layer length and the OCR prompt version.

## Impact

- New modules under `esgcheck/` (extraction per format, normal form, model calls, cache) and a prompt file for page transcription.
- New runtime dependencies from pip: `pymupdf`, `openpyxl`, `anthropic`.
- `esgcheck/cli.py` calls the extraction; `esgcheck/settings.py` gets three new settings; `.env.example` and README updated.
- Tests use synthetic PDFs, workbooks and CSV files generated in the tests, and recorded Sonnet responses; no data room text.
- The cache folder (`.cache` by default, already ignored by git) starts to hold OCR responses.
