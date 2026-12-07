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
from esgcheck.model.cache import DiskCache
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Settings

_MAX_WAIT_SECONDS = 30.0

_Item = TypeVar("_Item")
_Result = TypeVar("_Result")


class RetryableError(Exception):
    """A temporary failure: rate limit, overload, server error or connection error."""


class KeyRejectedError(Exception):
    """The API key was refused (HTTP 401 or 403)."""


class ModelError(Exception):
    """Any other failure of a request; its text is safe to show."""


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


class Transport(Protocol):
    def send(self, request: Request) -> str:
        """Send one request and return the text of the answer; raise one of the errors above."""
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
        self._lock = threading.Lock()  # guards the counters and the rejected-key switch
        self._key_rejected = False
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
        result = self._ask(transport, request)
        if isinstance(result, Answer):
            self._cache.put(key, model, prompt.version, result.text)
        return result

    def _count_call(self) -> None:
        with self._lock:
            self.calls += 1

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
            self._count_call()
            self._logger.info(
                "model request: model %s, prompt %s, attempt %d of %d",
                request.model,
                request.prompt.version,
                attempt,
                attempts,
            )
            try:
                text = transport.send(request)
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
                return Unavailable(str(error))
            except Exception as error:  # a transport must never stop the run
                return Unavailable(f"unexpected error ({type(error).__name__})")
            if not isinstance(text, str) or not text.strip():
                return Unavailable("the model gave an empty answer")
            return Answer(text, from_cache=False)
        return Unavailable(f"the model did not answer after {attempts} attempts ({last_cause})")
