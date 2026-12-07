# Design

## Context

See proposal.md. All model requests already go through one place, `ModelClient`, which counts requests and cache hits under a lock and retries temporary errors. `Transport.send` returns only text, so token numbers are lost in `AnthropicTransport`. Everything in this change is plain code: it is counting and arithmetic, which neither model should do.

## Goals / Non-Goals

**Goals:** one place that counts and limits every request; limits that hold under parallel requests and retries.

**Non-Goals:** see "Out of scope" in proposal.md.

## Decisions

### D1. The transport reports usage with the answer

`send` returns a `Reply(text, input_tokens, output_tokens)`, or a plain string when the usage is unknown. An answer cut off by the token limit is billed, so the error raised for it carries its token numbers too. A plain string keeps the existing test transports valid. Alternative: always return `Reply`, which changes every test transport for no gain.

### D2. One ledger in `ModelClient`

The client already owns the counters and their lock. Checking the limits and counting the request happen in one locked step before each attempt, so parallel threads cannot pass the request limit. Alternative: a wrapping transport; it would not see which results are unavailable because of a limit, and the retry loop would treat its refusal as a failed request.

### D3. Two limits

The request limit is exact and known before sending. The cost limit is the one a person thinks in, but a price is known only after the answer: the check uses what has been spent so far, so the run can end above the limit by the requests then in flight, at most `max_parallel_requests` of them. Alternative: reserve the worst possible price before sending; with `model_max_tokens` as the bound it would refuse requests that cost a fraction of that.

### D4. Prices by role, not by model name

Two price pairs, for the main model and the scan model. Changing a model ID means changing its prices; `.env.example` says so. Alternative: a price table by model ID in code, which puts numbers that change into code. The scan model's higher price for very long prompts is ignored: a page image is far below that size.

### D5. A refused request is an unavailable answer

Every stage already handles an unavailable answer: a fallback or a visible warning. A limit therefore needs no new path. **Constraint for the status stage:** evidence that was not examined because of a limit must never turn into `not met`; the client counts refused requests so that this stage can tell.

### D6. Defaults

500 requests and 5.00 USD are safety nets, not budgets. They are to be checked again once the evidence stages exist and the size of a full cold run is known: a default that cuts a normal run would be worse than none.

## Test seams

1. Settings loading: defaults, overrides, rejected values.
2. `AnthropicTransport.send` with a fake SDK: usage of a normal and of a cut-off answer.
3. `ModelClient` with a scripted transport: totals, prices, both limits, parallel requests.
4. `main` with an injected transport: the `spend:` lines and the exit code.

## Risks / Trade-offs

- A request that times out may still be billed, and its usage is unknown → it is counted as a request with no tokens; the console remains the exact figure.
- The price is an estimate from the settings → the log says "about".
- Prices change → they are settings, with a note in `.env.example`.
- A limit that cuts a run leaves partial results → one warning, the cause on each unavailable item, the `refused` number in the `spend:` line, and D5 for statuses.
