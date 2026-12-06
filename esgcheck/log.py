"""Logging helpers: one-line records with optional stage, objective and call-count fields."""

import logging
import time
from collections.abc import Callable, MutableMapping
from typing import Any

_FIELDS = ("stage", "objective", "calls")


class FieldFormatter(logging.Formatter):
    """Renders `<level>: <message> stage=… objective=… calls=…`, leaving out unset fields."""

    def format(self, record: logging.LogRecord) -> str:
        line = f"{record.levelname.lower()}: {record.getMessage()}"
        for name in _FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                line += f" {name}={value}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def stage_logger(
    logger: logging.Logger,
    *,
    stage: str | None = None,
    objective: int | str | None = None,
    calls: int | None = None,
) -> logging.LoggerAdapter[logging.Logger]:
    """A logger whose records carry the given stage, objective and call count."""
    fields = {"stage": stage, "objective": objective, "calls": calls}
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
