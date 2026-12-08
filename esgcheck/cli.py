"""Command line entry point: `python -m esgcheck <objectives> <dataroom> <output>`."""

import argparse
import csv
import dataclasses
import io
import logging
import os
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import NoReturn, TextIO

from esgcheck.catalogue.dataroom import catalogue_dataroom
from esgcheck.evidence.absence import unread_sources
from esgcheck.evidence.report import Calls, report_evidence
from esgcheck.evidence.run import search_evidence
from esgcheck.extract import extract_dataroom
from esgcheck.jev import build_jev
from esgcheck.jev.client import LABEL as JEV_LABEL
from esgcheck.jev.client import JevClient, JevTransport
from esgcheck.log import FieldFormatter, Stopwatch
from esgcheck.model import build_client
from esgcheck.model.budget import Budget
from esgcheck.model.client import ModelClient, Transport
from esgcheck.objectives.parse import read_objectives
from esgcheck.perimeter.build import build_perimeter
from esgcheck.settings import Settings, SettingsError, load_settings

HEADER = ("objective_no", "year", "status", "value", "proving_document", "confidence", "reason")


class _UsageError(Exception):
    """The command line has the wrong shape."""


class _InputError(Exception):
    """An input path cannot be used. The message is shown to the user."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise _UsageError(f"{self.format_usage()}{self.prog}: error: {message}")


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="python -m esgcheck",
        add_help=False,
        description="Check a company's data room against a list of sustainability objectives.",
    )
    parser.add_argument("objectives", help="the objectives file (Markdown)")
    parser.add_argument("dataroom", help="the folder with the company's documents")
    parser.add_argument("output", help="where to write the result CSV")
    return parser


def _check_inputs(cwd: Path, objectives: str, dataroom: str, output: str) -> str:
    """Check the three paths and return the text of the objectives file."""
    objectives_path = cwd / objectives
    if not objectives_path.exists():
        raise _InputError(f"objectives file not found: {objectives}")
    if not objectives_path.is_file():
        raise _InputError(f"objectives path is not a file: {objectives}")
    dataroom_path = cwd / dataroom
    if not dataroom_path.exists():
        raise _InputError(f"data room folder not found: {dataroom}")
    if not dataroom_path.is_dir():
        raise _InputError(f"data room path is not a folder: {dataroom}")
    if (cwd / output).is_dir():
        raise _InputError(f"output path is a folder: {output}")
    try:
        return objectives_path.read_text(encoding="utf-8-sig")  # a byte order mark is dropped
    except UnicodeDecodeError:
        raise _InputError(f"objectives file is not UTF-8 text: {objectives}") from None
    except OSError as error:
        cause = error.strerror or error
        raise _InputError(f"cannot read the objectives file {objectives}: {cause}") from None


def _current_umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


def _write_atomically(path: Path, text: str) -> None:
    """Write `text` to `path` so that a failure never leaves a half-written or missing file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        os.chmod(temporary, 0o666 & ~_current_umask())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _make_logger(stderr: TextIO) -> logging.Logger:
    handler = logging.StreamHandler(stderr)
    handler.setFormatter(FieldFormatter())
    logger = logging.Logger("esgcheck", level=logging.INFO)
    logger.addHandler(handler)
    return logger


def _has_files(folder: Path) -> bool:
    return any(path.is_file() for path in folder.rglob("*"))


def _report_keys(logger: logging.Logger, settings: Settings) -> None:
    if settings.anthropic_api_key is None:
        logger.warning("Anthropic key: not available")
    else:
        logger.info("Anthropic key: available")
    if settings.typesafe_api_key is None:
        logger.warning("Jev key: not available")
    else:
        logger.info("Jev key: available")


def _report_spend(logger: logging.Logger, model: ModelClient) -> None:
    logger.info("spend: %s, refused %d", model.spend, model.refused)
    for version, spend in sorted(model.spend_by_prompt().items()):
        named = version if version == JEV_LABEL else f"prompt {version}"
        logger.info("spend: %s: %s", named, spend)


def _check_dataroom(
    objectives_text: str,
    dataroom: Path,
    settings: Settings,
    model: ModelClient,
    jev: JevClient,
    logger: logging.Logger,
) -> None:
    """Every stage over the data room and the objectives, up to the evidence."""
    extraction = extract_dataroom(dataroom, settings, logger, model)
    cards = catalogue_dataroom(extraction.report, settings, model, logger)
    perimeter = build_perimeter(cards, extraction.documents, settings, model, logger)
    objectives = read_objectives(objectives_text, settings, model, logger)
    calls, cached = model.calls, model.cached
    evidence = search_evidence(
        objectives,
        extraction.documents,
        cards,
        perimeter,
        unread_sources(extraction.report),
        settings,
        model,
        jev,
        logger,
    )
    spent = Calls(model.calls - calls, model.cached - cached, jev.calls, jev.cached)
    report_evidence(evidence, objectives, spent, logger)


def _render_csv() -> str:
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerow(HEADER)
    return buffer.getvalue()


def main(
    argv: Sequence[str],
    env: Mapping[str, str],
    stdout: TextIO,
    stderr: TextIO,
    cwd: Path,
    transport: Transport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    jev_transport: JevTransport | None = None,
) -> int:
    """Run the command. The transports and `sleep` let tests replace the models and waits."""
    parser = _build_parser()
    if any(argument in ("-h", "--help") for argument in argv):
        stdout.write(parser.format_help())
        return 0
    try:
        args = parser.parse_args(list(argv))
    except _UsageError as error:
        stderr.write(f"{error}\n")
        return 2
    stopwatch = Stopwatch()
    logger = _make_logger(stderr)
    try:
        objectives_text = _check_inputs(cwd, args.objectives, args.dataroom, args.output)
        settings = load_settings(env, cwd)
    except (_InputError, SettingsError) as error:
        stderr.write(f"error: {error}\n")
        return 1
    logger.info("start")
    for warning in settings.warnings:
        logger.warning(warning)
    _report_keys(logger, settings)
    if not _has_files(cwd / args.dataroom):
        logger.warning("data room has no files: %s", args.dataroom)
    # A relative cache folder is relative to the working folder, not to the process.
    settings = dataclasses.replace(settings, cache_dir=cwd / settings.cache_dir)
    budget = Budget(settings, logger)  # one limit for all requests of the run
    model = build_client(settings, logger, transport=transport, sleep=sleep, budget=budget)
    jev = build_jev(settings, logger, transport=jev_transport, sleep=sleep, budget=budget)
    try:
        _check_dataroom(objectives_text, cwd / args.dataroom, settings, model, jev, logger)
    finally:  # what was spent is said also when the run is interrupted
        _report_spend(logger, model)
    try:
        _write_atomically(cwd / args.output, _render_csv())
    except OSError as error:
        stderr.write(f"error: cannot write {args.output}: {error.strerror or error}\n")
        return 1
    logger.info("done")
    logger.info(stopwatch.elapsed_line())
    return 0
