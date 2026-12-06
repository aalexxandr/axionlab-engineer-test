## Why

A live comparison of Claude Sonnet 5.5 and Claude Haiku 5.5 on scan transcription (20 pages: 10 synthetic with known text, 10 real scans) showed no difference in the numbers read, a cost about 20 times lower for Haiku, and one defect of the first prompt: on an upside-down page Sonnet added comments and repeated lines in 2 of 5 runs even with the fixed prompt. The owner decided that scan transcription uses Haiku by default.

## What Changes

- New setting `ESGCHECK_OCR_MODEL_ID` (default `claude-haiku-5-5`) used only for scan transcription; `ESGCHECK_MODEL_ID` stays for the later text stages.
- New prompt `ocr_page_v2` (adds the rule for rotated pages: read in the upright orientation, write the text once, no comment) and it becomes the default OCR prompt version. `ocr_page_v1` stays in the repository so that old cache entries and logs keep their meaning.

## Capabilities

### Modified Capabilities
- `runtime-settings`: defaults for the OCR model and the OCR prompt version.
- `model-calls`: a scan request uses the OCR model from the settings.

## Impact

`esgcheck/settings.py`, `esgcheck/model/client.py`, `esgcheck/prompts/ocr_page_v2.md`, `.env.example`, README, tests. Cached answers of the old model and prompt are not reused (the cache key contains both).
