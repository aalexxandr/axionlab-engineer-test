"""The model client: cache, retries and key handling around a transport."""

import json
import logging
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Protocol, TypeVar

from esgcheck.documents import COST_LIMIT, NO_KEY, REQUEST_LIMIT
from esgcheck.model.cache import DiskCache
from esgcheck.model.prompts import Prompt
from esgcheck.model.spend import Spend, price
from esgcheck.settings import Settings

_MAX_WAIT_SECONDS = 30.0

_Item = TypeVar("_Item")
_Result = TypeVar("_Result")


class RetryableError(Exception):
    """A temporary failure: rate limit, overload, server error or connection error."""


class KeyRejectedError(Exception):
    """The API key was refused (HTTP 401 or 403)."""


class ModelError(Exception):
    """Any other failure of a request; its text is safe to show.

    The token numbers are those of an answer that was billed and is thrown away.
    """

    def __init__(self, message: str, input_tokens: int = 0, output_tokens: int = 0) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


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


@dataclass(frozen=True)
class Reply:
    """The text of an answer and the tokens it was billed for."""

    text: str
    input_tokens: int
    output_tokens: int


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
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._cache = cache
        self._logger = logger
        self._sleep = sleep
        self._lock = threading.Lock()  # guards the counters, the spend and the rejected-key switch
        self._spend: dict[str, Spend] = {}  # by prompt version
        self._key_rejected = False
        self.calls = 0
        self.cached = 0
        self.refused = 0  # requests not sent because of a limit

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
        result = self._ask(transport, request)
        if isinstance(result, Answer):
            self._cache.put(key, model, prompt.version, result.text)
        return result

    @property
    def spend(self) -> Spend:
        """What the requests of this client have cost so far."""
        return sum(self.spend_by_prompt().values(), Spend())

    def spend_by_prompt(self) -> dict[str, Spend]:
        with self._lock:
            return dict(self._spend)

    def _reached_limit(self) -> str | None:
        """The limit that forbids another request; the caller holds the lock.

        The cost is that of the answers received, so requests still open can end above it.
        """
        if self.calls >= self._settings.max_model_requests:
            return REQUEST_LIMIT
        spent = sum(spend.cost_usd for spend in self._spend.values())
        if spent >= self._settings.max_run_cost_usd:
            return COST_LIMIT
        return None

    def _admit(self, request: Request) -> str | None:
        """Count the request as sent, or give the limit that forbids sending it.

        Checking and counting are one step under the lock, so that parallel requests cannot
        pass the limit together.
        """
        with self._lock:
            reached = self._reached_limit()
            if reached is None:
                self.calls += 1
                self._add(request, Spend(requests=1))
                return None
            self.refused += 1
            first = self.refused == 1
        if first:
            self._logger.warning("%s: no more model requests are sent", reached)
        return reached

    def _add(self, request: Request, spend: Spend) -> None:
        """Add to the spend of the request's prompt; the caller holds the lock."""
        version = request.prompt.version
        self._spend[version] = self._spend.get(version, Spend()) + spend

    def _record(self, request: Request, input_tokens: int, output_tokens: int) -> None:
        """Count the tokens of one billed answer and log what it cost."""
        if not input_tokens and not output_tokens:
            return
        scan = request.image_png is not None
        cost = price(self._settings, input_tokens, output_tokens, scan=scan)
        with self._lock:
            self._add(request, Spend(0, input_tokens, output_tokens, cost))
        self._logger.info(
            "model answer: prompt %s, input tokens %d, output tokens %d, about $%.4f",
            request.prompt.version,
            input_tokens,
            output_tokens,
            cost,
        )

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
    ) -> JsonResult:
        """A JSON answer of the main model that passed `check`; never raises.

        `structured=False` is for a schema the API refuses as structured output: it is sent as
        text, and only `check` holds the answer to it.
        """
        transport = self._transport
        if transport is None:
            return Unavailable(NO_KEY)
        if self._key_rejected:
            return Unavailable("the Anthropic API key was rejected")
        model = self._settings.model_id
        key = self._cache.key(
            model,
            prompt.version,
            prompt.text,
            text.encode("utf-8", "replace"),
            json.dumps(schema, sort_keys=True, ensure_ascii=False).encode("utf-8"),
        )
        cached = self._cache.get(key)
        if cached is not None:
            value, problems = _parse_checked(cached, check)
            if not problems:
                self._count_cached()
                return JsonAnswer(value, from_cache=True)
        request = Request(
            model,
            prompt,
            None,
            self._settings.model_max_tokens,
            text,
            schema,
            structured=structured,
        )
        for _attempt in range(2):
            result = self._ask(transport, request)
            if isinstance(result, Unavailable):
                return result
            value, problems = _parse_checked(result.text, check)
            if not problems:
                self._cache.put(key, model, prompt.version, result.text)
                return JsonAnswer(value, from_cache=False)
            request = replace(request, follow_up=(result.text, "; ".join(problems)))
        return Unavailable("the model answer did not pass the check")

    def _ask(self, transport: Transport, request: Request) -> ModelResult:
        attempts = self._settings.model_max_retries + 1
        last_cause = ""
        for attempt in range(1, attempts + 1):
            reached = self._admit(request)
            if reached is not None:
                return Unavailable(reached)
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
                return Unavailable("the Anthropic API key was rejected")
            except RetryableError as error:
                last_cause = str(error)
                self._logger.warning("model request failed: %s", error)
                if attempt < attempts:
                    self._sleep(min(2.0 ** (attempt - 1), _MAX_WAIT_SECONDS))
                continue
            except ModelError as error:
                self._record(request, error.input_tokens, error.output_tokens)
                return Unavailable(str(error))
            except Exception as error:  # a transport must never stop the run
                return Unavailable(f"unexpected error ({type(error).__name__})")
            if isinstance(reply, Reply):
                self._record(request, reply.input_tokens, reply.output_tokens)
                text = reply.text
            else:
                text = reply
            if not isinstance(text, str) or not text.strip():
                return Unavailable("the model gave an empty answer")
            return Answer(text, from_cache=False)
        return Unavailable(f"the model did not answer after {attempts} attempts ({last_cause})")
