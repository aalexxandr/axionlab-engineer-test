# Proposal

## Why

Model requests cost money, and the program neither says what a run cost nor stops spending: a run counts the requests it sends, but not their tokens, and has no limit. During development this used up an API balance, and the stages still to be built will send many more requests.

## What Changes

- Each answer of the model is counted with its input and output tokens, also an answer that was cut off and is therefore thrown away. The log gets one line per answer with its tokens and estimated price.
- At the end of a run the log says how many requests were sent, how many tokens they used and about how many US dollars that is, in total and per prompt.
- Two limits per run, both settings: the most requests to send and the most dollars to spend. Retries count. Once a limit is reached no further request is sent; answers already in the cache are still used; the run goes on and ends normally with one warning.
- A limit of `0` sends nothing, which gives a free check run over cached answers.
- Prices per million tokens are settings, for the main model and for the scan model.

Defaults: 500 requests and 5.00 USD per run. They are safety nets against a runaway run, well above a cold run of the stages built so far; a developer sets lower values in `.env`.

Done when: after any run the log states the requests, the tokens and the estimated cost; and with a limit set, no request beyond it is sent.

Out of scope:

- Choosing how much the model "thinks" before it answers. It can lower the price, but it changes answer quality, which has to be measured first.
- Keeping rejected answers, or caching them, so that a later run does not pay for them again.
- Jev requests (none are sent yet); the stage that adds them has to count them in the same place.
- Limits across several runs or per month: the Anthropic console has a spend limit for that.
- Prompt caching and batch requests.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-calls`: usage of every answer is counted and priced; a request limit and a cost limit stop further requests.
- `cli-entrypoint`: a run reports its spend and ends normally when a limit stops it.
- `runtime-settings`: defaults and validation of the two limits and the four prices.

## Impact

- `esgcheck/model/` (transport and client), `esgcheck/settings.py`, `esgcheck/cli.py`.
- `.env.example`, `README.md`, and the spending section of `CLAUDE.md`.
- No new dependency. The cache and its keys do not change, so nothing already paid for is requested again.
