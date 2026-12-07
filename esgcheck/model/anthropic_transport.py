"""The live transport over the `anthropic` SDK."""

import base64
import json
from typing import Any, Literal

import anthropic
from anthropic.types import Base64ImageSourceParam, ImageBlockParam, MessageParam, TextBlockParam

from esgcheck.model.client import KeyRejectedError, ModelError, Reply, Request, RetryableError
from esgcheck.settings import Secret

_REJECTED = (401, 403)
_NOT_FOUND = 404
_RETRYABLE_STATUS = 429  # and every 5xx, 529 (overloaded) included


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
            response = self._sdk.messages.create(**arguments)
        except anthropic.APIStatusError as error:
            status = error.status_code
            if status in _REJECTED:
                raise KeyRejectedError(f"HTTP {status}") from None
            if status == _RETRYABLE_STATUS or status >= 500:
                raise RetryableError(f"HTTP {status}") from None
            if status == _NOT_FOUND:
                raise ModelError("request failed (HTTP 404: model or endpoint not found)") from None
            raise ModelError(f"request failed (HTTP {status})") from None
        except anthropic.APITimeoutError:
            raise RetryableError("the request timed out") from None
        except anthropic.APIConnectionError as error:  # also the timeout
            raise RetryableError(f"connection failed ({type(error).__name__})") from None
        spent = response.usage.input_tokens, response.usage.output_tokens
        if response.stop_reason == "max_tokens":
            raise ModelError(
                "the answer was cut off by the token limit (ESGCHECK_MODEL_MAX_TOKENS)", *spent
            )
        text = "\n".join(block.text for block in response.content if block.type == "text")
        return Reply(text, *spent)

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
        arguments: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "system": request.prompt.text,
            "messages": messages,
        }
        if request.schema is None:
            return arguments
        if request.structured:
            arguments["output_config"] = {
                "format": {"type": "json_schema", "schema": request.schema}
            }
        else:
            schema = json.dumps(request.schema, ensure_ascii=False)
            arguments["system"] = f"{request.prompt.text}\n\n## Answer schema\n\n{schema}"
        return arguments


def _turn(role: Literal["user", "assistant"], text: str) -> MessageParam:
    content = [TextBlockParam(type="text", text=text)]
    if role == "assistant":
        return {"role": "assistant", "content": content}
    return {"role": "user", "content": content}
