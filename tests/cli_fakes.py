"""One in-process run of the command over `objectives.md`, `room/` and `out.csv`."""

import io
from pathlib import Path

from fakes import Sleeps

from esgcheck.cli import main
from esgcheck.model.client import Transport

HEADER_LINE = "objective_no,year,status,value,proving_document,confidence,reason\n"
FAKE_KEY = {"ANTHROPIC_API_KEY": "test-key-123"}


class Run:
    def __init__(self, code: int, err: str) -> None:
        self.code = code
        self.err = err

    def lines(self, prefix: str) -> list[str]:
        return [line for line in self.err.splitlines() if line.startswith(prefix)]


def run(cwd: Path, env: dict[str, str] | None = None, transport: Transport | None = None) -> Run:
    out, err = io.StringIO(), io.StringIO()
    code = main(
        ["objectives.md", "room/", "out.csv"],
        env or {},
        out,
        err,
        cwd,
        transport=transport,
        sleep=Sleeps(),
    )
    return Run(code, err.getvalue())
