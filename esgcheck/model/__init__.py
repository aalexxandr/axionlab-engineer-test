"""The model-call layer: one client with a disk cache, retries and key handling."""

import logging
import time
from collections.abc import Callable

from esgcheck.model.anthropic_transport import AnthropicTransport
from esgcheck.model.budget import Budget
from esgcheck.model.cache import DiskCache
from esgcheck.model.client import ModelClient, Transport
from esgcheck.settings import Settings


def build_client(
    settings: Settings,
    logger: logging.Logger,
    *,
    transport: Transport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    budget: Budget | None = None,
) -> ModelClient:
    """A client over the live SDK, or over `transport` when one is given (tests).

    Without a key there is no transport: the client only answers `Unavailable` and no SDK
    client is ever built.
    """
    if settings.anthropic_api_key is None:
        transport = None
    elif transport is None:
        transport = AnthropicTransport.live(
            settings.anthropic_api_key, settings.model_timeout_seconds
        )
    cache = DiskCache(settings.cache_dir / "model", logger)
    return ModelClient(settings, transport, cache, logger, sleep, budget)
