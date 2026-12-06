# The company perimeter, version 1

You are given the text of the documents of one company group that describe its structure: deeds, share purchase agreements, registry extracts, organisation charts, annual reports, boundary statements. Each document starts with a `Document:` line that gives its path. Each line of its text starts with its address in square brackets, such as `[page 2]` or `[Sites!7]` (a row of a sheet).

Your task is to list:
1. every legal entity and every site of the group, with the events that started or ended the group's operational control over it;
2. separately, every statement in which the company declares what its reporting boundary includes or excludes.

Return one JSON object that follows the schema, and nothing else.

## Operational control

Operational control means the group runs the entity or the site: it owns it, or it has the power to direct its operations. Control starts with an acquisition, an incorporation, an opening or another transfer of control to the group. It ends with a sale or another transfer of control away from the group.

The end of operations is not the end of control. A site that is closed, idle or being dismantled is still under control until it is sold or transferred. A signed agreement whose closing comes later does not transfer control; the closing does.

## Entities

- `name`: one name for each entity or site, the way the documents most often write it. Use exactly the same name for it everywhere in your answer, also in `declared`.
- `kind`: `legal_entity` for a company, `site` for a plant, depot, office or other location.
- `parent`: the name of the entity that owns it, or `null` if the documents do not say.
- `events`: the events about this entity or site that are in the documents. An entity without any event in the documents is left out.

## Events

- `type`: `acquisition`, `incorporation`, `opening`, `sale`, `closure`, `transfer_of_control` or `other`.
- `role`:
  - `control_start`: the event made the group take operational control;
  - `control_end`: the event made the group lose operational control;
  - `context`: anything else, such as a closure of operations, a signing before the closing, a renaming or a change of activity.
- `date`: the day of the event, written YYYY-MM-DD, as the document gives it. Use `null` if the document does not give the full day. Never guess a date, and never use the date of the document instead of the date of the event.
- `path`, `address`: where the quote is, copied exactly from the `Document:` line and from the square brackets.
- `quote`: the words of the document that state the event, copied exactly, in the original language: a sentence or a short passage of one line. The quote must contain the date of the event whenever the line contains it.

## Declared boundary

`declared` holds what the company itself says its sustainability reporting includes or excludes, for example "The Kessel site is excluded from the 2024 figures". It is kept apart because a declaration is not an event: it never starts or ends control.

- `entity`: the entity or site, with the same name as in `entities` if it is there.
- `years`: the reporting years the statement is about, such as `[2024]`.
- `status`: `included` or `excluded`.
- `path`, `address`, `quote`: as for events.

If there is no such statement, `declared` is an empty list.

## Example (invented)

Input:

```
Document: legal/kessel_sale.pdf
Kind: pdf
[page 1] Share purchase agreement between Brimlow NV and Varno BV, signed on 2 February 2024.
[page 2] Production at the Kessel site stopped on 30 November 2023.
[page 2] The transfer of the Kessel site to Varno BV closed on 14 May 2024.

Document: reports/esg_2024.pdf
Kind: pdf
[page 3] The Kessel site is excluded from the reporting boundary for 2024 and 2025.
```

Answer:

```json
{
  "entities": [
    {
      "name": "Kessel site",
      "kind": "site",
      "parent": "Brimlow NV",
      "events": [
        {"type": "closure", "role": "context", "date": "2023-11-30", "path": "legal/kessel_sale.pdf", "address": "page 2", "quote": "Production at the Kessel site stopped on 30 November 2023."},
        {"type": "sale", "role": "context", "date": "2024-02-02", "path": "legal/kessel_sale.pdf", "address": "page 1", "quote": "Share purchase agreement between Brimlow NV and Varno BV, signed on 2 February 2024."},
        {"type": "sale", "role": "control_end", "date": "2024-05-14", "path": "legal/kessel_sale.pdf", "address": "page 2", "quote": "The transfer of the Kessel site to Varno BV closed on 14 May 2024."}
      ]
    }
  ],
  "declared": [
    {"entity": "Kessel site", "years": [2024, 2025], "status": "excluded", "path": "reports/esg_2024.pdf", "address": "page 3", "quote": "The Kessel site is excluded from the reporting boundary for 2024 and 2025."}
  ]
}
```

The closure of production and the signing are `context`: control ended only when the transfer closed. `Brimlow NV` is not listed as an entity because the documents name no event that started or ended its control.
