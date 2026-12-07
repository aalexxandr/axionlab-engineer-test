"""The live transport: one request through the official TypeSafe SDK, its retries off."""

from typing import Any

from typesafe_sdk import (
    Noul,
    RetryPolicy,
    TypeSafeAPIConnectionError,
    TypeSafeAPIError,
    TypeSafeAPIResponseValidationError,
    TypeSafeClient,
    TypeSafeError,
)

from esgcheck.jev.client import JevReply, JevRequest
from esgcheck.model.client import KeyRejectedError, ModelError, RetryableError, failed_with
from esgcheck.settings import Secret

_REJECTED = (401, 403)
_RETRYABLE = (408, 429)


class TypeSafeTransport:
    """Errors are mapped without their text: it can repeat the request or the key."""

    def __init__(self, sdk: Any) -> None:
        self._sdk = sdk

    @classmethod
    def live(cls, key: Secret, timeout_seconds: int) -> "TypeSafeTransport":
        sdk = TypeSafeClient(
            api_key=key.value,
            retry=RetryPolicy(max_retries=0),  # the client of this package retries
            timeout=float(timeout_seconds),
        )
        return cls(sdk)

    def send(self, request: JevRequest) -> JevReply:
        questions = {name: Noul(instructions=text) for name, text in request.questions.items()}
        try:
            result = self._sdk.system_one(
                state=request.state,
                questions=questions,
                model=request.model,
                retry=RetryPolicy(max_retries=0),
            )
        except TypeSafeAPIResponseValidationError:
            raise ModelError("the answer could not be read") from None
        except TypeSafeAPIError as error:
            status = error.status
            if status in _REJECTED:
                raise KeyRejectedError(f"HTTP {status}") from None
            if status in _RETRYABLE or status >= 500:
                raise RetryableError(f"HTTP {status}") from None
            raise ModelError(failed_with(status)) from None
        except TypeSafeAPIConnectionError as error:  # also the timeout
            raise RetryableError(f"connection failed ({type(error).__name__})") from None
        except TypeSafeError as error:
            raise ModelError(f"the request could not be made ({type(error).__name__})") from None
        return JevReply(
            {name: answer.noul for name, answer in result.nouls.items()},
            result.usage.input_tokens or 0,
            result.usage.output_tokens or 0,
        )
