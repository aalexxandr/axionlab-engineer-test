"""The live transport over the `anthropic` SDK."""

import base64
import json
from typing import Any, Literal

import anthropic
from anthropic.types import Base64ImageSourceParam, ImageBlockParam, MessageParam, TextBlockParam

from esgcheck.model.client import (
    KeyRejectedError,
    LongAnswer,
    ModelError,
    Reply,
    Request,
    RetryableError,
    failed_with,
)
from esgcheck.settings import Secret

_REJECTED = (401, 403)
_NOT_FOUND = 404
_RETRYABLE_STATUS = 429  # and every 5xx, 529 (overloaded) included
_STREAM_BEGAN = 200  # an error inside a stream keeps the status the stream began with
# Stop reasons of an answer that is of no use and would be the same a second time.
_UNUSABLE = {
    "refusal": "the model declined to answer",
    "model_context_window_exceeded": "the request is larger than the model's context window",
}
_RETRYABLE_IN_STREAM = ("overloaded_error", "api_error", "rate_limit_error", "timeout_error")


class AnthropicTransport:
    """Sends one image and prompt as one request; maps the SDK's errors to ours.

    The SDK's own retries are switched off (`max_retries=0` is exactly one attempt), so the
    rule in `ModelClient` is the only retry rule. Messages never include the key or the
    response body.
    """

    def __init__(self, sdk: anthropic.Anthropic) -> None:
        self._sdk = sdk

    @classmethod
    def live(cls, api_key: Secret, timeout_seconds: float) -> "AnthropicTransport":
        return cls(
            anthropic.Anthropic(
                api_key=api_key.value, max_retries=0, timeout=float(timeout_seconds)
            )
        )

    def send(self, request: Request) -> Reply:
        arguments = self._arguments(request)
        try:
            response = self._answer(arguments, request.long)
        except anthropic.APIStatusError as error:
            status = error.status_code
            if status == _STREAM_BEGAN:
                raise _stream_error(error) from None
            if status in _REJECTED:
                raise KeyRejectedError(f"HTTP {status}") from None
            if status == _RETRYABLE_STATUS or status >= 500:
                raise RetryableError(f"HTTP {status}") from None
            if status == _NOT_FOUND:
                raise ModelError("request failed (HTTP 404: model or endpoint not found)") from None
            raise ModelError(failed_with(status)) from None
        except anthropic.APITimeoutError:
            raise RetryableError("the request timed out") from None
        except anthropic.APIConnectionError as error:  # also the timeout
            raise RetryableError(f"connection failed ({type(error).__name__})") from None
        usage = response.usage
        spent = (
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_creation_input_tokens or 0,
            usage.cache_read_input_tokens or 0,
        )
        if response.stop_reason in _UNUSABLE:
            raise ModelError(_UNUSABLE[response.stop_reason], *spent)
        if response.stop_reason == "max_tokens":
            variable = request.long.limit_variable if request.long else "ESGCHECK_MODEL_MAX_TOKENS"
            raise ModelError(f"the answer was cut off by the token limit ({variable})", *spent)
        text = "\n".join(block.text for block in response.content if block.type == "text")
        return Reply(text, *spent)

    def _answer(self, arguments: dict[str, Any], long: LongAnswer | None) -> Any:
        """The finished message; a long answer is streamed, so that it cannot time out whole."""
        if long is None:
            return self._sdk.messages.create(**arguments)
        timeout = float(long.timeout_seconds)
        with self._sdk.messages.stream(**arguments, timeout=timeout) as stream:
            return stream.get_final_message()

    @staticmethod
    def _arguments(request: Request) -> dict[str, Any]:
        """The SDK arguments: an image with the prompt, or a text with a prompt and a schema."""
        if request.image_png is not None:
            image = ImageBlockParam(
                type="image",
                source=Base64ImageSourceParam(
                    type="base64",
                    media_type="image/png",
                    data=base64.b64encode(request.image_png).decode("ascii"),
                ),
            )
            prompt = TextBlockParam(type="text", text=request.prompt.text)
            message: MessageParam = {"role": "user", "content": [image, prompt]}
            return {
                "model": request.model,
                "max_tokens": request.max_tokens,
                "messages": [message],
            }
        messages: list[MessageParam] = [_turn("user", request.input_text)]
        if request.follow_up is not None:
            earlier, problems = request.follow_up
            messages.append(_turn("assistant", earlier))
            messages.append(
                _turn(
                    "user",
                    f"The answer did not pass the check: {problems}. "
                    "Answer again with corrected JSON only.",
                )
            )
        output: dict[str, Any] = {}
        if request.long is not None:
            output["effort"] = request.long.effort
        schema_text = ""
        if request.schema is not None:
            if request.structured:
                output["format"] = {"type": "json_schema", "schema": request.schema}
            else:
                schema = json.dumps(request.schema, ensure_ascii=False)
                schema_text = f"## Answer schema\n\n{schema}"
        arguments: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "system": _system(request.prompt.text, request.shared, schema_text),
            "messages": messages,
        }
        if output:
            arguments["output_config"] = output
        return arguments


def _system(prompt: str, shared: str, schema: str) -> str | list[TextBlockParam]:
    """The system part. A shared part is marked for the prompt cache and comes before the
    schema, so that what is cached does not depend on it.
    """
    if not shared:
        return f"{prompt}\n\n{schema}" if schema else prompt
    blocks = [
        TextBlockParam(type="text", text=prompt),
        TextBlockParam(type="text", text=shared, cache_control={"type": "ephemeral"}),
    ]
    if schema:
        blocks.append(TextBlockParam(type="text", text=schema))
    return blocks


def _stream_error(error: anthropic.APIStatusError) -> Exception:
    """The error of an `error` event inside a stream, which has no status code of its own."""
    kind = error.type or "unknown error"
    if kind in _RETRYABLE_IN_STREAM:
        return RetryableError(f"stream error ({kind})")
    return ModelError(f"request failed while streaming ({kind})")


def _turn(role: Literal["user", "assistant"], text: str) -> MessageParam:
    content = [TextBlockParam(type="text", text=text)]
    if role == "assistant":
        return {"role": "assistant", "content": content}
    return {"role": "user", "content": content}
