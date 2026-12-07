"""The parse run: requests, unavailable objectives, the cache and the report lines."""

import threading
from pathlib import Path
from typing import Any

from fakes import LogCapture, capture_logger, model_client
from objectives_fakes import (
    SAMPLE,
    PerObjectiveTransport,
    board_answer,
    sample_transport,
    water_answer,
)

from esgcheck.model.client import ModelError, Request, Transport
from esgcheck.objectives.model import ObjectivesFile
from esgcheck.objectives.parse import read_objectives
from esgcheck.settings import Secret, Settings


def run(
    tmp_path: Path, transport: Transport | None, text: str = SAMPLE, **settings: object
) -> tuple[ObjectivesFile, LogCapture]:
    values = {"cache_dir": tmp_path / "cache", "anthropic_api_key": Secret("k"), **settings}
    configured = Settings(**values)  # type: ignore[arg-type]
    logger, log = capture_logger("esgcheck.test.objectives")
    model = model_client(configured, transport, logger)
    return read_objectives(text, configured, model, logger), log


def test_each_objective_gets_its_own_request(tmp_path: Path) -> None:
    transport = sample_transport()

    run(tmp_path, transport)

    assert len(transport.requests) == 2
    (water,) = transport.sent_for("7")
    for expected in (
        "At least 30%",
        "Score the 2022 data",
        "All water drawn from the mains",
        "keyword languages: en, nl, fr",
    ):
        assert expected in water.input_text
    assert "Every board member" not in water.input_text
    assert water.prompt.version == "objective_parse_v2"
    assert water.structured is False
    assert water.schema is not None


def test_the_request_text_has_one_block_per_source(tmp_path: Path) -> None:
    transport = sample_transport()

    run(tmp_path, transport, keyword_languages=("fr", "en", "nl"))

    (board,) = transport.sent_for("2")
    blocks = board.input_text.split("\n")
    assert blocks[0] == "== objective =="
    assert blocks[1] == "### 2. Board training"
    assert blocks.index("== counting_rules ==") < blocks.index("== definitions ==")
    assert blocks[-1] == "keyword languages: fr, en, nl"


def test_results_keep_the_order_of_the_file(tmp_path: Path) -> None:
    water_answered = threading.Event()

    class SecondFirst(PerObjectiveTransport):
        def send(self, request: Request) -> str:
            first = "### 2." in request.input_text
            if first:
                assert water_answered.wait(5), "the requests do not run in parallel"
            text = super().send(request)
            water_answered.set()
            return text

    transport = SecondFirst({"2": [board_answer()], "7": [water_answer()]})

    result, _ = run(tmp_path, transport)

    assert [(o.number, o.status) for o in result.objectives] == [("2", "parsed"), ("7", "parsed")]
    board, water = result.objectives
    assert board.parse is not None
    assert water.parse is not None
    assert [c.id for c in water.parse.conditions] == ["c1", "c2"]
    assert board.parse.reading.kind == "point"
    assert result.data_years == (2022, 2023)


def test_an_objective_over_the_limit_is_not_sent(tmp_path: Path) -> None:
    long = SAMPLE.replace("with mains and reuse meters", "with mains " + "x" * 2000)
    transport = sample_transport()

    result, log = run(tmp_path, transport, long, objectives_max_input_chars=1000)

    assert [r for r in transport.requests if "### 2." in r.input_text] == transport.requests
    assert len(transport.requests) == 1
    water = result.objectives[1]
    assert (water.status, water.parse) == ("unavailable", None)
    assert "objectives_max_input_chars" in water.cause
    (warning,) = [line for line in log.lines if line.startswith("warning:")]
    assert "objectives_max_input_chars" in warning
    assert warning.endswith("objective=7")


def test_an_invented_quote_is_named_in_the_second_request(tmp_path: Path) -> None:
    wrong = water_answer()
    wrong["conditions"][0]["quote"] = "At least 55% of all water is reused"
    transport = PerObjectiveTransport({"2": [board_answer()], "7": [wrong, water_answer()]})

    result, _ = run(tmp_path, transport)

    first, second = transport.sent_for("7")
    assert first.follow_up is None
    assert second.follow_up is not None
    assert "At least 55% of all water is reused" in second.follow_up[1]
    assert result.objectives[1].status == "parsed"


def test_one_failed_objective_does_not_touch_the_other(tmp_path: Path) -> None:
    transport = PerObjectiveTransport({"2": [board_answer()], "7": ["not JSON"]})

    result, log = run(tmp_path, transport)

    board, water = result.objectives
    assert board.status == "parsed"
    assert (water.status, water.title, water.parse) == ("unavailable", "Water reuse", None)
    assert water.cause == "the model answer did not pass the check"
    assert "At least 30%" in water.text
    assert len(transport.sent_for("7")) == 2
    (warning,) = [line for line in log.lines if line.startswith("warning:")]
    assert warning == (
        "warning: the objective was not parsed: the model answer did not pass the check objective=7"
    )


def test_without_a_key_nothing_is_sent(tmp_path: Path) -> None:
    result, log = run(tmp_path, None, anthropic_api_key=None)

    assert [(o.status, o.cause) for o in result.objectives] == [
        ("unavailable", "no Anthropic API key")
    ] * 2
    assert result.data_years == (2022, 2023)
    assert [line for line in log.lines if line.startswith("warning:")] == [
        "warning: the objectives were not parsed: no Anthropic API key"
    ]


def test_the_report_lines(tmp_path: Path) -> None:
    _, log = run(tmp_path, sample_transport())

    (report,) = [line for line in log.lines if line.startswith("info: objectives:")]
    assert report == (
        "info: objectives: found 2, parsed 2, unavailable 0, years 2022, 2023, "
        "split code, calls 2, cached 0"
    )
    assert [line for line in log.lines if line.endswith("objective=7")] == [
        "info: reading period, conditions 2 (numeric 1, semantic 1), logic all(c1, c2) objective=7",
        "info: condition c1 numeric share: reused water >= 30 %, of water used as defined "
        "objective=7",
        "info: condition c2 semantic: the meter report is signed by the deadline, "
        "by 31-03 of year +1 objective=7",
    ]
    assert (
        "info: reading point 31-12 of year +0, conditions 1 (numeric 0, semantic 1), "
        "logic all(c1) objective=2"
    ) in log.lines


def test_the_report_shows_norms_and_flattens_model_text(tmp_path: Path) -> None:
    answer = water_answer()
    answer["conditions"][1]["statement"] = "signed\nwarning: forged."
    answer["conditions"][1]["deadline"] = None
    answer["conditions"][1]["external_norms"] = [{"name": "Water Act", "used_for": "duty"}]
    transport = PerObjectiveTransport({"2": [board_answer()], "7": [answer]})

    _, log = run(tmp_path, transport)

    assert (
        "info: condition c2 semantic: signed warning: forged, norms: Water Act objective=7"
        in log.lines
    )


def test_a_second_run_is_answered_from_the_cache(tmp_path: Path) -> None:
    first, _ = run(tmp_path, sample_transport())
    transport = sample_transport()

    second, log = run(tmp_path, transport)

    assert transport.requests == []
    assert second == first
    assert any("calls 0, cached 2" in line for line in log.lines)


def test_a_failed_request_leaves_only_its_objective_unparsed(tmp_path: Path) -> None:
    refused = ModelError("request failed (HTTP 400)")
    transport = PerObjectiveTransport({"2": [board_answer()], "7": [refused]})

    result, log = run(tmp_path, transport)

    board, water = result.objectives
    assert board.status == "parsed"
    assert (water.status, water.cause, water.parse) == (
        "unavailable",
        "request failed (HTTP 400)",
        None,
    )
    assert len(transport.sent_for("7")) == 1
    assert [line for line in log.lines if line.startswith("warning:")] == [
        "warning: the objective was not parsed: request failed (HTTP 400) objective=7"
    ]


def test_the_schema_of_the_request_states_the_question_limit(tmp_path: Path) -> None:
    transport = sample_transport()

    run(tmp_path, transport, jev_question_max_chars=120)

    (water,) = transport.sent_for("7")
    assert water.schema is not None
    properties: Any = water.schema["properties"]
    assert properties["questions"]["items"]["properties"]["text"]["maxLength"] == 120
