"""The model client: cache, retries and key handling around a transport."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from esgcheck.documents import NO_KEY
from esgcheck.model.cache import DiskCache
from esgcheck.model.prompts import Prompt
from esgcheck.settings import Settings

_MAX_WAIT_SECONDS = 30.0


class RetryableError(Exception):
    """A temporary failure: rate limit, overload, server error or connection error."""


class KeyRejectedError(Exception):
    """The API key was refused (HTTP 401 or 403)."""


class ModelError(Exception):
    """Any other failure of a request; its text is safe to show."""


@dataclass(frozen=True)
class Request:
    model: str
    prompt: Prompt
    image_png: bytes
    max_tokens: int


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
            self.cached += 1
            return Answer(text, from_cache=True)
        request = Request(model, prompt, png, self._settings.model_max_tokens)
        result = self._ask(transport, request)
        if isinstance(result, Answer):
            self._cache.put(key, model, prompt.version, result.text)
        return result

    def _ask(self, transport: Transport, request: Request) -> ModelResult:
        attempts = self._settings.model_max_retries + 1
        last_cause = ""
        for attempt in range(1, attempts + 1):
            self.calls += 1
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
