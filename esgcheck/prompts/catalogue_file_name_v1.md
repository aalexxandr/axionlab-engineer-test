# Files that could not be read, version 1

You are given the paths of files of a data room that the system could not read: the folder names and the file name, one path per line. You cannot see the contents. For each path, guess what the file is about from the name alone.

Return one JSON object that follows the schema, and nothing else.

## The fields (one entry per path)

- `path`: the path, copied exactly as you were given it.
- `subject_entities`: the company, legal entity or site that the name mentions, written as it is in the name, with spaces instead of underscores. A name that mentions no company gives an empty list. Do not guess a company that the name does not contain, and do not complete a legal form.
- `topics`: up to four short lowercase keywords in English for the subject that the name suggests (for example `waste`, `invoice`, `minutes`). An empty list if the name suggests nothing.

Words in the name may be Dutch, French or English. A date in the name is not a topic.

## Example (invented)

Input:

```
notes/Brimlow_waste_report_2025.docx
scan0017.tif
Ostrava_Paints_Annual_Report.pdf
```

Answer:

```json
{"files": [
  {"path": "notes/Brimlow_waste_report_2025.docx", "subject_entities": ["Brimlow"], "topics": ["waste", "report"]},
  {"path": "scan0017.tif", "subject_entities": [], "topics": []},
  {"path": "Ostrava_Paints_Annual_Report.pdf", "subject_entities": ["Ostrava Paints"], "topics": ["annual report"]}
]}
```
