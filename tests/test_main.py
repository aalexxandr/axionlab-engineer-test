import os
import subprocess
import sys
from pathlib import Path

HEADER_LINE = "objective_no,year,status,value,proving_document,confidence,reason\n"


def _run(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run `python -m esgcheck` with a clean environment: no real keys reach the child."""
    env = {"PATH": os.environ.get("PATH", "")}
    return subprocess.run(
        [sys.executable, "-m", "esgcheck", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_module_run_succeeds_and_writes_the_header(tmp_path: Path) -> None:
    (tmp_path / "objectives.md").write_text("# Objectives\n")
    (tmp_path / "room").mkdir()

    result = _run(["objectives.md", "room/", "out.csv"], tmp_path)

    assert result.returncode == 0
    assert (tmp_path / "out.csv").read_text(encoding="utf-8") == HEADER_LINE
    assert "warning: data room has no files" in result.stderr


def test_module_run_fails_cleanly_on_a_missing_file(tmp_path: Path) -> None:
    (tmp_path / "room").mkdir()

    result = _run(["missing.md", "room/", "out.csv"], tmp_path)

    assert result.returncode == 1
    assert result.stderr == "error: objectives file not found: missing.md\n"
    assert not (tmp_path / "out.csv").exists()


def test_module_run_with_wrong_argument_count_exits_with_two(tmp_path: Path) -> None:
    result = _run(["only-one"], tmp_path)

    assert result.returncode == 2
    assert "usage" in result.stderr.lower()
