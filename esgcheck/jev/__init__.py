"""Calls to Jev, the independent second model."""

import logging
import time
from collections.abc import Callable

from typesafe_sdk import TypeSafeError

from esgcheck.jev.client import KEY_UNUSABLE, NO_JEV_KEY, JevClient, JevTransport
from esgcheck.jev.typesafe_transport import TypeSafeTransport
from esgcheck.model.budget import Budget
from esgcheck.model.cache import DiskCache
from esgcheck.settings import Settings


def build_jev(
    settings: Settings,
    logger: logging.Logger,
    *,
    transport: JevTransport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    budget: Budget | None = None,
) -> JevClient:
    """A client over the live SDK, or over `transport` when one is given (tests).

    Without a key there is no transport: every document is left unchecked and no SDK client
    is ever built. The same holds for a key the SDK refuses to be built with.
    """
    without_transport = NO_JEV_KEY
    if settings.typesafe_api_key is None:
        transport = None
    elif transport is None:
        try:
            transport = TypeSafeTransport.live(
                settings.typesafe_api_key, settings.model_timeout_seconds
            )
        except TypeSafeError:  # its text can repeat the key
            without_transport = KEY_UNUSABLE
            logger.warning("%s (check TYPESAFE_API_KEY): Jev is not asked", KEY_UNUSABLE)
    cache = DiskCache(settings.cache_dir / "jev", logger)
    return JevClient(settings, transport, cache, logger, sleep, budget, without_transport)
