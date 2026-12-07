# Tasks

## 1. Candidates found by code

- [x] 1.1 Keyword search over pages and rows (normalisation, substring and word-start match); verify by the failing-first tests of "Keyword fragments are found by code"
- [x] 1.2 Rarity ranking and `candidate_cap`; verify by the two ranking scenarios
- [x] 1.3 Metric codes from the objective text, ranges and parse codes; verify by the three code scenarios
- [x] 1.4 Record the matching limits (English range words, word forms) in `KNOWN_LIMITATIONS.md`; verify the entry is there

## 2. Model layer: shared cached part, long answers, spend

- [x] 2.1 Move limit and spend bookkeeping into a shared object with no change of behaviour; verify the existing spend tests still pass
- [x] 2.2 Requests with a shared part: cache marker, disk key over both parts, first-alone ordering; verify by the "shared part" scenarios
- [x] 2.3 Cache-write and cache-read tokens in usage, price and `spend:` lines; verify by the price scenarios
- [x] 2.4 Streaming evidence requests with their own limit, timeout and effort, and their settings with validation; check the SDK shapes in the documentation first; verify by the cut-off and bad-value scenarios
- [x] 2.5 Document the new settings in `.env.example`; verify `tests/test_env_example.py` passes
- [ ] 2.6 Live mechanics check, at most 3 requests over an invented example: the second request reads the prompt cache; save the answers under `.agent-reports/`

## 3. Facts and their checks

- [ ] 3.1 Data model and the data-room text with document identifiers; verify the rendered text of a synthetic room, equal between two builds
- [ ] 3.2 Answer schema and shape check (unknown identifiers fail the answer); verify by the unknown-condition scenario
- [ ] 3.3 Quote and number checks, address correction, discarded facts; verify by the four quote scenarios
- [ ] 3.4 Event dates, estimate markers, reliability, `company_conflict`, number roles; verify by their scenarios
- [ ] 3.5 Coverage per element and year; verify by the coverage scenarios

## 4. Suggestions, extraction run and completeness

- [ ] 4.1 Catalogue suggestion request and `evidence_candidates_v1`; verify by the three suggestion scenarios
- [ ] 4.2 `evidence_extract_v1` and one request per objective, with the size limit fallback; verify by the request-content and limit scenarios
- [ ] 4.3 Unavailable objectives; verify by the failed-extraction and no-key scenarios
- [ ] 4.4 Completeness and the one follow-up; verify by the three candidate scenarios
- [ ] 4.5 Live mechanics check, at most 3 requests over an invented room: suggestion, extraction, quotes survive the check

## 5. Jev client

- [ ] 5.1 Transport protocol, request content and answer check, live transport over `typesafe-sdk` (documentation checked first); verify by the request and malformed-answer scenarios
- [ ] 5.2 Disk cache, retries, missing and rejected key; verify by their scenarios, and that no key value reaches the log
- [ ] 5.3 Splitting of long documents and many questions; verify by the splitting scenario
- [ ] 5.4 Run limits, price and `spend:` line, with the price setting and `.env.example`; verify by the two limit scenarios
- [ ] 5.5 Live mechanics check, at most 3 Jev requests over an invented document

## 6. Absence check

- [ ] 6.1 Collect open questions per element, condition and year; verify by the "what is checked" scenarios
- [ ] 6.2 Jev over every document and the threshold; verify by its three scenarios
- [ ] 6.3 Re-read of flagged documents and recomputed coverage; verify by the three re-read scenarios
- [ ] 6.4 Batch scan with `absence_scan_v1` when Jev cannot; verify by the no-key and partial-failure scenarios
- [ ] 6.5 `absent` versus `unconfirmed`, unread files; verify by their scenarios and the "left out of the suggestions" test

## 7. Run, report and documents

- [ ] 7.1 Wire the search into the command with the `evidence:` and per-year lines; verify by the three CLI scenarios
- [ ] 7.2 README (what the stage does, the TypeSafe key, new limits) and `KNOWN_LIMITATIONS.md`; verify the documented command runs with a request limit of 0
- [ ] 7.3 Ask the owner before the run: state the number of requests and the cost; run one objective first and report its tokens
- [ ] 7.4 One full run on the real files, then a second run showing `calls 0`; check the stage's "done when" and the verified facts by hand, keep notes only in `.agent-reports/`, update `plan.md`

## Workflow follow-up

- Archive the change after review, testing and the owner's check of the live run.
- Merge into `main` only with the owner's approval.
