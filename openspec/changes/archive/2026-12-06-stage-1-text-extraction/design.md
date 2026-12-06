# Design

## Context

Stage 0 left a CLI that validates inputs, loads settings (`esgcheck/settings.py`), logs with stage fields (`esgcheck/log.py`) and writes a header-only CSV. There is no model client and no extraction yet; runtime dependencies are only `python-dotenv` and `typesafe-sdk`. Task 6.2 of stage 0 confirmed that PyMuPDF, `openpyxl` and `anthropic` install from pip on Python 3.13 and 3.14.

A read-only survey of the real data room (counts only, nothing copied): 63 files in one flat folder, 39 PDF with 162 pages of which 4 files are fully scanned and none mixed, 22 XLSX with 62 sheets and about 1 000 rows, 77 formulas all with stored values, no hidden sheets, no comments, no merged cells, 2 CSV without BOM using `;`. The design still covers hidden sheets, comments, missing stored values, mixed PDFs and nested folders, because unseen data rooms may have them.

Requirements are in the five spec files of this change; motivation and scope are in `proposal.md`.

## Goals / Non-Goals

**Goals:**
- One data model (`Document`, `Unit`, report) that stages 2–8 consume without reshaping.
- One model-call layer that every later Sonnet stage reuses (cache, retries, key handling, recorded answers in tests).
- Each extractor testable on synthetic files generated inside the test.

**Non-Goals:**
- Caching of non-model extraction results: PDF, XLSX and CSV extraction of the whole data room takes seconds, so it is redone on every run.
- Parallel model calls: four scanned files are transcribed one page after another; parallelism is a stage 8 concern.
- Hidden rows and columns, merged cells, charts, images inside workbooks.

## Decisions

**Component roles.** Everything is plain code except the transcription of scanned pages, which is Sonnet. Detecting a scan, rendering it, reading workbooks and CSV, finding business numbers and the normal form of values are deterministic and must be repeatable, so they are code (project rule "code decides what code can decide"). OCR needs reading an image, which only the model can do here because system OCR packages are not allowed. Jev is not involved in this stage: it answers questions over text, and there is no question to ask yet.

**Data model.** Frozen dataclasses in `esgcheck/documents.py`:
- `Unit`: `address` (`page 3`, `Data!12`, `row 5`), `business_id` (or `None`), `text`, `source` (`text_layer` | `ocr` | `cell` | `csv_row`), `flags` (frozenset of `blank`, `not_recognized`, `numbers_unverified`, `hidden_sheet`, `formula_recomputed`, `formula_unresolved`).
- `Document`: `path` (relative, POSIX), `sha256`, `kind` (`pdf` | `xlsx` | `csv`), `units`.
- `ExtractionReport`: counts, unsupported paths, per-file errors (`path`, `cause`), call and cache counters; `summary_line()` renders the `info:` line.
Flags are strings, not booleans, so later stages and the journal can list them without knowing each one. Alternative: one boolean field per flag, rejected because each new flag would change the dataclass.

**Module layout.** `esgcheck/extract/` with `pdf.py`, `xlsx.py`, `csv_file.py`, `formulas.py` and `__init__.py` holding `extract_dataroom(root, settings, model, logger) -> Extraction`. `esgcheck/values.py` for the normal form. `esgcheck/model/` with `client.py` (requests, retries), `cache.py` (disk cache) and `prompts.py` (loads `esgcheck/prompts/<version>.md`). Dispatch is by file extension (lower case): `.pdf`, `.xlsx`, `.csv`; anything else is unsupported. Alternative: sniffing magic bytes, rejected as unnecessary: a wrong extension shows up as a read error, which the report already handles.

**PDF with PyMuPDF (`import pymupdf`).** `page.get_text("text", sort=True)` for reading order. A page is scanned when the non-space character count is below `scan_min_chars` and `page.get_image_info()` is not empty. `get_images()` is not used: it lists resources only and misses inline images and images in annotations (PyMuPDF documentation, checked with Context7), so a scan stored with an inline image would be taken for a blank page. Vector-only pages (text drawn as paths, no image) are not detected; this is a known limit. `doc.needs_pass` gives the `password protected` cause. A scanned page is rendered with `page.get_pixmap(dpi=..., alpha=False)` to PNG at `scan_dpi`, limited to `scan_max_edge` pixels on the longest side; if the PNG is above `scan_max_image_bytes` it is re-rendered at 80 % of the resolution until it fits (never below 72 dpi). The answer `[no text]` of the prompt makes a blank unit. A page that was not recognised keeps the cause in `Unit.note`; the report lists the causes other than a missing key as page errors. Limits confirmed against the Messages API image documentation (checked with Context7, 2026-12-06): 10 MB of base64 per image on the Claude API (about 7.5 MB of bytes), at most 8000 x 8000 pixels, and a stricter 3000-pixel limit only for requests with more than 20 images (we send one). The settings `scan_max_image_bytes` (7 000 000) and `scan_max_edge` (8000) keep the render inside them; the API itself downsamples images beyond about 1568 pixels on the longest side (standard tier) or 2576 (high-resolution tier), and which tier the model uses is not stated, so the default of 200 dpi (about 2339 pixels on A4) is a compromise to be checked on the real scans. An API rejection for image size ends as `not_recognized` with the cause, never as an empty answer. Alternatives: `pdfplumber` / `pypdf` for text, rejected because PyMuPDF already renders and one library is enough.

**OCR prompt.** File `esgcheck/prompts/ocr_page_v1.md`, written with `prompt-engineering-patterns`: transcribe every visible character verbatim in the original language, keep numbers exactly as printed (grouping and decimal marks included), render tables one row per line with ` | ` between cells, write `[illegible]` for unreadable parts, no comments or summaries. The answer is plain text, not JSON, because the unit text is the transcription itself and JSON escaping adds a failure mode. The OCR text is flagged `numbers_unverified` until `stage-1b-scan-cross-check`.

**Model-call layer.** A `ModelClient` with one method used in this stage, `transcribe_image(png: bytes, prompt: Prompt) -> ModelResult` where `ModelResult` is either text or `Unavailable(reason)`. It sits on a `Transport` protocol with one method `send(request) -> str`; the live transport wraps the `anthropic` SDK with its own retries switched off (`max_retries=0`) so that our retry rule (429, 529, 5xx, connection error; `model_max_retries` extra attempts; growing waits with an injectable sleep) is the only one and is testable. 401 and 403 are reported as `key rejected` without a retry.
- Cache key: SHA-256 over model ID, prompt version, prompt text and input bytes, each preceded by its length in 8 bytes (so no part can shift into its neighbour). Including the prompt text means an edited prompt that kept its version still misses the cache. Entries are JSON files `<cache_dir>/model/<key>.json` with `model`, `prompt_version` and `text`, written atomically (temporary file and rename). A file that is not valid JSON or lacks `text` is a miss with a warning. The key and the request never contain the API key.
- Transport: `AnthropicTransport` sends one user message with an image block (base64 PNG) and the prompt text, maps `APIStatusError` by status (401/403 key rejected, 429 and every 5xx including 529 retryable, anything else a plain error with only `HTTP <code>` in its text), `APIConnectionError` and timeouts to retryable, and a `max_tokens` stop reason to an error. Waits between retries are 1, 2, 4, … seconds up to 30. After the first rejected key the client sends nothing more in that run. The answer limit and the timeout are settings (`model_max_tokens`, `model_timeout_seconds`) because they are limits, not code.
- Alternatives: `diskcache` or `sqlite`, rejected because one JSON file per answer is easy to inspect and to delete by hand.

**Excel with `openpyxl`.** The workbook is opened twice, with formulas and with `data_only=True` (stored values), not in read-only mode because comments are not available there. Each non-empty row becomes one unit, cells in column order. Rendering: whole floats without `.0`; other floats with `repr` (shortest round-trip form); `datetime` at midnight as `YYYY-MM-DD`, otherwise `YYYY-MM-DD HH:MM`; booleans `TRUE` / `FALSE`; text stripped of surrounding whitespace, inner line breaks replaced by a space.

**Formula recomputation.** A small evaluator in `formulas.py`: a tokenizer and recursive-descent parser for numbers, cell references (with optional `'Sheet'!` prefix and `$`), ranges, `+ - * /`, unary minus, parentheses and `SUM`, `AVERAGE`, `MIN`, `MAX`. A referenced cell uses its stored value or, recursively, its recomputed value; a cycle, a non-numeric operand, division by zero or any other token makes the formula unresolved. Alternative: the pip packages `formulas` or `pycel`, rejected as heavy dependencies for a case that does not occur in the known data room; the plan still requires the case to be handled.

**Business number.** Regular expression on the first two non-empty text cells of a row: full match of `^(?:[A-Za-z]{1,3}|\d{1,3})(?:\.\d{1,3})+$`, or a prefix match followed by a space when the identifier has at least two dots or a letter prefix. Only cells whose value is a string qualify, so numbers such as `1.5` stored as numbers never match. This is generic: it does not know any sheet or document.

**CSV.** Bytes decoded as `utf-8-sig` (or UTF-16 when it starts with a byte order mark), falling back to `cp1252`, then `latin-1`, which cannot fail. The delimiter is the one among `;`, `,`, tab that occurs most often in the header line (the first non-blank line) (ties go to `;`), which is more predictable than `csv.Sniffer` on short files. Values are kept as written; their normal form comes from `values.py` when needed.

**Normal form of values.** `values.find_values(text) -> list[Value]` with `kind` (`number` | `percent` | `date`), `start`, `end` and `readings` (tuple of normal forms). Dates are matched first and their spans excluded from number matching, so `30.01.2026` is one date and not three numbers. Month names are a fixed table for Dutch, French and English, including abbreviations (`jan`, `janv.`, `mrt`). `same_value(a, b)` is true when both texts contain exactly one value of the same kind and their readings intersect. The quote check of stage 5 will use the same functions.

**CLI integration.** `main` builds the model client from settings (without a key the client is still created and returns `Unavailable`), calls `extract_dataroom`, logs `warning:` lines for errors and for unrecognised scanned pages, then the `info:` summary line, and writes the header-only CSV as before. Any unexpected exception inside one file's extraction is caught at the file level and becomes a report error, so one file cannot stop the run.

**Dependencies.** Runtime: `pymupdf`, `openpyxl`, `anthropic`. Dev: `types-openpyxl` for `mypy --strict`. Current API details of these three libraries are checked in their documentation through Context7 before the code that uses them is written.

**Test seams.**
- Text extraction: `extract_dataroom` and the per-format functions on synthetic files built in the test (PyMuPDF writes PDFs with text, with only an image, encrypted; `openpyxl` writes workbooks with hidden sheets, comments and formulas; a helper writes a minimal XLSX with a stored formula value, since `openpyxl` does not write stored values).
- Value normal form: `find_values` and `same_value` with literal inputs and outputs from the spec.
- Model calls: `ModelClient` over a fake transport that returns recorded answers or scripted errors, with a temporary cache folder and a no-op sleep. Tests never call Anthropic.
- CLI: `main(argv, env, stdout, stderr, cwd)` as in stage 0, with the model transport injected.

## Risks / Trade-offs

- [Sonnet misreads a digit on a scan] → the unit is flagged `numbers_unverified`; the independent check is the separate change `stage-1b-scan-cross-check`, and confidence effects come with stage 7.
- [Sonnet adds text that is not on the page] → the prompt forbids comments; stage 5 quote verification only accepts quotes found in the unit text, and stage-1b compares numbers with a second OCR.
- [Excel details that are dropped] → number formats (a `0.0%` cell shows `0.153`, units written in the format disappear), hyperlink targets, hidden rows and columns, merged-cell extents and durations (shown as Python text) are not carried into the text. Quote verification in stage 5 must therefore compare values, not formatting (a quoted `15.3 %` and a cell `0.153` are different numbers to `values.py`); this is an open risk to be resolved with stage 5, possibly by rendering percent-formatted cells as percentages.
- [CSV encodings and content] → UTF-8, UTF-16 and UTF-32 (with a mark) and Windows-1252/Latin-1 are decoded; binary files under a `.csv` name and UTF-16/32 without a mark are an error (`not a text file`). Shift-JIS, cp1251 and Mac Roman still come out as mojibake without a flag, because no byte pattern tells them apart from cp1252; the real data room has no such file (2 plain CSV). An unclosed quote in the header swallows the rest of the file. All units of a file are held in memory (about 14 times the file size).
- [Sheet names with `!`] → the address is `<sheet>!<row>`; the row is the part after the last `!`.
- [Large or hostile files] → there is no cap on the unpacked size of a workbook (a 400 MB-inflated archive was read with 1.9 GB of memory); no change planned in stage 1.
- [Ambiguous numbers such as `1.234`] → both readings are kept, so a quote matches either; the decision of which reading is right is left to the stage that compares with a threshold.
- [Day-first date reading is wrong for an English `03/04/2025`] → the data room is Belgian; month-first numeric dates are not supported and this is written in the README limitations.
- [Business-number pattern hits a label such as `A.1 Scope`] → acceptable: it only adds an address; a wrong business number cannot change a status, and stage 2 lists the sections of large tables anyway.
- [Rendering a large page exceeds the image limit] → re-render at a lower resolution until the PNG fits.
- [`anthropic` SDK changes retry or error classes] → we switch its retries off (`max_retries=0` gives exactly one attempt, confirmed in the SDK source) and map errors by HTTP status. In SDK v2 `OverloadedError` (529) is a subclass of `InternalServerError`, so 5xx and 529 are one family; `APIConnectionError` and `APITimeoutError` cover transport failures.

## Migration Plan

No data to migrate. The CLI contract is unchanged apart from extra log lines. Rollback is reverting the branch.

## Open Questions

- The exact page count and cost of a cold OCR run on the real data room are measured in the last task group and written in `plan.md`; they do not change the design.
