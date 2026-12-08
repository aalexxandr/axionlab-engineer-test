"""Fakes for the Jev client: a transport whose answer depends on the request."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from fakes import Sleeps

from esgcheck.jev.client import JevClient, JevReply, JevRequest
from esgcheck.model.budget import Budget
from esgcheck.model.cache import DiskCache
from esgcheck.settings import Settings


def all_no(request: JevRequest) -> JevReply:
    return JevReply({name: 0.0 for name in request.questions}, 10)


@dataclass
class FakeJev:
    """`respond` gives the reply to a request, or an exception to raise."""

    respond: Callable[[JevRequest], JevReply | Exception] = all_no
    requests: list[JevRequest] = field(default_factory=list)

    def send(self, request: JevRequest) -> JevReply:
        self.requests.append(request)
        answered = self.respond(request)
        if isinstance(answered, Exception):
            raise answered
        return answered


def jev_client(
    settings: Settings,
    transport: FakeJev | None,
    logger: logging.Logger,
    budget: Budget | None = None,
    sleep: Sleeps | None = None,
) -> JevClient:
    cache = DiskCache(Path(settings.cache_dir) / "jev", logger)
    return JevClient(settings, transport, cache, logger, sleep or Sleeps(), budget)
