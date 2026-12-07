"""The Jev client: yes/no questions over the text of a document, with cache and retries.

It mirrors the model client. Whatever goes wrong, a document is "not checked", never "no".
"""

import json
import logging
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from esgcheck.documents import Document, addressed_units
from esgcheck.model.budget import Budget
from esgcheck.model.cache import DiskCache
from esgcheck.model.client import (
    KeyRejectedError,
    ModelError,
    RetryableError,
    Unavailable,
    retry_wait,
)
from esgcheck.model.spend import Spend
from esgcheck.settings import Settings

LABEL = "jev"  # the name of its requests in the spend report and in the cache
NO_JEV_KEY = "no TypeSafe API key"
KEY_UNUSABLE = "the TypeSafe API key cannot be used"
KEY_REJECTED = "the TypeSafe API key was rejected"


@dataclass(frozen=True)
class JevRequest:
    model: str
    state: str  # the text of a document, or of a part of it
    questions: Mapping[str, str]  # yes/no questions by name


@dataclass(frozen=True)
class JevReply:
    probabilities: Mapping[str, float]  # of "yes", by question name
    input_tokens: int = 0
    output_tokens: int = 0


class JevTransport(Protocol):
    def send(self, request: JevRequest) -> JevReply:
        """Send one request; raise one of the errors of the model client."""
        ...


@dataclass(frozen=True)
class JevAnswer:
    """The probability of "yes" for each question asked about a document."""

    probabilities: Mapping[str, float]


def _probability(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if 0.0 <= value <= 1.0 else None  # NaN fails the comparison


def _states(document: Document, limit: int) -> list[str]:
    """The text of the document, split between pages or rows into parts within `limit`.

    A page or row longer than the limit is a part of its own: it is never cut.
    """
    states: list[list[str]] = []
    length = 0
    for line in addressed_units(document):
        if states and length + 1 + len(line) <= limit:
            states[-1].append(line)
            length += 1 + len(line)
        else:
            states.append([line])
            length = len(line)
    return ["\n".join(lines) for lines in states]


def _batches(questions: Sequence[str], room: int) -> Iterator[list[str]]:
    """The questions in groups of at most `room` characters, one question at least."""
    batch: list[str] = []
    length = 0
    for question in questions:
        if batch and length + len(question) > room:
            yield batch
            batch, length = [], 0
        batch.append(question)
        length += len(question)
    if batch:
        yield batch


class JevClient:
    def __init__(
        self,
        settings: Settings,
        transport: JevTransport | None,
        cache: DiskCache,
        logger: logging.Logger,
        sleep: Callable[[float], None] = time.sleep,
        budget: Budget | None = None,  # shared with the other clients of a run
        without_transport: str = NO_JEV_KEY,  # why nothing is asked when there is none
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._cache = cache
        self._logger = logger
        self._sleep = sleep
        self._budget = budget or Budget(settings, logger)
        self._lock = threading.Lock()  # guards the counters and the rejected-key switch
        self._key_rejected = False
        self._without_transport = without_transport
        self.calls = 0
        self.cached = 0  # answers taken from the cache, one for each question and part

    @property
    def has_key(self) -> bool:
        return self._transport is not None

    def ask(self, document: Document, questions: Sequence[str]) -> JevAnswer | Unavailable:
        """The probability of "yes" for each question, from the cache or from Jev; never raises.

        Over a document of several parts it is that of the part most likely to say yes.
        """
        transport = self._transport
        if transport is None:
            return Unavailable(self._without_transport)
        # A part must also leave room for the longest question in one request.
        longest = max((len(question) for question in questions), default=0)
        limit = min(
            self._settings.jev_max_state_chars, self._settings.jev_max_request_chars - longest
        )
        states = _states(document, limit)
        if not states:
            return Unavailable("the document has no text")
        highest = dict.fromkeys(questions, 0.0)
        for state in states:
            known = self._cached(state, list(highest))
            missing = [question for question in highest if question not in known]
            for batch in _batches(missing, self._settings.jev_max_request_chars - len(state)):
                answered = self._send(transport, state, batch)
                if isinstance(answered, Unavailable):
                    return answered
                known.update(answered)
            for question, probability in known.items():
                highest[question] = max(highest[question], probability)
        return JevAnswer(highest)

    def _key(self, state: str, question: str) -> str:
        """One cache entry for each question, so that a new question does not pay for the old."""
        return self._cache.key(
            self._settings.jev_version,
            LABEL,
            "",
            state.encode("utf-8", "replace"),
            question.encode("utf-8", "replace"),
        )

    def _cached(self, state: str, questions: Sequence[str]) -> dict[str, float]:
        known: dict[str, float] = {}
        for question in questions:
            text = self._cache.get(self._key(state, question))
            if text is None:
                continue
            try:
                probability = _probability(json.loads(text))
            except (ValueError, RecursionError):
                continue
            if probability is not None:
                known[question] = probability
                with self._lock:
                    self.cached += 1
        return known

    def _send(
        self, transport: JevTransport, state: str, questions: Sequence[str]
    ) -> dict[str, float] | Unavailable:
        """One request with its retries; its answers are checked and kept."""
        if self._key_rejected:
            return Unavailable(KEY_REJECTED)
        named = {f"q{number}": question for number, question in enumerate(questions, start=1)}
        request = JevRequest(self._settings.jev_version, state, named)
        reply = self._reply(transport, request)
        if isinstance(reply, Unavailable):
            return reply
        answers: dict[str, float] = {}
        for name, question in named.items():
            probability = _probability(reply.probabilities.get(name))
            if probability is None:
                self._logger.warning("a Jev answer did not give a probability for each question")
                return Unavailable("Jev gave an unusable answer")
            answers[question] = probability
        for question, probability in answers.items():
            key = self._key(state, question)
            self._cache.put(key, request.model, LABEL, json.dumps(probability))
        return answers

    def _reply(self, transport: JevTransport, request: JevRequest) -> JevReply | Unavailable:
        attempts = self._settings.model_max_retries + 1
        last_cause = ""
        for attempt in range(1, attempts + 1):
            reached = self._budget.admit(LABEL)
            if reached is not None:
                return Unavailable(reached)
            with self._lock:
                self.calls += 1
            self._logger.info("Jev request: %s, attempt %d of %d", request.model, attempt, attempts)
            try:
                reply = transport.send(request)
            except KeyRejectedError:
                with self._lock:
                    first, self._key_rejected = not self._key_rejected, True
                if first:
                    self._logger.warning("%s: no more Jev requests are sent", KEY_REJECTED)
                return Unavailable(KEY_REJECTED)
            except RetryableError as error:
                last_cause = str(error)
                self._logger.warning("Jev request failed: %s", error)
                if attempt < attempts:
                    self._sleep(retry_wait(attempt))
                continue
            except ModelError as error:
                self._logger.warning("Jev request failed: %s", error)
                return Unavailable(str(error))
            except Exception as error:  # a transport must never stop the run
                return Unavailable(f"unexpected error ({type(error).__name__})")
            self._record(reply)
            return reply
        return Unavailable(f"Jev did not answer after {attempts} attempts ({last_cause})")

    def _record(self, reply: JevReply) -> None:
        cost = reply.input_tokens * self._settings.jev_input_usd_per_mtok / 1_000_000
        self._budget.record(LABEL, Spend(0, reply.input_tokens, reply.output_tokens, cost))
