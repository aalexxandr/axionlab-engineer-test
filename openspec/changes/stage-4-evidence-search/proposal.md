# Proposal

## Why

The system now has the documents as addressed text, a catalogue, a perimeter and each objective split into conditions, but nothing connects an objective to the text that proves or disproves it. The most likely failure on unseen objectives is a missed document, so the search needs independent paths and an explicit check before anything is called absent.

## What Changes

- **Candidates (three independent paths).** Code finds rows and pages by the objective's keywords, ranked by how rare the matched words are and capped per condition. Code finds rows by the metric codes the objective cites, read from its text and not only from the model's parse. Sonnet lists likely documents from the catalogue, per condition and per evidence item.
- **Fact extraction.** One Sonnet request per objective over the whole data room, held in Anthropic's prompt cache. Each fact carries a condition, a year, a verbatim quote and address, the date of the event, whether it supports or contradicts, whether it matches the evidence line, who produced the number and what it relies on.
- **Code checks each fact.** The quote must be in the document, a number must be in its quote, an event date must be written in the source, estimate words mark the fact as an estimate, and the document's reliability comes from the catalogue.
- **Completeness.** Every candidate must be used by a fact or rejected with a reason; what is skipped is asked about once more.
- **Absence check.** For every evidence element or condition without proof in a year, Jev is asked about every document; flagged documents are re-read in full by Sonnet. Without Jev, Sonnet scans the documents in batches. Absence is reported as confirmed only when every document was really checked.
- **Jev client**, with the same cache, retry, key and spend-limit rules as the Anthropic client.
- **Model layer.** Prompt caching of a shared prefix, longer answers for evidence requests, and cache tokens in the spend figures.
- **Run.** The command searches evidence after parsing the objectives and logs what was found. The CSV still has only its header.

**Out of scope:** fuzzy quote matching, arithmetic, threshold comparison and sensitivity (stage 5); judging semantic conditions, asking Jev the verification questions and writing `value` and `reason` (stage 6); statuses and `confidence` (stage 7); CSV rows and the journal (stage 8); second OCR (stage 1b).

**Done when** (stage 4 of the plan): on the real files, the key documents and rows listed in the local tracker for this stage are among the verified facts of their objectives; and in a synthetic test, a document left out of the catalogue candidates is still found through keywords or through the absence check.

## Capabilities

### New Capabilities
- `evidence-candidates`: which rows, pages and documents are likely to matter for each condition of an objective.
- `evidence-extraction`: the facts taken from the data room for each objective and year, how code checks them, and that no candidate is silently skipped.
- `absence-check`: what happens before missing evidence is accepted as absent.
- `jev-calls`: how the system calls Jev: model version, cache, retries, key handling, size limits and spend.

### Modified Capabilities
- `model-calls`: adds requests with a cached shared prefix, longer answers for evidence requests, and cache tokens in usage and price.
- `runtime-settings`: adds the settings of this stage.
- `cli-entrypoint`: the run searches the evidence and reports it.

## Impact

- New package `esgcheck/evidence/`; new `esgcheck/jev/`; changes in `esgcheck/model/` (prefix caching, streaming, spend), `settings.py`, `cli.py`, `.env.example`; new prompt files.
- No new dependency: `typesafe-sdk` is already listed and not yet used.
- Cost: this is the first stage that sends the whole data room to the model and the first that calls Jev. A cold run adds a few US dollars at most under the default limit; a repeated run costs nothing.
