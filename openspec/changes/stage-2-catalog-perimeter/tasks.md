# Tasks

Each numbered group is one review and test cycle (see `CLAUDE.md`). Work on the branch `stage-2-catalog-perimeter` and record `base` before each group. Before writing code against the `anthropic` SDK, check its current API through Context7. All tests use synthetic documents and recorded model answers, never data room text.

## 1. Settings and prompt placeholders

- [x] 1.1 Test first, then code: the six new settings and their defaults. Verify the scenario "Defaults without any override" of the runtime-settings delta, with a literal expected value for each setting.
- [x] 1.2 Test first, then code: validation of the four prompt versions, using the prompt-name check that already exists for the OCR prompt, and of the two input limits (whole numbers from 1000 to 2000000). Add placeholder files `catalogue_card_v1.md`, `catalogue_company_v1.md`, `catalogue_file_name_v1.md` and `perimeter_v1.md`; groups 4, 5 and 6 rewrite them. Verify that every scenario of "Catalogue and perimeter settings are validated" has a test through `main`, with exit code 1 and the variable name in the error.
- [x] 1.3 Add the new variables, commented out, to `.env.example`. Verify that the consistency test with `.env.example` fails when one of them is missing and passes when all are present.

## 2. Structured text requests in the model layer

- [x] 2.1 Test first, then code: a text request carries the main model ID, the prompt, the input text and the JSON schema, with no image, and an OCR request is unchanged. Verify "Main model for a card", "Schema is sent" and every existing model-calls test.
- [x] 2.2 Test first, then code: answers are parsed and checked, a failed answer is retried once with the problems named in the request, an answer that fails twice is `Unavailable`, and only checked answers are cached. Verify "Invalid answer not cached" and "Valid answer after retry is cached" with a scripted transport.
- [x] 2.3 Test first, then code: the text cache key covers the model, the prompt version, the prompt text, the schema and the input text. Verify "Same document, different name", "Edited document text", and a changed schema that misses the cache.
- [x] 2.4 Test first, then code: a bounded parallel map over text requests (`max_parallel_requests`), with a lock around the counters and the rejected-key switch; results are returned in input order. Verify "Limit respected" with a transport that records how many requests are open at once, "Results do not depend on order" with a transport that answers in a shuffled order, and "401 on the first card" with one worker.
- [x] 2.5 Live transport: structured-output requests through `output_config` (check the installed SDK version first) and the existing error mapping. Verify with a unit test over a fake SDK client, without network, that the schema reaches `output_config.format` and that 529 and 401 are still mapped as before.

## 3. Document text and outline (code only)

- [x] 3.1 Test first, then code: the outline of workbooks and CSV files (sheets, row counts, hidden flag, first and last business number). Verify "Workbook outline" on a workbook written in the test, with expected counts written by hand.
- [x] 3.2 Test first, then code: the request text of a document (a header with path, kind and outline, then units as `[<address>] <business number> <text>`). Verify "The request carries addresses".
- [x] 3.3 Test first, then code: shortening to `catalogue_max_input_chars` (header and outline kept, then the first units of each sheet or the first pages, sharing the budget), and the flag `truncated`. Verify "Document over the limit" and a document just under the limit that is sent whole.

## 4. Document cards

- [x] 4.1 Write the prompt `catalogue_card_v1.md` and the card JSON schema with `prompt-engineering-patterns`: the three reliability types with invented examples, document date versus data period, `null` instead of a guess, section headings with addresses. Verify that the prompt loads and that the settings check accepts its version.
- [x] 4.2 Test first, then code: the card check (required fields, reliability values, ISO dates, period order, the address of each section exists in the outline) and card assembly from a checked answer. Verify "Card from a recorded answer", "Unknown reliability value", "Report written after its period", "Unknown document date", "Period in the wrong order", "Date that is not a date", "Section headings from the model" and "Section at an address that does not exist".
- [x] 4.3 Test first, then code: cataloguing all documents through the parallel map; `unavailable` cards keep their outline and a `warning:` line names them; partly recognised scans list their unrecognised pages. Verify "Not JSON, then valid", "Not JSON twice" and "Partly recognised scan".
- [x] 4.4 Test first, then code: without a key, every document gets a `code_only` card, no request is sent and one `warning:` line is logged. Verify "No key".

## 5. Company identification and unreadable files

- [x] 5.1 Write the prompts `catalogue_company_v1.md` and `catalogue_file_name_v1.md` with their schemas. Verify that both load and are accepted by the settings check.
- [x] 5.2 Test first, then code: the company request over the distinct subject names of the text cards with their document counts; no request when there are no subjects; marking `own`/`other`/`unknown` with names compared after normalising case and white space; members that were never sent are dropped with a warning; an answer without members or a failed request leaves every card `unknown`. Verify "Holding and operating company", "Document about the company and a customer", "Names compared without case and spacing", "Member name not among the subjects", "Company request fails", "The answer names no member" and "No subject entities at all".
- [x] 5.3 Test first, then code: file-name cards for unsupported files, files with read errors and documents without any recognised text, from batched requests that each fit `catalogue_max_input_chars`; the guessed subjects do not go into the company request; they are marked with the soft rule (legal forms dropped, leading words of a member name, or the group name); relevance is `not_relevant` only for a guess that matches nothing. Verify "Unsupported file", "Unreadable report of another company", "Unreadable file of the company with a short name", "Unreadable file with no guess" and "Scan without a key".
- [x] 5.4 Test first, then code: the `catalogue:` report line, and the cache on a second run. Verify "Report line" and "Second run from the cache".

## 6. Perimeter

- [x] 6.1 Write the prompt `perimeter_v1.md` and its schema: one canonical name per entity, the event types, the control start and end with `null` when unknown, the declared boundary kept apart, verbatim quotes with addresses. Verify that it loads and is accepted by the settings check.
- [x] 6.2 Test first, then code: selection of the documents to send (`own` with the structure flag) and the input limit (largest documents left out first, each with a warning). Verify "Only own structure documents are sent", "No structure documents" and "Too many structure documents".
- [x] 6.3 Test first, then code: the quote check (white space and case normalised, dates and numbers through `same_value`, address corrected within the cited document, event discarded otherwise, entity dropped when no event is left, a control date that loses its event becomes unknown). Verify "Quote with different spacing and case", "Invented quote", "Quote at the wrong address" and "Document that was not sent", plus a quote whose date is written `14.05.2024` against a unit with `14 May 2024`. Also the date-in-source rule: verify "Date written differently in the quote", "Date elsewhere in the cited unit" and "Date not in the source".
- [x] 6.4 Test first, then code: control periods with their events, and the `self_declared_basis` flag. Verify "Site sold during a year", "Closure of operations is not the end of control" and "Period only from a questionnaire". Dates come from the event roles, the widest period on conflict: verify "Two end dates".
- [x] 6.5 Test first, then code: the per-year view. Verify "Part of a year", "Year after the sale" and "Acquisition during a year", with the dates written by hand, and a leap-year interval that ends on `2024-02-29`.
- [x] 6.6 Test first, then code: declared statements and discrepancies. Verify "Declared exclusion does not shorten control", "Declared excluded, controlled for part of the year", "Declared included, never controlled in the year" and "Entity only in the declared boundary".
- [x] 6.7 Test first, then code: failures and the `perimeter:` report line. Verify "No key", "Invalid answer twice" and "Report line" of the company-perimeter delta.

## 7. CLI integration, documentation and the real data room

- [x] 7.1 Test first, then code: `main` runs the catalogue and the perimeter after extraction with an injected transport and logs the `catalogue:` and `perimeter:` lines in order; the CSV stays header-only. Verify the four scenarios of "The run catalogues the data room and builds the perimeter", and that every earlier CLI test still passes.
- [x] 7.2 Update the README (what the catalogue and the perimeter are, the new settings, what happens without a key, the cost of one call per document) and `KNOWN_LIMITATIONS.md` (the strict perimeter quote check, no Jev on the catalogue, company identified by the model, outline-only cards for documents over the limit). Verify that every command in the README still runs as written.
- [ ] 7.3 Integration check, not a unit test (local data, never committed): run `python -m esgcheck input_data/objectives.md input_data/dataroom/ out.csv` twice with an Anthropic key. Check the three points of the done-when criterion in the proposal against the logged cards and perimeter: the four reports of other companies, the five self-declared documents, and the site sold during 2024 with its recorded discrepancy. Check that the second run shows `calls 0`. Record the call count, the time, the cost estimate and any wrong labels in `plan.md`; wrong labels are fixed in the prompts, never in code. Also count the `warning:` lines "the date … is not in the source" and check each against the document: if real dates are lost because of an unrecognised way of writing them, propose to the owner the fallback recorded in `KNOWN_LIMITATIONS.md` (the model also returns the date as written; code checks that text is in the source and that its numbers match).

## Workflow follow-up

- After every group has passed review and manual testing and 7.3 meets the done-when criterion, run `openspec-archive-change`, then tick the stage 2 items in `plan.md`.
- Merge into `main` only with the owner's approval.
