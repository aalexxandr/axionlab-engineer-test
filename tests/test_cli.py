import io
import os
import re
import stat
from pathlib import Path

import pytest
from fakes import ScriptedTransport
from objectives_fakes import NO_OBJECTIVES

from esgcheck.cli import main
from esgcheck.model.client import Transport

HEADER_LINE = "objective_no,year,status,value,proving_document,confidence,reason\n"


class Run:
    """The result of one in-process run of the command."""

    def __init__(self, code: int, out: str, err: str) -> None:
        self.code = code
        self.out = out
        self.err = err


def run(
    args: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
    transport: Transport | None = None,
) -> Run:
    out, err = io.StringIO(), io.StringIO()
    code = main(args, env or {}, out, err, cwd, transport=transport)
    return Run(code, out.getvalue(), err.getvalue())


@pytest.fixture
def inputs(tmp_path: Path) -> Path:
    """A working folder with a valid objectives file and an empty data room."""
    (tmp_path / "objectives.md").write_text("# Objectives\n")
    (tmp_path / "room").mkdir()
    return tmp_path


def test_stub_run_writes_the_header_only_csv(inputs: Path) -> None:
    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert result.code == 0
    assert (inputs / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_too_few_arguments_is_a_usage_error(inputs: Path) -> None:
    result = run(["objectives.md", "room/"], inputs)

    assert result.code == 2
    assert "usage" in result.err.lower()
    assert "Traceback" not in result.err
    assert not (inputs / "out.csv").exists()


def test_too_many_arguments_is_a_usage_error(inputs: Path) -> None:
    result = run(["a.md", "room/", "out.csv", "extra"], inputs)

    assert result.code == 2
    assert "usage" in result.err.lower()
    assert not (inputs / "out.csv").exists()


def test_no_arguments_is_a_usage_error(inputs: Path) -> None:
    result = run([], inputs)

    assert result.code == 2
    assert "usage" in result.err.lower()


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_help_names_the_three_arguments(inputs: Path, flag: str) -> None:
    result = run([flag], inputs)

    assert result.code == 0
    for name in ("objectives", "dataroom", "output"):
        assert name in result.out
    assert result.err == ""


def _assert_single_error_line(result: Run, *needles: str) -> None:
    assert result.code == 1
    assert result.err.startswith("error:")
    assert result.err.count("\n") == 1
    assert "Traceback" not in result.err
    for needle in needles:
        assert needle in result.err


def _assert_error_is_last_line(result: Run, *needles: str) -> None:
    last = result.err.splitlines()[-1]
    assert result.code == 1
    assert last.startswith("error:")
    assert "Traceback" not in result.err
    for needle in needles:
        assert needle in last


def test_missing_objectives_file(inputs: Path) -> None:
    result = run(["missing.md", "room/", "out.csv"], inputs)

    _assert_single_error_line(result, "missing.md", "not found")
    assert not (inputs / "out.csv").exists()


def test_objectives_path_is_a_folder(inputs: Path) -> None:
    (inputs / "folder.md").mkdir()

    result = run(["folder.md", "room/", "out.csv"], inputs)

    _assert_single_error_line(result, "folder.md", "not a file")


def test_missing_data_room_folder(inputs: Path) -> None:
    result = run(["objectives.md", "nowhere/", "out.csv"], inputs)

    _assert_single_error_line(result, "nowhere", "not found")
    assert not (inputs / "out.csv").exists()


def test_data_room_path_is_a_file(inputs: Path) -> None:
    (inputs / "room.txt").write_text("text")

    result = run(["objectives.md", "room.txt", "out.csv"], inputs)

    _assert_single_error_line(result, "room.txt", "not a folder")


def test_output_path_is_a_folder(inputs: Path) -> None:
    (inputs / "out.csv").mkdir()

    result = run(["objectives.md", "room/", "out.csv"], inputs)

    _assert_single_error_line(result, "out.csv", "is a folder")


def test_existing_output_survives_a_failed_run(inputs: Path) -> None:
    (inputs / "out.csv").write_text("keep")

    result = run(["missing.md", "room/", "out.csv"], inputs)

    assert result.code == 1
    assert (inputs / "out.csv").read_text() == "keep"


def test_existing_output_is_replaced(inputs: Path) -> None:
    (inputs / "out.csv").write_text("old")

    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert result.code == 0
    assert (inputs / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_output_folders_are_created(inputs: Path) -> None:
    result = run(["objectives.md", "room/", "results/run1/out.csv"], inputs)

    assert result.code == 0
    assert (inputs / "results" / "run1" / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_failed_write_keeps_the_old_output_and_leaves_no_temporary_file(
    inputs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (inputs / "out.csv").write_text("old")

    def broken_replace(source: object, target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("esgcheck.cli.os.replace", broken_replace)

    result = run(["objectives.md", "room/", "out.csv"], inputs)

    _assert_error_is_last_line(result, "out.csv", "disk full")
    assert (inputs / "out.csv").read_text() == "old"
    assert sorted(path.name for path in inputs.iterdir()) == ["objectives.md", "out.csv", "room"]


def test_output_parent_that_is_a_file_is_an_error(inputs: Path) -> None:
    (inputs / "results").write_text("not a folder")

    result = run(["objectives.md", "room/", "results/out.csv"], inputs)

    _assert_error_is_last_line(result, "results/out.csv")


def test_empty_data_room_gives_a_warning_and_still_writes_the_csv(inputs: Path) -> None:
    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert result.code == 0
    assert "warning: data room has no files: room/" in result.err.splitlines()
    assert (inputs / "out.csv").read_text(encoding="utf-8") == HEADER_LINE


def test_data_room_with_only_empty_folders_counts_as_empty(inputs: Path) -> None:
    (inputs / "room" / "sub" / "deeper").mkdir(parents=True)

    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert "data room has no files" in result.err


def test_data_room_with_a_file_gives_no_warning(inputs: Path) -> None:
    (inputs / "room" / "sub").mkdir()
    (inputs / "room" / "sub" / "doc.txt").write_text("text")

    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert "data room has no files" not in result.err


def test_missing_keys_are_reported_and_do_not_stop_the_run(inputs: Path) -> None:
    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert result.code == 0
    assert "Anthropic key: not available" in result.err
    assert "Jev key: not available" in result.err


def test_available_keys_are_reported_without_their_values(inputs: Path) -> None:
    env = {"ANTHROPIC_API_KEY": "secret-value-1", "TYPESAFE_API_KEY": "secret-value-2"}

    transport = ScriptedTransport([NO_OBJECTIVES])

    result = run(["objectives.md", "room/", "out.csv"], inputs, env, transport)

    assert result.code == 0
    assert "Anthropic key: available" in result.err
    assert "Jev key: available" in result.err
    for text in (result.out, result.err, (inputs / "out.csv").read_text(encoding="utf-8")):
        assert "secret-value-1" not in text
        assert "secret-value-2" not in text


@pytest.mark.parametrize(
    ("env", "needles"),
    [
        ({"ESGCHECK_CANDIDATE_CAP": "many"}, ("ESGCHECK_CANDIDATE_CAP",)),
        (
            {"ESGCHECK_JEV_LOWER_THRESHOLD": "0.8"},
            ("lower threshold must be below the upper threshold",),
        ),
        ({"ESGCHECK_JEV_UPPER_THRESHOLD": "1.5"}, ("ESGCHECK_JEV_UPPER_THRESHOLD",)),
        ({"ESGCHECK_JEV_VERSION": "jev-latest"}, ("ESGCHECK_JEV_VERSION", "jev-1.14.0")),
        ({"ESGCHECK_JEV_VERSION": "jev-1.14"}, ("ESGCHECK_JEV_VERSION",)),
    ],
)
def test_invalid_settings_are_an_error_and_write_nothing(
    inputs: Path, env: dict[str, str], needles: tuple[str, ...]
) -> None:
    result = run(["objectives.md", "room/", "out.csv"], inputs, env)

    _assert_single_error_line(result, *needles)
    assert not (inputs / "out.csv").exists()


def test_dotenv_line_without_equals_sign_is_a_warning_without_its_content(inputs: Path) -> None:
    (inputs / ".env").write_text("abc123\n")

    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert result.code == 0
    assert "warning: .env line 1 was ignored" in result.err
    assert "abc123" not in result.err


def test_dotenv_that_is_not_utf8_is_an_error(inputs: Path) -> None:
    (inputs / ".env").write_bytes(b"\xff\xfe\n")

    result = run(["objectives.md", "room/", "out.csv"], inputs)

    _assert_single_error_line(result, ".env", "not valid UTF-8")


def test_the_run_reports_elapsed_seconds(inputs: Path) -> None:
    result = run(["objectives.md", "room/", "out.csv"], inputs)

    assert re.search(r"^info: elapsed \d+\.\d{2} s$", result.err, re.MULTILINE)


def test_output_file_gets_the_normal_permissions_for_the_umask(inputs: Path) -> None:
    previous = os.umask(0o022)
    try:
        run(["objectives.md", "room/", "out.csv"], inputs)
        run(["objectives.md", "room/", "out.csv"], inputs)
    finally:
        os.umask(previous)

    assert stat.S_IMODE((inputs / "out.csv").stat().st_mode) == 0o644


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("ESGCHECK_SCAN_DPI", "5000"),
        ("ESGCHECK_SCAN_MIN_CHARS", "-1"),
        ("ESGCHECK_OCR_PROMPT_VERSION", "ocr_page_v99"),
        ("ESGCHECK_CATALOGUE_CARD_PROMPT_VERSION", "catalogue_card_v99"),
        ("ESGCHECK_PERIMETER_PROMPT_VERSION", "../secret"),
        ("ESGCHECK_CATALOGUE_MAX_INPUT_CHARS", "10"),
        ("ESGCHECK_PERIMETER_MAX_INPUT_CHARS", "lots"),
        ("ESGCHECK_OBJECTIVE_PARSE_PROMPT_VERSION", "objective_parse_v99"),
        ("ESGCHECK_EVIDENCE_CANDIDATES_PROMPT_VERSION", "evidence_candidates_v99"),
        ("ESGCHECK_EVIDENCE_EXTRACT_PROMPT_VERSION", "evidence_extract_v99"),
        ("ESGCHECK_ABSENCE_SCAN_PROMPT_VERSION", "absence_scan_v99"),
        ("ESGCHECK_KEYWORD_LANGUAGES", "en,dutch"),
        ("ESGCHECK_KEYWORD_LANGUAGES", "en,nl,en"),
        ("ESGCHECK_DEFAULT_DATA_YEARS", "2024,25"),
        ("ESGCHECK_JEV_QUESTION_MAX_CHARS", "5"),
        ("ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS", "many"),
    ],
)
def test_invalid_stage_setting_stops_the_run(inputs: Path, variable: str, value: str) -> None:
    result = run(["objectives.md", "room/", "out.csv"], inputs, {variable: value})

    assert result.code == 1
    assert result.err.startswith("error:")
    assert variable in result.err
    assert not (inputs / "out.csv").exists()
