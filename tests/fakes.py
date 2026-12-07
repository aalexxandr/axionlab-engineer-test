"""Fakes for the model layer: scripted transports, a recording sleep and a logger."""

import logging
from dataclasses import dataclass, field
from pathlib import Path

from esgcheck.log import FieldFormatter
from esgcheck.model.budget import Budget
from esgcheck.model.cache import DiskCache
from esgcheck.model.client import ModelClient, Request, Transport
from esgcheck.settings import Settings


@dataclass
class ScriptedTransport:
    """Answers each request with the next scripted item: a text, or an exception to raise."""

    script: list[str | Exception]
    requests: list[Request] = field(default_factory=list)

    def send(self, request: Request) -> str:
        self.requests.append(request)
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item


@dataclass
class Sleeps:
    waits: list[float] = field(default_factory=list)

    def __call__(self, seconds: float) -> None:
        self.waits.append(seconds)


class LogCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))  # as printed, with the fields of the record


def capture_logger(name: str) -> tuple[logging.Logger, LogCapture]:
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    handler = LogCapture()
    handler.setFormatter(FieldFormatter())
    logger.addHandler(handler)
    return logger, handler


def model_client(
    settings: Settings,
    transport: Transport | None,
    logger: logging.Logger,
    sleep: Sleeps | None = None,
    budget: Budget | None = None,
) -> ModelClient:
    """A client over a fake transport, with the cache folder inside `settings.cache_dir`."""
    cache = DiskCache(Path(settings.cache_dir) / "model", logger)
    return ModelClient(settings, transport, cache, logger, sleep or Sleeps(), budget)
