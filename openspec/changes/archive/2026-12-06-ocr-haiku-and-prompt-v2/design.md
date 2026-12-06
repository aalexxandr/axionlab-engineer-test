## Decisions

- One setting per task: `ocr_model_id` for scans, `model_id` for the later text stages. The model client uses only `ocr_model_id`, because it only transcribes images.
- Prompt versions are immutable files. The rotated-page rule is a new file `ocr_page_v2.md` (rule 8; the data-is-not-instructions rule becomes 9). The cache key contains model and prompt text, so nothing stale is reused.
- Evidence: the comparison script is kept in the local `.agent-reports/ocr-compare/` (not in the repository). Results: 0 missing and 0 extra numbers on 66 synthetic numbers for both models; identical numbers on the 10 real scans; 5 of 5 clean runs of Haiku with v2 on an upside-down and on a 90-degree page, Sonnet 3 of 5 on the upside-down page.

## Risks

- The sample is small. The second OCR reader (change `stage-1b-scan-cross-check`) stays the independent check of numbers.
- The Haiku price used for the estimate is a lower bound from the documentation.
