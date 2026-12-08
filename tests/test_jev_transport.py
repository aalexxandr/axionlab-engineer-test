"""The live Jev transport over a stub of the SDK client: what it passes on and how it maps
failures. No request leaves the process.
"""

from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
from typesafe_sdk import (
    Noul,
    RetryPolicy,
    TypeSafeAPIConnectionError,
    TypeSafeAPIError,
    TypeSafeAPIResponseValidationError,
    TypeSafeAPITimeoutError,
    TypeSafeError,
)

from esgcheck.jev.client import JevReply, JevRequest
from esgcheck.jev.typesafe_transport import TypeSafeTransport
from esgcheck.model.client import KeyRejectedError, ModelError, RetryableError
from esgcheck.settings import Secret

REQUEST = JevRequest("jev-1.14.0", "[row 1] Water reused;310;m3", {"q1": "Is water reused?"})


@dataclass
class Noulled:
    noul: float


@dataclass
class Usage:
    input_tokens: int | None = 120
    output_tokens: int | None = None


@dataclass
class Result:
    nouls: dict[str, Noulled]
    usage: Usage = field(default_factory=Usage)


@dataclass
class StubSdk:
    outcome: Any
    calls: list[dict[str, Any]] = field(default_factory=list)

    def system_one(self, **arguments: Any) -> Any:
        self.calls.append(arguments)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def test_the_questions_go_as_yes_no_questions_without_the_sdk_retries() -> None:
    sdk = StubSdk(Result({"q1": Noulled(0.75)}))

    reply = TypeSafeTransport(sdk).send(REQUEST)

    [call] = sdk.calls
    assert call["state"] == REQUEST.state and call["model"] == "jev-1.14.0"
    assert call["questions"] == {"q1": Noul(instructions="Is water reused?")}
    assert isinstance(call["retry"], RetryPolicy) and call["retry"].max_retries == 0
    assert reply == JevReply({"q1": 0.75}, 120, 0)


def status(code: int) -> Exception:
    return TypeSafeAPIError(code, {"message": "echo of the request"}, httpx2.Headers())


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (status(401), KeyRejectedError),
        (status(403), KeyRejectedError),
        (status(408), RetryableError),
        (status(429), RetryableError),
        (status(500), RetryableError),
        (status(529), RetryableError),
        (TypeSafeAPIConnectionError("no route"), RetryableError),
        (TypeSafeAPITimeoutError(5.0), RetryableError),
        (status(400), ModelError),
        (status(422), ModelError),
        (
            TypeSafeAPIResponseValidationError(200, "echo", httpx2.Headers(), "answers.q1"),
            ModelError,
        ),
        (TypeSafeError("echo of the request"), ModelError),
    ],
)
def test_failures_are_mapped_without_the_text_of_the_server(
    raised: Exception, expected: type[Exception]
) -> None:
    with pytest.raises(expected) as caught:
        TypeSafeTransport(StubSdk(raised)).send(REQUEST)

    assert "echo" not in str(caught.value)


def test_the_live_client_gets_the_key_the_timeout_and_no_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "esgcheck.jev.typesafe_transport.TypeSafeClient", lambda **kwargs: built.append(kwargs)
    )

    TypeSafeTransport.live(Secret("ts-invented"), 45)

    [arguments] = built
    assert arguments["api_key"] == "ts-invented" and arguments["timeout"] == 45.0
    assert arguments["retry"].max_retries == 0
