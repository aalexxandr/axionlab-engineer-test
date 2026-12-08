"""Logging helpers: one-line records with optional stage, objective and call-count fields."""

import logging
import time
from collections.abc import Callable, MutableMapping
from typing import Any

from esgcheck.documents import refused_by_limit

_FIELDS = ("stage", "objective", "year", "calls")


class FieldFormatter(logging.Formatter):
    """Renders `<level>: <message> stage=… objective=… year=… calls=…`, leaving out unset fields."""

    def format(self, record: logging.LogRecord) -> str:
        line = f"{record.levelname.lower()}: {record.getMessage()}"
        for name in _FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                line += f" {name}={value}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def log_cause(
    logger: logging.Logger | logging.LoggerAdapter[logging.Logger],
    cause: str,
    message: str,
    *args: object,
) -> None:
    """Log why one item has no model result.

    A warning, but an info line when a run limit refused the request: the model client has
    already warned once that the limit was reached.
    """
    logger.log(logging.INFO if refused_by_limit(cause) else logging.WARNING, message, *args)


def stage_logger(
    logger: logging.Logger,
    *,
    stage: str | None = None,
    objective: int | str | None = None,
    year: int | None = None,
    calls: int | None = None,
) -> logging.LoggerAdapter[logging.Logger]:
    """A logger whose records carry the given stage, objective, year and call count."""
    fields = {"stage": stage, "objective": objective, "year": year, "calls": calls}
    return _FieldAdapter(logger, fields)


class _FieldAdapter(logging.LoggerAdapter[logging.Logger]):
    def process(
        self, msg: Any, kwargs: MutableMapping[str, Any]
    ) -> tuple[Any, MutableMapping[str, Any]]:
        kwargs["extra"] = {**(self.extra or {}), **kwargs.get("extra", {})}
        return msg, kwargs


class Stopwatch:
    """Measures the time since it was created; the clock is injectable for tests."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._start = clock()

    def elapsed_line(self) -> str:
        return f"elapsed {self._clock() - self._start:.2f} s"
