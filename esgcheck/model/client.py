"""The model client: cache, retries and key handling around a transport."""

import json
import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Protocol, TypeVar

from esgcheck.documents import NO_KEY
from esgcheck.model.budget import Budget
from esgcheck.model.cache import DiskCache
from esgcheck.model.prompts import Prompt
from esgcheck.model.spend import Spend, price
from esgcheck.settings import Settings

_MAX_WAIT_SECONDS = 30.0

_Item = TypeVar("_Item")
_Result = TypeVar("_Result")


def retry_wait(attempt: int) -> float:
    """The seconds to wait after the failed attempt of this number, before the next one."""
    return min(2.0 ** (attempt - 1), _MAX_WAIT_SECONDS)


def failed_with(status: int) -> str:
    """The message of a request that failed with this HTTP status."""
    return f"request failed (HTTP {status})"


BAD_REQUEST = failed_with(400)  # also what the API answers to a schema it refuses


class RetryableError(Exception):
    """A temporary failure: rate limit, overload, server error or connection error."""


class KeyRejectedError(Exception):
    """The API key was refused (HTTP 401 or 403)."""


class ModelError(Exception):
    """Any other failure of a request; its text is safe to show.

    The token numbers are those of an answer that was billed and is thrown away.
    """

    def __init__(
        self,
        message: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_write_tokens: int = 0,
        cache_read_tokens: int = 0,
    ) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_write_tokens = cache_write_tokens
        self.cache_read_tokens = cache_read_tokens


@dataclass(frozen=True)
class LongAnswer:
    """The limits of a request whose answer may be long; such a request is streamed."""

    max_tokens: int
    timeout_seconds: int
    effort: str
    limit_variable: str  # the setting to raise when an answer is cut off

    @classmethod
    def for_evidence(cls, settings: Settings) -> "LongAnswer":
        return cls(
            settings.evidence_max_tokens,
            settings.evidence_timeout_seconds,
            settings.evidence_effort,
            "ESGCHECK_EVIDENCE_MAX_TOKENS",
        )


@dataclass(frozen=True)
class Request:
    """One request: an image (scan transcription) or a text with an answer schema."""

    model: str
    prompt: Prompt
    image_png: bytes | None
    max_tokens: int
    input_text: str = ""
    schema: Mapping[str, object] | None = None
    follow_up: tuple[str, str] | None = None  # (the earlier answer, the problems found in it)
    structured: bool = True  # False: the schema goes with the prompt, not as structured output
    shared: str = ""  # a long first part that other requests repeat; for the prompt cache
    long: LongAnswer | None = None


@dataclass(frozen=True)
class Reply:
    """The text of an answer and the tokens it was billed for."""

    text: str
    input_tokens: int  # without those written to or read from the prompt cache
    output_tokens: int
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0


class Transport(Protocol):
    def send(self, request: Request) -> str | Reply:
        """Send one request and return the answer; raise one of the errors above.

        A plain text is an answer whose token numbers are unknown.
        """
        ...


@dataclass(frozen=True)
class Answer:
    text: str
    from_cache: bool


@dataclass(frozen=True)
class Unavailable:
    """The model gave no usable answer; `reason` is a short text for the report."""

    reason: str


ModelResult = Answer | Unavailable


@dataclass(frozen=True)
class JsonAnswer:
    """A parsed JSON answer that passed the caller's check."""

    value: object
    from_cache: bool


JsonResult = JsonAnswer | Unavailable
JsonCheck = Callable[[object], Sequence[str]]


def _parse_checked(text: str, check: JsonCheck) -> tuple[object, Sequence[str]]:
    """The parsed value of an answer and the problems the check found (none when it is fine)."""
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        return None, ["the answer is not valid JSON"]
    try:
        return value, check(value)
    except Exception as error:  # a bug in a check must not stop the run
        return value, [f"the check itself failed ({type(error).__name__})"]


class ModelClient:
    def __init__(
        self,
        settings: Settings,
        transport: Transport | None,
        cache: DiskCache,
        logger: logging.Logger,
        sleep: Callable[[float], None] = time.sleep,
        budget: Budget | None = None,  # shared with the other clients of a run
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._cache = cache
        self._logger = logger
        self._sleep = sleep
        self._budget = budget or Budget(settings, logger)
        self._lock = threading.Lock()  # guards the counters and the rejected-key switch
        self._key_rejected = False
        self._refused_schemas: set[str] = set()  # sent as text for the rest of the run
        self.calls = 0
        self.cached = 0

    def transcribe_image(self, png: bytes, prompt: Prompt) -> ModelResult:
        """The text of a page image, from the cache or from the model; never raises."""
        transport = self._transport
        if transport is None:  # there is no transport exactly when there is no key
            return Unavailable(NO_KEY)
        if self._key_rejected:
            return Unavailable("the Anthropic API key was rejected")
        model = self._settings.ocr_model_id
        key = self._cache.key(model, prompt.version, prompt.text, png)
        text = self._cache.get(key)
        if text is not None:
            self._count_cached()
            return Answer(text, from_cache=True)
        request = Request(model, prompt, png, self._settings.model_max_tokens)
        result, _ = self._ask(transport, request)
        if isinstance(result, Answer):
            self._cache.put(key, model, prompt.version, result.text)
        return result

    @property
    def has_key(self) -> bool:
        return self._transport is not None

    @property
    def spend(self) -> Spend:
        """What the requests of the run have cost so far."""
        return self._budget.total()

    @property
    def refused(self) -> int:
        """Requests of the run not sent because of a limit."""
        return self._budget.refused

    def spend_by_prompt(self) -> dict[str, Spend]:
        return self._budget.by_prompt()

    def _admit(self, request: Request) -> str | None:
        """Count the request as sent, or give the limit that forbids sending it."""
        reached = self._budget.admit(request.prompt.version)
        if reached is None:
            with self._lock:
                self.calls += 1
        return reached

    def _record(self, request: Request, billed: Reply | ModelError) -> bool:
        """Count the tokens of one billed answer and log what it cost; False when it had none."""
        cache = billed.cache_write_tokens, billed.cache_read_tokens
        if not any((billed.input_tokens, billed.output_tokens, *cache)):
            return False
        spend = Spend(0, billed.input_tokens, billed.output_tokens, 0.0, *cache)
        cost = price(self._settings, spend, scan=request.image_png is not None)
        spend = replace(spend, cost_usd=cost)
        self._budget.record(request.prompt.version, spend)
        self._logger.info(
            "model answer: prompt %s, %s, about $%.4f",
            request.prompt.version,
            spend.tokens(),
            cost,
        )
        return True

    def _count_cached(self) -> None:
        with self._lock:
            self.cached += 1

    def map_parallel(
        self, function: Callable[[_Item], _Result], items: Sequence[_Item]
    ) -> list[_Result]:
        """`function` over `items` in threads, at most `max_parallel_requests` at once.

        The results are in the order of `items`, whatever order the requests finish in.
        """
        if not items:
            return []
        workers = min(self._settings.max_parallel_requests, len(items))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(function, items))

    def ask_json(
        self,
        prompt: Prompt,
        text: str,
        schema: Mapping[str, object],
        check: JsonCheck,
        *,
        structured: bool = True,
        shared: str = "",
        long: LongAnswer | None = None,
    ) -> JsonResult:
        """A JSON answer of the main model that passed `check`; never raises.

        `structured=False` is for a schema the API refuses as structured output: it is sent as
        text, and only `check` holds the answer to it. `shared` is the long part that comes
        before `text` and is the same in other requests. `long` is for an answer that may be
        long; it replaces the general answer limit and timeout.
        """
        request = self._text_request(prompt, text, schema, structured, shared, long)
        return self._json(request, check)[0]

    def ask_json_shared(
        self,
        prompt: Prompt,
        shared: str,
        items: Sequence[tuple[str, JsonCheck]],
        schema: Mapping[str, object],
        *,
        structured: bool = True,
        long: LongAnswer | None = None,
    ) -> list[JsonResult]:
        """`ask_json` for several texts after one shared part, in the order of `items`.

        The provider's prompt cache can be read only once a first request has written it. So
        the requests go one at a time until one of them is answered, and then together.
        """

        def ask(item: tuple[str, JsonCheck]) -> tuple[JsonResult, bool]:
            text, check = item
            request = self._text_request(prompt, text, schema, structured, shared, long)
            return self._json(request, check)

        described = json.dumps(schema, sort_keys=True)
        structured = structured and described not in self._refused_schemas
        results: list[JsonResult] = []
        for item in items:
            result, answered = ask(item)
            if structured and result == Unavailable(BAD_REQUEST):
                structured = False  # the API may have refused the schema: try it as text
                result, answered = ask(item)
                if answered:
                    with self._lock:
                        self._refused_schemas.add(described)
                    self._logger.warning("the answer schema was refused and is sent as text")
                else:
                    structured = True
            results.append(result)
            if answered:
                break
        rest = self.map_parallel(ask, items[len(results) :])
        return results + [result for result, _ in rest]

    def _text_request(
        self,
        prompt: Prompt,
        text: str,
        schema: Mapping[str, object],
        structured: bool,
        shared: str,
        long: LongAnswer | None,
    ) -> Request:
        return Request(
            self._settings.model_id,
            prompt,
            None,
            long.max_tokens if long else self._settings.model_max_tokens,
            text,
            schema,
            structured=structured,
            shared=shared,
            long=long,
        )

    def _json(self, request: Request, check: JsonCheck) -> tuple[JsonResult, bool]:
        """The result of one text request, and whether the model answered it just now."""
        transport = self._transport
        if transport is None:
            return Unavailable(NO_KEY), False
        if self._key_rejected:
            return Unavailable("the Anthropic API key was rejected"), False
        schema = json.dumps(request.schema, sort_keys=True, ensure_ascii=False)
        key = self._cache.key(
            request.model,
            request.prompt.version,
            request.prompt.text,
            request.input_text.encode("utf-8", "replace"),
            schema.encode("utf-8"),
            shared=request.shared.encode("utf-8", "replace"),
        )
        cached = self._cache.get(key)
        if cached is not None:
            value, problems = _parse_checked(cached, check)
            if not problems:
                self._count_cached()
                return JsonAnswer(value, from_cache=True), False
        answered = False
        for _attempt in range(2):
            result, billed = self._ask(transport, request)
            answered = answered or billed
            if isinstance(result, Unavailable):
                return result, answered
            value, problems = _parse_checked(result.text, check)
            if not problems:
                self._cache.put(key, request.model, request.prompt.version, result.text)
                return JsonAnswer(value, from_cache=False), answered
            request = replace(request, follow_up=(result.text, "; ".join(problems)))
        return Unavailable("the model answer did not pass the check"), answered

    def _ask(self, transport: Transport, request: Request) -> tuple[ModelResult, bool]:
        """The answer to one request with its retries, and whether the provider answered it."""
        attempts = self._settings.model_max_retries + 1
        last_cause = ""
        for attempt in range(1, attempts + 1):
            reached = self._admit(request)
            if reached is not None:
                return Unavailable(reached), False
            self._logger.info(
                "model request: model %s, prompt %s, attempt %d of %d",
                request.model,
                request.prompt.version,
                attempt,
                attempts,
            )
            try:
                reply = transport.send(request)
            except KeyRejectedError:
                with self._lock:
                    self._key_rejected = True
                return Unavailable("the Anthropic API key was rejected"), False
            except RetryableError as error:
                last_cause = str(error)
                self._logger.warning("model request failed: %s", error)
                if attempt < attempts:
                    self._sleep(retry_wait(attempt))
                continue
            except ModelError as error:
                return Unavailable(str(error)), self._record(request, error)
            except Exception as error:  # a transport must never stop the run
                return Unavailable(f"unexpected error ({type(error).__name__})"), False
            if isinstance(reply, Reply):
                self._record(request, reply)
                text = reply.text
            else:
                text = reply
            if not isinstance(text, str) or not text.strip():
                return Unavailable("the model gave an empty answer"), True
            return Answer(text, from_cache=False), True
        failed = f"the model did not answer after {attempts} attempts ({last_cause})"
        return Unavailable(failed), False
