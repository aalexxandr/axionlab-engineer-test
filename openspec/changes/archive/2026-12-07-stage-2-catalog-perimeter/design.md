# Design

## Context

Stage 1 gives an `Extraction`: `Document`s made of addressed `Unit`s, and an `ExtractionReport` with unsupported files, file errors and unrecognised scanned pages. The model layer (`esgcheck/model/`) only knows one request shape: an image plus a prompt sent to the OCR model. It has a content-hash disk cache, retries, key handling and counters, and it runs one request at a time.

Objectives are not parsed yet (stage 3). So this stage cannot know which objective a document serves. It describes documents and the company structure in terms that later stages can match against.

See `proposal.md` for the motivation and the scope, and the delta specs for the required behaviour.

## Goals / Non-Goals

**Goals:**
- Use one request and answer path for every text task, so that the same path also serves stages 3–6: a versioned prompt, a JSON schema, checks by code, one corrected retry, a cache only for checked answers, and bounded parallel requests.
- Have the model classify, and have code decide everything that is arithmetic or a set operation: outline, company marking, quote check, per-year control, discrepancies.
- Degrade without a key or on failures: the run always finishes, and what is missing is visible in the log.

**Non-Goals:**
- Prompt caching of the data room at Anthropic, and an overall time budget (stage 8).
- Persisting the catalogue as a file. It lives in memory and in the model cache; the journal file is stage 8.
- Per-objective relevance of documents.

## Decisions

### D1. Components and who does them

| Component | Done by | Why |
|---|---|---|
| Document text for a request (addresses, business numbers, outline) | code | Deterministic serialisation of stage 1 units; also the cache input |
| Outline of workbooks and CSV (sheets, row counts, hidden flag, first/last business number) | code | Plain counting over units; the model only adds section headings |
| Card fields: subjects, issuer, reliability, dates, period, languages, summary, topics, structure flag, section headings | Sonnet | Reading and classifying text in three languages |
| Card check (schema, allowed values, ISO dates, period order, section addresses exist) | code | Rules that code can decide |
| Company group and its members | Sonnet, one call | Grouping entity names that are spelled differently (legal forms, holding and operating companies) is text work |
| Marking cards `own` / `other` / `unknown`, and dropping members that were never sent | code | A set operation over the model's answer |
| Cards for unreadable files | Sonnet, one batched call over paths only; code without a key | Guessing the subject from a file name is text work; relevance follows from the company marking in code |
| Perimeter events and declared boundary statements | Sonnet, one call | Reading contracts, minutes and site lists |
| Quote check of perimeter events and statements | code | Project rule: every model quote is checked against the extracted text |
| Per-year control, discrepancies, `self_declared_basis` flag | code | Date arithmetic and comparison |
| Jev | not used | Catalogue and perimeter are metadata, not a `met` decision. Jev checks evidence in stages 4.4 and 6. A wrong `self_declared` label is a risk; stage 9 measures it (see Risks) |

### D2. One structured text request path in the model layer

`Request` gets an optional image and a text input, and the answer gets a JSON schema. `ModelClient` gets a method that takes the prompt, the input text, the schema and a checking function supplied by the caller. The method:
- sends the request;
- parses the answer as JSON and runs the check;
- on failure, sends the problems back once as a follow-up user turn;
- returns either a checked value or `Unavailable`.

Only checked answers are cached. The cache key covers the model, the prompt version, the prompt text, the schema and the input text; `DiskCache.key` already takes length-prefixed parts.

The live transport asks for structured output through `output_config={"format": {"type": "json_schema", "schema": ...}}`. This field exists in the current `anthropic` SDK (checked through Context7); confirm it against the installed version before coding. Structured output limits the shape of the answer but not its meaning, so the check in code stays mandatory.

*Alternative:* free-form JSON in the prompt, without a schema. More invalid answers and more retries. The schema is cheap, so we use it.

*Alternative:* tool use to force JSON. It works but is more verbose. Structured output is the purpose-built feature.

### D3. Parallel requests

Catalogue requests are independent. They run in a `ThreadPoolExecutor` with `max_parallel_requests` workers. The SDK client is synchronous and thread-safe. The counters and the "key rejected" switch in `ModelClient` are protected by a lock.

When the key is rejected, the client stops sending at once. Requests already open may still finish, so with more than one worker more than one request can be sent before the switch takes effect. The spec scenario therefore uses one worker.

Results are collected by document index, never by completion order.

*Alternative:* asyncio with the async SDK client. It would mean rewriting the stage 1 path for little gain at 60–100 requests.

### D4. Document text sent to the model

Each unit is serialised as `[<address>] (<business number>) <text>`, the business number in parentheses and only when the unit has one, under a header with the path, the kind and the outline. A sheet with no non-empty row has no unit, so it is not in the outline. When the text exceeds `catalogue_max_input_chars`, code keeps:
- the header;
- the outline;
- the first units of each sheet, or the first pages, sharing the budget evenly.

Such a card is flagged `truncated`. With the default limit (120 000 characters, about 30 000 tokens) no document of a typical data room is cut. The limit protects against pathological files.

### D5. Company identification

There is no CLI argument; this was the owner's decision. After the cards are made, code collects the distinct subject entity names and the number of documents for each, and sends them in one request. The answer gives a group name and the members, which must be a subset of the names sent; unknown names are dropped and logged.

Code matches names exactly after normalising case and white space. A wrong answer here would mislabel many cards, so the group and its members are logged in full and can be reviewed.

*Alternative:* majority vote by code. It fails on spelling variants such as `X NV` and `X Holding BV`, and on customers and suppliers that appear often.

### D6. Unreadable files

The unreadable set is the union of:
- `ExtractionReport.unsupported`;
- `ExtractionReport.errors`;
- documents in which no unit has recognised text.

Their relative paths go into batched requests (split so that each one fits `catalogue_max_input_chars`). The model returns a guessed subject entity and topics for each path, from the name alone.

The guesses do **not** go into the company request: a file name is a weak witness, and counting it would skew the group. The company is identified from the cards made from document text only. After that, code marks the file-name cards:
- a guessed subject is compared with the group by a soft rule, because a file name rarely has the legal form: the legal forms (`NV`, `BV`, `AG`, `Ltd`, `GmbH`, `SA` and similar) are dropped, and the guess matches when its words are the first words of a member, or when it starts with the words of the group name; a guess made only of a legal form is no guess;
- a card is `other` only when it has a guessed subject and none matches; with no guess it is `unknown`.

Relevance is `possible` unless the card is `other`. A wrong `not_relevant` would hide a file that may hold the proof, so the soft rule leans towards `own`. A document with only some pages unrecognised gets one normal card, with the basis `text` and the list of unrecognised page addresses, so stage 7 can still see what was not read. Without a key, a file-name card has an unknown subject and relevance `possible`.

### D7. Perimeter model and the quote check

The answer is a list of entities. Each entity has a name, a kind (`legal_entity` or `site`), a parent, a control start and end (date or `null`), and events. Each event has a type, a date, a path, an address and a quote. Declared boundary statements form a separate list.

The quote check normalises white space and case, then looks for the quote:
1. first in the cited unit;
2. then in any unit of the cited document, and if found, the address is corrected;
3. dates and numbers inside the quote are compared through `values.same_value`, so `14 May 2024` matches `14.05.2024` in the unit.

The check is deliberately strict; stage 5 brings the fuzzy matcher. If the quote that fixes a control date is discarded, that date becomes unknown. If no event is left, the entity is dropped.

Each event has a role: `control_start`, `control_end` or `context` (a closure of operations, a signing before the closing, a renaming). The model does not give the control dates; code derives them from the kept events:
- the start is the earliest kept `control_start` date, the end the latest kept `control_end` date, and `None` when there is none;
- when several kept events of one role have different dates, the widest period is taken and a `warning:` is logged. A wider period can only add a discrepancy, never hide one.

The date of a kept event must be in its source: among the dates of the quote, compared through the value normal form, or else among the dates of the unit where the quote was found (a date in the heading of a deed). If it is in neither, the event is kept as `context`: it fixes no control date, and a `warning:` is logged. A quote supports a date only when the date is really there.

The flag `self_declared_basis` looks at the kept events that fix a control date; a `context` event from a primary record does not lift it, because it proves no date. Without any dated event, all kept events count.

"Discarded" in the report counts both the events and the declared statements whose quote failed.

### D8. Per-year view and discrepancies

Code holds the control intervals and offers `control_in_year(entity, year)`, which returns `(first_day, last_day)` or `None`. Declared statements are compared for each year they name; the rules are in the spec. Discrepancies are kept as records for stage 6 and the stage 8 journal, and are logged as warnings.

Entities are matched to declared statements by normalised name. If a name differs, there is no match, and the result is an `info:` line, never an invented discrepancy.

### D9. Prompts

Four new files in `esgcheck/prompts/`: `catalogue_card_v1`, `catalogue_company_v1`, `catalogue_file_name_v1` and `perimeter_v1`. They are written with `prompt-engineering-patterns`:
- the role and the task;
- definitions of the three reliability types, with synthetic examples;
- the rule that the document date and the data period are different things;
- verbatim quotes with addresses;
- `null` instead of a guess;
- strict JSON.

The examples are invented and contain no data room text.

### D10. Test seams

All new seams go through public functions, with recorded model answers from a scripted transport. Tests never touch the network.

1. **Card check and assembly:** recorded JSON answers give a card or `unavailable`.
2. **Outline:** synthetic workbooks and CSV files give the outline, with no model involved.
3. **Company marking:** subject lists and a recorded company answer give `own`/`other`/`unknown`.
4. **Unreadable-file cards:** from a synthetic extraction report.
5. **Perimeter quote check:** unit texts and quotes give kept, corrected or discarded events.
6. **Per-year view and discrepancies:** pure code, with expected values worked out by hand from dates.
7. **Model layer:** structured requests, one retry, cache rules, the parallel limit and exact counters, using a transport that records concurrency.
8. **CLI:** `main` with an injected transport.

## Risks / Trade-offs

- **[The model labels a self-declared document as a primary record. Stage 7 could then accept a `met` on the company's own word.]** → The prompt has explicit definitions and examples. The done-when check covers the known self-declared documents. Stage 9 reports the reliability labels for review. Code can also flag likely self-declared documents (the issuer is the company, and the document is a questionnaire or factsheet), but only as a log hint, never as a decision.
- **[Company identification goes wrong, for example the group is taken to be a frequent customer.]** → The full group is logged. Members must come from the names sent. A card about both the company and a customer counts as `own`.
- **[An entity is spelled differently in the declared boundary and in the events, so a discrepancy is missed.]** → An `info:` line is logged for unmatched names. The perimeter prompt asks the model to reuse one canonical name per entity in both lists.
- **[The strict quote check discards correct events (OCR noise, hyphenation).]** → Discards are logged with their address. Stage 5's fuzzy matcher can replace the check later. A discarded date becomes unknown instead of being wrong.
- **[About 60 Sonnet calls on a cold run add cost and time.]** → Parallel requests with the settings limit, and the content-hash cache, so repeat runs cost 0 calls. Prompt caching comes in stage 8.
- **[Threads in the model client.]** → A lock around the shared counters and the rejected-key switch. A concurrency test with a transport that records how many requests are open at once.

## Migration Plan

Additive. The CSV contract does not change. New settings have defaults. Old cache entries stay valid, because their keys do not change.

## Open Questions

- The default input limits (120 000 and 400 000 characters) are first estimates. The live check of the done-when criterion will show whether they need tuning; tuning changes only the defaults.
