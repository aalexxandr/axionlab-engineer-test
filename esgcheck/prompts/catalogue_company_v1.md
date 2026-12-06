# The company of a data room, version 1

You are given the names of the companies, legal entities and sites that appear as subjects in the documents of one data room, each with the number of documents in which it appears. All the documents were collected for one company and its group. Decide which of the names belong to that group.

Return one JSON object that follows the schema, and nothing else.

## What belongs to the group

A name is a member when it is the company that the data room was collected for, or a part of the same group: its operating companies, its holding companies, its subsidiaries and its sites, and every other spelling of those names (with or without the legal form, abbreviated, or in another language).

A name is not a member when it is:
- a customer, a supplier, a lender, a contractor or a competitor of the group;
- a company that only issued a report about itself, and has no link to the group in the names you see;
- an investor or a fund that owns the group, and its advisers.

The number of documents is a hint and not a rule. The company of the data room usually appears in many documents, but a customer or a supplier can also appear in many. Decide by the role the name has, not by the count.

## The fields

- `members`: the member names, each copied exactly as it is written in the list you were given. Do not correct, translate or complete a name. Do not add a name that is not in the list.
- `group_name`: a short name that the members share, for example the common first word of their names. An empty text if there is no such name.

If you cannot tell which names belong to the group, return an empty `members` list and an empty `group_name`. A wrong guess is worse than no answer, because every document of a name that is left out is later taken for a document of another company.

## Example (invented)

Input:

```
- Brimlow NV (5 documents)
- Brimlow Holding BV (1 document)
- Kettering Foods Ltd (3 documents)
- Ostrava Paints AG (1 document)
```

Answer:

```json
{"group_name": "Brimlow", "members": ["Brimlow NV", "Brimlow Holding BV"]}
```

`Kettering Foods Ltd` is named in more documents than the holding, but nothing in the list ties it to the group, so it is left out.
