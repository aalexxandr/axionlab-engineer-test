# Proposal

## Why

Stage 1 turned the data room into addressed text, but the system still does not know what each file is: which company it is about, who wrote it, when, and for which period. Later stages depend on this. Evidence search (stage 4) picks candidates from the catalogue. The final rules (stage 7) must not accept a `met` that rests only on the company's own statements, and must not count reports of other companies. Rule 8 also says the company's boundary comes from legal and factual events, not from the boundary the company declares. A site sold during a year therefore stays in that year's perimeter until the sale, even when the company's answers leave it out.

This change implements stage 2 of the plan in full, both the P0 part (document cards) and the P1c part (the perimeter table), as one change. This was the owner's decision on 2026-12-06.

## What Changes

- **Document card**, one Sonnet call per extracted document, given the document's full text with unit addresses. Each card records:
  - the entities the document is about;
  - who issued it;
  - its reliability type: `third_party`, `primary_record` or `self_declared`;
  - the document date and the data period, as separate fields (either may be unknown);
  - its language(s) and a short summary;
  - its topics;
  - whether it describes the company structure (entities, sites, acquisitions, sales, closures, control or the reporting boundary).

  Code checks every card: allowed values, ISO dates, and a period whose start is not after its end. A card that fails the check gets one corrected retry. If it still fails, the card is `unavailable` and the run goes on.
- **Outline for large tables.** For workbooks and long CSV files, code builds an outline of the document: sheets with row counts, hidden sheets, and the first and last business number of each sheet. Sonnet adds section headings within the sheets. With this outline the card shows the sections, not just one overall topic.
- **The data room's company is identified from the data room itself.** No new CLI argument is added.
  - One Sonnet call receives the entity names from all cards, with the number of documents for each name. It names the company group the data room belongs to and the entity names that are members of it (for example a holding and its operating company).
  - Code then marks every card `own`, `other` or `unknown`.
  - The result is logged.
- **Cards for unreadable files.** Stage 1 lists files that are unsupported, broken, or have unrecognised scanned pages. Each such file gets a card built from its path and file name only, marked with the basis `file_name`.
  - Its relevance is `possible` by default.
  - It is `not_relevant` only when the name shows another company's document.
  - This is the input that reason 9 of stage 7 needs.
- **Perimeter table**, one Sonnet call over the full text of the own-company documents whose cards say they describe the company structure. Sonnet returns:
  - entities and sites, each with the start and end of operational control, the event behind each date (acquisition, incorporation, sale, closure, transfer of control) and a verbatim quote with its address;
  - separately, what the company itself declares as its reporting boundary per year, also with quotes.
  - Every quote is checked by code against the extracted text of the cited document. An event whose quote is not found is discarded and logged.
- **Code decides the per-year view.** For a given year, code computes whether each entity or site was under operational control and for which dates. It compares this with the declared boundary and records every **discrepancy**: declared excluded but under control for part of the year, or declared included but not under control. Discrepancies are logged as warnings and kept as data for stage 6 and the journal of stage 8.
- **Model-call layer, extended.** It now sends text requests with structured JSON answers to the main model (`model_id`), not only images to the OCR model.
  - An answer that is not valid JSON for its schema is retried once and is never cached.
  - Independent requests run in parallel, up to `max_parallel_requests`.
- **New settings.** Prompt versions for the card, company, unreadable-file and perimeter prompts, and input size limits for one card request and for the perimeter request. A document larger than the limit is sent shortened, with an outline, and its card is flagged `truncated`.
- **CLI.** The run catalogues the data room and builds the perimeter after extraction, and logs summary lines for both. Without an Anthropic key the run still finishes:
  - each document gets a code-only card with the outline, its reliability and company `unknown`;
  - there is no perimeter;
  - a warning is printed.

  The CSV stays header-only in this stage.

Out of scope:
- Deciding whether a document is relevant to a specific objective. Objectives are parsed in stage 3 and matched in stage 4. Stage 2 provides topics and subjects only.
- Jev checks. The catalogue and the perimeter are metadata and are not checked by Jev. Jev checks evidence in stages 4.4 and 6.
- The fuzzy quote matcher of stage 5. This change checks perimeter quotes by exact match after normalising white space and letter case, and stage 5 may replace this check.
- Using the perimeter in decisions: the incomplete-perimeter robustness check (stage 5, P1b) and the semantic conditions (stage 6).
- Prompt caching of the whole data room at Anthropic, and the JSON journal file (stage 8).
- New file formats.
- Any CSV rows.

Done when (stage 2 criterion of the plan, stated without data room content):
- the four sustainability reports of other companies in the data room are marked as documents about another company;
- the company's data return workbook, ESG factsheet, due-diligence questionnaire, roadmap answers and bond information memorandum are marked `self_declared`;
- in the perimeter, the site whose sale closed during 2024 is under operational control in 2024 until the closing date, and the discrepancy with the boundary the company declared is recorded.

These are checked by a local run on the real data room. The result is recorded in `plan.md` and never committed.

## Capabilities

### New Capabilities
- `document-catalogue`: the card of every data room document, cards for unreadable files, the outline of large tables, identification of the data room's company, and the catalogue report.
- `company-perimeter`: the perimeter table of entities and sites with the dates of operational control and the events that set them, the boundary the company declares, quote checks on perimeter events, the per-year view, and discrepancy records.

### Modified Capabilities
- `model-calls`: text requests with structured JSON answers to the main model; schema validation with one retry; invalid answers not cached; parallel requests within the settings limit.
- `runtime-settings`: new settings for the card, company, unreadable-file and perimeter prompt versions and their input size limits, with validation.
- `cli-entrypoint`: the run catalogues the data room and builds the perimeter after extraction, logs both, and still finishes without a key.

## Impact

- New modules under `esgcheck/`: the catalogue (cards, outline, company identification, unreadable-file cards) and the perimeter (table, quote check, per-year view, discrepancies). Four new versioned prompt files in `esgcheck/prompts/`.
- `esgcheck/model/`: the request type gains a text input and an answer schema. The transport sends structured-output requests. The client validates JSON and guards its counters for parallel use.
- `esgcheck/settings.py`, `.env.example`, README: the new settings.
- `esgcheck/cli.py`: calls the catalogue and the perimeter after extraction.
- No new dependencies.
- Tests use synthetic documents and recorded model answers only.
- Cost: about one Sonnet call per document, plus one company call and one perimeter call per run. Repeated runs are served from the cache.
