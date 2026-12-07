# Tasks

## 1. Settings

- [x] 1.1 The two limits and four prices with their defaults and overrides; verify with settings tests that start failing.
- [x] 1.2 Reject values that are not finite numbers of zero or more, and a request limit that is not whole; verify each bad value names its variable.
- [x] 1.3 Add the six variables to `.env.example`, with a note that a changed model ID needs changed prices; verify `tests/test_env_example.py` passes.

## 2. Counting and limits in the model layer

- [x] 2.1 The transport returns the token numbers of an answer, also of a cut-off one; verify with a fake SDK.
- [x] 2.2 The client adds up tokens and prices per prompt and logs one line per answer; verify the price scenarios, the cached answer and the failed request with literal values.
- [x] 2.3 The request limit, checked and counted in one locked step, with one warning; verify the limit, retry, zero and parallel scenarios.
- [x] 2.4 The cost limit with its warning; verify the two cost scenarios.

## 3. The run report and documentation

- [x] 3.1 The `spend:` lines of a run, in total and per prompt; verify with `main` and an injected transport, with and without a key.
- [x] 3.2 A run stopped by a limit writes its CSV and ends with exit code 0; verify the scenario with an empty cache.
- [x] 3.3 Describe the lines, the limits and the free check run (`0`) in `README.md`, and replace the sentence in the spending section of `CLAUDE.md` that says no limit exists; verify the README example command settings against `.env.example`.
- [x] 3.4 Live check, at most 3 requests over an invented data room with `ESGCHECK_MAX_MODEL_REQUESTS=3`: the log shows real token numbers, a plausible price and no fourth request. Record the requests and the cost.
  - Done 2026-12-07: 3 requests (1 scan, 2 cards), estimated $0.0146, 2 refused; the logged prices match a hand calculation from the token numbers. A second run with the request limit 0 sent nothing and used the 3 cached answers.

## Workflow follow-up

- After every group has passed review and manual testing, run `openspec-archive-change`.
- Merge into `main` only with the owner's approval.
