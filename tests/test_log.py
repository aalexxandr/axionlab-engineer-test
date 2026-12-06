import io
import logging

from esgcheck.log import FieldFormatter, Stopwatch, stage_logger


def _logger_writing_to(stream: io.StringIO, name: str) -> logging.Logger:
    handler = logging.StreamHandler(stream)
    handler.setFormatter(FieldFormatter())
    logger = logging.Logger(name)
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    return logger


def test_fields_are_rendered_after_the_message() -> None:
    stream = io.StringIO()
    logger = stage_logger(_logger_writing_to(stream, "t1"), stage="extract", objective=3, calls=2)

    logger.info("read the file")

    assert stream.getvalue() == "info: read the file stage=extract objective=3 calls=2\n"


def test_fields_that_are_not_set_are_omitted() -> None:
    stream = io.StringIO()
    logger = stage_logger(_logger_writing_to(stream, "t2"), stage="catalogue")

    logger.info("started")

    assert stream.getvalue() == "info: started stage=catalogue\n"


def test_a_plain_logger_has_no_fields() -> None:
    stream = io.StringIO()
    logger = _logger_writing_to(stream, "t3")

    logger.warning("data room has no files")

    assert stream.getvalue() == "warning: data room has no files\n"


def test_zero_calls_is_still_shown() -> None:
    stream = io.StringIO()
    logger = stage_logger(_logger_writing_to(stream, "t4"), calls=0)

    logger.info("idle")

    assert stream.getvalue() == "info: idle calls=0\n"


def test_elapsed_line_uses_the_injected_clock() -> None:
    times = iter([10.0, 12.5])
    stopwatch = Stopwatch(clock=lambda: next(times))

    assert stopwatch.elapsed_line() == "elapsed 2.50 s"


def test_elapsed_line_rounds_to_two_decimals() -> None:
    times = iter([0.0, 61.2349])
    stopwatch = Stopwatch(clock=lambda: next(times))

    assert stopwatch.elapsed_line() == "elapsed 61.23 s"


def test_per_call_extra_overrides_the_adapter_field() -> None:
    stream = io.StringIO()
    logger = stage_logger(_logger_writing_to(stream, "t5"), stage="extract", calls=1)

    logger.info("done", extra={"calls": 5})

    assert stream.getvalue() == "info: done stage=extract calls=5\n"


def test_exception_traceback_is_kept() -> None:
    stream = io.StringIO()
    logger = _logger_writing_to(stream, "t6")

    try:
        raise ValueError("bad input")
    except ValueError:
        logger.exception("objective failed")

    lines = stream.getvalue().splitlines()
    assert lines[0] == "error: objective failed"
    assert lines[1] == "Traceback (most recent call last):"
    assert lines[-1] == "ValueError: bad input"
