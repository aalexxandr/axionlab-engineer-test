# document-extraction Specification

## Purpose

Turns every supported file of the data room into text units that carry a precise address (page, sheet row with business number, CSV row), so that later stages can cite and verify exactly where a fact comes from.

## Requirements

### Requirement: Every data room file is visited
The system SHALL visit every file under the data room folder, including subfolders, and produce one document per file with its path relative to the data room and the SHA-256 hash of its bytes. Files whose name, or the name of a folder above them inside the data room, starts with `.`, and Office lock files whose name starts with `~$`, SHALL be skipped without a report entry.

#### Scenario: Files in subfolders
- **GIVEN** a data room with `a.pdf` and `sub/b.csv`
- **WHEN** the data room is extracted
- **THEN** there are two documents with paths `a.pdf` and `sub/b.csv`

#### Scenario: Hidden system file
- **GIVEN** a data room with `a.csv` and `.DS_Store`
- **WHEN** the data room is extracted
- **THEN** there is one document, `a.csv`
- **AND** the report lists no unsupported file

#### Scenario: File inside a dot folder
- **GIVEN** a data room with `a.csv` and `.Trash/old.csv`
- **WHEN** the data room is extracted
- **THEN** there is one document, `a.csv`, and the report lists no unsupported file

#### Scenario: Office lock file
- **GIVEN** a data room with `real.csv` and a 165-byte file `~$real.csv`
- **WHEN** the data room is extracted
- **THEN** there is one document, `real.csv`, and the report lists no error

#### Scenario: Same content, different names
- **GIVEN** two files `x.csv` and `y.csv` with identical bytes
- **WHEN** the data room is extracted
- **THEN** both documents have the same hash and both are listed

### Requirement: PDF text layer per page
The system SHALL turn each page of a PDF with a text layer into one unit with address `page <n>` (counted from 1), source `text_layer` and the page text in reading order.

#### Scenario: Two-page PDF
- **GIVEN** a PDF whose page 1 contains `Alpha 100` and page 2 contains `Beta 200`
- **WHEN** it is extracted
- **THEN** there are two units with addresses `page 1` and `page 2`
- **AND** the text of `page 2` contains `Beta 200` and not `Alpha 100`
- **AND** both units have source `text_layer`

### Requirement: Scanned pages are detected
The system SHALL treat a PDF page as scanned when its text layer has fewer non-space characters than the setting `scan_min_chars` and the page holds at least one image. A page with too little text and no image SHALL keep its text as a `text_layer` unit; a page with no text and no image SHALL be a unit with empty text and the flag `blank`.

#### Scenario: Image-only page
- **GIVEN** a PDF page that holds only an image and no text layer
- **WHEN** it is extracted
- **THEN** the unit for that page has source `ocr` or the flag `not_recognized`

#### Scenario: Blank page
- **GIVEN** a PDF whose page 2 has no text and no image
- **WHEN** it is extracted
- **THEN** the unit `page 2` has empty text and the flag `blank`
- **AND** no model call is made for it

#### Scenario: Short text and no image
- **GIVEN** `scan_min_chars` is `20` and a page with the text `Total 5` and no image
- **WHEN** it is extracted
- **THEN** the unit has the text `Total 5` and source `text_layer`
- **AND** it does not have the flag `blank`

#### Scenario: Page with a short caption and an image
- **GIVEN** `scan_min_chars` is `20` and a page with an image and the text `Page 3` only
- **WHEN** it is extracted
- **THEN** the page is treated as scanned

### Requirement: Scanned pages are transcribed by the model
The system SHALL render each scanned page to an image and have the model transcribe it. The unit SHALL get source `ocr`, the transcribed text and the flag `numbers_unverified`.

#### Scenario: Transcription with a key
- **GIVEN** an Anthropic key and a scanned page for which the model returns `Certificate total 1 500 MWh`
- **WHEN** the page is extracted
- **THEN** the unit text is `Certificate total 1 500 MWh`
- **AND** the unit has source `ocr` and the flag `numbers_unverified`

#### Scenario: No Anthropic key
- **GIVEN** no Anthropic key and a PDF with one scanned page
- **WHEN** the data room is extracted
- **THEN** the unit has empty text and the flag `not_recognized`
- **AND** the log has one `warning:` line saying that scanned pages were not recognised and how many
- **AND** the extraction of the other files continues

#### Scenario: Model call fails
- **GIVEN** an Anthropic key and a model that answers every request with an error
- **WHEN** a scanned page is extracted
- **THEN** the unit has the flag `not_recognized` and a note with the cause
- **AND** the report lists the file and page with the cause (a page error, not a file error) and the log has a `warning:` line for it

#### Scenario: Page without text
- **GIVEN** a scanned page for which the model answers `[no text]`
- **WHEN** the page is extracted
- **THEN** the unit has empty text and the flag `blank`, and is not counted as not recognised

#### Scenario: Page image too large
- **GIVEN** a scanned page that cannot be rendered below `scan_max_image_bytes` at 72 dpi or more
- **WHEN** the page is extracted
- **THEN** no request is sent, the unit has the flag `not_recognized` and the cause says that the page image is too large

### Requirement: Page images respect the API limits
The system SHALL render a scanned page at `scan_dpi`, SHALL keep its longest side within `scan_max_edge` pixels, and SHALL render it again at 80 % of the resolution until the PNG is within `scan_max_image_bytes`, never going below 72 dpi.

#### Scenario: Resolution
- **GIVEN** an A4 scanned page and `scan_dpi` of `150`
- **WHEN** it is rendered
- **THEN** the image is about 1240 by 1754 pixels

#### Scenario: Longest side limited
- **GIVEN** `scan_max_edge` of `1000`
- **WHEN** an A4 page is rendered at 200 dpi
- **THEN** the longest side of the image is at most 1000 pixels

#### Scenario: Image over the byte limit
- **GIVEN** a page whose PNG at 200 dpi is larger than `scan_max_image_bytes`
- **WHEN** it is rendered
- **THEN** it is rendered again at a lower resolution until the PNG fits

### Requirement: Excel sheets row by row
The system SHALL extract every sheet of an XLSX workbook, hidden sheets included, as one unit per non-empty row with address `<sheet>!<row>`, source `cell`, and text made of `<cell>: <value>` parts joined by ` | `. Units of a hidden sheet SHALL carry the flag `hidden_sheet`.

#### Scenario: Row text and address
- **GIVEN** a sheet `Data` whose row 4 has `Waste` in `A4` and `1250` in `C4`
- **WHEN** it is extracted
- **THEN** there is a unit with address `Data!4` and text `A4: Waste | C4: 1250`

#### Scenario: Hidden sheet
- **GIVEN** a workbook with a visible sheet `Main` and a hidden sheet `Extra` with one filled row
- **WHEN** it is extracted
- **THEN** the unit from `Extra` exists and has the flag `hidden_sheet`

#### Scenario: Empty rows skipped
- **GIVEN** a sheet whose rows 1 and 3 are filled and row 2 is empty
- **WHEN** it is extracted
- **THEN** there are units for rows 1 and 3 only

### Requirement: Excel values are rendered in one way
The system SHALL render cell values so that whole numbers have no decimal part (`1250`, not `1250.0`), other numbers use `.` as decimal separator without grouping and never an exponent (`0.0000001`, not `1e-07`), dates are `YYYY-MM-DD`, date-times are `YYYY-MM-DD HH:MM` (with `:SS` when the seconds are not zero), and booleans are `TRUE` or `FALSE`. A cell comment SHALL be added to the row text as `[comment <cell>: <text>]`.

#### Scenario: Number and date cells
- **GIVEN** a row with the number `0.25` in `B2` and the date 31 March 2024 in `C2`
- **WHEN** it is extracted
- **THEN** the row text contains `B2: 0.25` and `C2: 2024-03-31`

#### Scenario: Comment on a cell
- **GIVEN** cell `B5` with value `12` and the comment `estimated`
- **WHEN** it is extracted
- **THEN** the text of row 5 contains `B5: 12` and `[comment B5: estimated]`

### Requirement: Formula cells use stored values
The system SHALL use the value stored in the workbook for a formula cell. When there is no stored value, the system SHALL recompute formulas made of numbers, cell references, `+ - * /`, parentheses and `SUM`, `AVERAGE`, `MIN`, `MAX` over the same workbook, and flag the unit `formula_recomputed`; other formulas SHALL be shown as `<cell>: =<formula>` and flag the unit `formula_unresolved`.

#### Scenario: Stored value present
- **GIVEN** `C1` holds `=A1+B1` with the stored value `30`
- **WHEN** it is extracted
- **THEN** the row text contains `C1: 30`
- **AND** the unit has neither `formula_recomputed` nor `formula_unresolved`

#### Scenario: Missing stored value, simple formula
- **GIVEN** `A1` is `10`, `B1` is `20` and `C1` holds `=SUM(A1:B1)` with no stored value
- **WHEN** it is extracted
- **THEN** the row text contains `C1: 30` and the unit has the flag `formula_recomputed`

#### Scenario: Stored empty result
- **GIVEN** `B1` holds a formula whose stored result is the empty text, and `A1` is `1`
- **WHEN** it is extracted
- **THEN** the row text is `A1: 1` and the unit has no `formula_unresolved` flag

#### Scenario: Pathologically nested formula
- **GIVEN** `C1` holds a formula with 300 nested parentheses and no stored value, next to normal cells
- **WHEN** it is extracted
- **THEN** only `C1` is left as `=<formula>` with the flag `formula_unresolved` and all other rows are kept

#### Scenario: Cells far apart
- **GIVEN** a sheet with cells only at `A1`, `A500000` and `T1048576`
- **WHEN** it is extracted
- **THEN** there are exactly three units, produced in seconds and without reading the empty rest of the sheet

#### Scenario: Long chain of formulas
- **GIVEN** `A1` to `A399` each hold `=A<next row>+1` with no stored value and `A400` is `1`
- **WHEN** it is extracted
- **THEN** the text of row 1 contains `A1: 400`
- **AND** all 400 rows are present, so one hard formula never costs the rest of the workbook

#### Scenario: Huge range
- **GIVEN** a formula `=SUM(Data!A1:XFD1048576)` with no stored value over a sheet that uses only `A1` and `B2`
- **WHEN** it is extracted
- **THEN** the result is the sum of the filled cells, computed without reading the empty rest of the range

#### Scenario: Missing stored value, unsupported function
- **GIVEN** `C1` holds `=VLOOKUP(A1,D1:E9,2)` with no stored value
- **WHEN** it is extracted
- **THEN** the row text contains `C1: =VLOOKUP(A1,D1:E9,2)` and the unit has the flag `formula_unresolved`

### Requirement: Business number of a row
The system SHALL give a row unit a business number when one of the first two non-empty text cells of the row is exactly an identifier of the form `<letters or digits>.<digits>[.<digits>…]`, for example `4.1.2`, `0.2.1.11` or `T.3`.

#### Scenario: Identifier alone in the first cell
- **GIVEN** a row with `2.3.1` in `A7` and `Scope 1 emissions` in `B7`
- **WHEN** it is extracted
- **THEN** the unit `Data!7` has the business number `2.3.1`

#### Scenario: Letter prefix
- **GIVEN** a row with `T.4` in `A9`
- **WHEN** it is extracted
- **THEN** the unit has the business number `T.4`

#### Scenario: Numeric cell before the identifier
- **GIVEN** a row with the number `2024` in `A4`, the text `Total` in `B4` and `4.1.2` in `C4`
- **WHEN** it is extracted
- **THEN** the unit has the business number `4.1.2`

#### Scenario: Identifier too far along the row
- **GIVEN** a row with the texts `Section`, `Total` and `4.1.2` in `A4`, `B4` and `C4`
- **WHEN** it is extracted
- **THEN** the unit has no business number

### Requirement: Business number at the start of a text
The system SHALL also take the identifier from the start of a text cell when the identifier is followed by a space and has at least two dots or a letter prefix.

#### Scenario: Identifier followed by a label
- **GIVEN** a row whose `A3` is the text `1.2.5 Board composition`
- **WHEN** it is extracted
- **THEN** the unit has the business number `1.2.5`

#### Scenario: Short numeric label
- **GIVEN** a row whose `A3` is the text `1.5 kg`
- **WHEN** it is extracted
- **THEN** the unit has no business number

### Requirement: What is not a business number
The system SHALL NOT take a number cell, a formula result or a date as a business number, and each part of an identifier SHALL have at most three characters.

#### Scenario: Numbers are not identifiers
- **GIVEN** a row whose `A2` is the number `1.5` and whose `B2` is the text `1.5 kg`
- **WHEN** it is extracted
- **THEN** the unit has no business number

#### Scenario: Date-like text is not an identifier
- **GIVEN** a row whose `A3` is the text `12.03.2024 signed`
- **WHEN** it is extracted
- **THEN** the unit has no business number

### Requirement: CSV rows
The system SHALL produce one unit per non-blank data row of a CSV file, with address `row <n>`, source `csv_row` and text made of `<column>: <value>` parts joined by ` | `. The header is the first non-blank line; `<n>` is the number of the record in the file, counting the header and blank records, so a blank line never shifts the numbers. Empty values are left out, a column without a name is called `column <k>`, and white space inside a value is collapsed.

#### Scenario: Semicolon CSV with European numbers
- **GIVEN** a file with the lines `site;energy_kwh` and `North;1.234,5`
- **WHEN** it is extracted
- **THEN** there is one unit with address `row 2` and text `site: North | energy_kwh: 1.234,5`

### Requirement: CSV reading
The system SHALL detect the delimiter of a CSV file as the one among `;`, `,` and tab that occurs most often in the header line (the first non-blank line) outside quotes (a tie goes to `;`), SHALL let quoted fields hold the delimiter and line breaks, and SHALL decode the file as UTF-8 (with or without BOM), UTF-16 or UTF-32 with a byte order mark, or else as Windows-1252 (Latin-1 for the few bytes it leaves undefined).

#### Scenario: Each delimiter
- **GIVEN** the same table written with `;`, with `,` and with a tab
- **WHEN** each file is extracted
- **THEN** the units are identical

#### Scenario: Quoted field with a line break
- **GIVEN** a record `1;"first line` followed by `second line"`
- **WHEN** it is extracted
- **THEN** there is one unit and its text contains `first line second line`

#### Scenario: Blank line keeps numbering
- **GIVEN** a file `a;b`, an empty line, then `1;2`
- **WHEN** it is extracted
- **THEN** the unit has address `row 3`

### Requirement: Files that are not text
The system SHALL report a `.csv` file that starts like a known non-text format (PNG, PDF, ZIP, old Office, JPEG, GIF) or holds NUL bytes without a UTF-16 or UTF-32 byte order mark as an error with the cause `not a text file`, and SHALL NOT produce a document for it.

#### Scenario: Image under a CSV name
- **GIVEN** a file `a.csv` that holds a PNG image
- **WHEN** the data room is extracted
- **THEN** the report lists `a.csv` with the cause `not a text file` and no document is produced

#### Scenario: Windows-1252 file
- **GIVEN** a CSV whose header contains `é` encoded in Windows-1252
- **WHEN** it is extracted
- **THEN** the unit text contains `é`
- **AND** the report has no error for the file

#### Scenario: Header only
- **GIVEN** a CSV with only the line `a;b`
- **WHEN** it is extracted
- **THEN** the document has no units and no error

### Requirement: Broken and unsupported files do not stop extraction
The system SHALL record a file that cannot be read (damaged, password protected, empty) as an error with the file path and a short cause, and a file of another format as unsupported, and SHALL go on with the other files.

#### Scenario: Damaged PDF
- **GIVEN** a data room with `bad.pdf` containing the bytes `not a pdf` and a valid `good.csv`
- **WHEN** the data room is extracted
- **THEN** the report lists `bad.pdf` with an error
- **AND** `good.csv` is extracted

#### Scenario: Image or other file under a .pdf name
- **GIVEN** a PNG image saved as `img.pdf`
- **WHEN** it is extracted
- **THEN** the report lists `img.pdf` with the cause `not a PDF file`
- **AND** no unit is produced for it

#### Scenario: Repaired PDF
- **GIVEN** a two-page PDF cut to half of its bytes, which the PDF library can still open after repairing it
- **WHEN** it is extracted
- **THEN** every unit of the document has the flag `repaired`
- **AND** the log has the `warning:` line `two.pdf: repaired while reading, content may be incomplete`
- **AND** the report lists no error for it

#### Scenario: Damaged contents inside a workbook archive
- **GIVEN** a workbook whose archive is intact but whose sheet XML is cut off
- **WHEN** it is extracted
- **THEN** the report lists it with the cause `damaged file` and the run goes on

#### Scenario: Password-protected PDF
- **GIVEN** a PDF that needs a password
- **WHEN** it is extracted
- **THEN** the report lists it with the cause `password protected`

#### Scenario: Empty file
- **GIVEN** a zero-byte file `empty.xlsx`
- **WHEN** it is extracted
- **THEN** the report lists `empty.xlsx` with the cause `empty file`

#### Scenario: Unsupported format
- **GIVEN** a file `notes.docx`
- **WHEN** the data room is extracted
- **THEN** the report lists `notes.docx` as unsupported
- **AND** the run does not stop

### Requirement: Repaired files are flagged
The system SHALL keep the text of a PDF that the PDF library had to repair in order to open it, mark every unit of it with the flag `repaired` and log one warning for the file, because pages may have been lost without notice. A repaired PDF with no readable page SHALL be an error with the cause `damaged file`.

#### Scenario: Repaired file without pages
- **GIVEN** a PDF damaged so that no page can be read after repair
- **WHEN** it is extracted
- **THEN** the report lists it with the cause `damaged file`

### Requirement: Extraction report
The system SHALL produce a report with the number of files by type, PDF pages, scanned pages, scanned pages recognised and not recognised, unsupported files and files with errors, and SHALL log it as one `info:` line at the end of extraction, plus one `warning:` line per file with an error and one per unsupported file, each naming the path.

#### Scenario: Report line
- **GIVEN** a data room with one two-page text PDF, one workbook and one CSV, and no errors
- **WHEN** the data room is extracted
- **THEN** the log has an `info:` line containing `files 3`, `pdf 1`, `xlsx 1`, `csv 1`, `pages 2`, `scanned 0` and `errors 0`

#### Scenario: Error line
- **GIVEN** a damaged `bad.pdf`
- **WHEN** the data room is extracted
- **THEN** the log has a `warning:` line containing `bad.pdf`
- **AND** the output contains no traceback
