import traceback
from pathlib import Path

import pytest

from esgcheck.model.prompts import load_prompt
from esgcheck.settings import Secret, SettingsError, load_settings


def test_defaults_without_any_override(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path)

    assert settings.model_id == "claude-sonnet-5-5"
    assert settings.ocr_model_id == "claude-haiku-5-5"
    assert settings.jev_version == "jev-1.14.0"
    assert settings.jev_upper_threshold == 0.7
    assert settings.jev_lower_threshold == 0.3
    assert settings.candidate_cap == 15
    assert settings.absence_confidence_cap == 0.75
    assert settings.no_jev_confidence_cap == 0.6
    assert settings.cache_dir == Path(".cache")
    assert settings.max_parallel_requests == 4


def test_valid_integer_override(tmp_path: Path) -> None:
    settings = load_settings({"ESGCHECK_CANDIDATE_CAP": "20"}, tmp_path)

    assert settings.candidate_cap == 20


def test_other_overrides_are_read(tmp_path: Path) -> None:
    env = {
        "ESGCHECK_MODEL_ID": "claude-test-model",
        "ESGCHECK_OCR_MODEL_ID": "claude-scan-model",
        "ESGCHECK_ABSENCE_CONFIDENCE_CAP": "0.5",
        "ESGCHECK_CACHE_DIR": "somewhere/cache",
        "ESGCHECK_MAX_PARALLEL_REQUESTS": "2",
    }

    settings = load_settings(env, tmp_path)

    assert settings.model_id == "claude-test-model"
    assert settings.ocr_model_id == "claude-scan-model"
    assert settings.absence_confidence_cap == 0.5
    assert settings.cache_dir == Path("somewhere/cache")
    assert settings.max_parallel_requests == 2


def test_empty_override_keeps_the_default(tmp_path: Path) -> None:
    settings = load_settings({"ESGCHECK_CANDIDATE_CAP": ""}, tmp_path)

    assert settings.candidate_cap == 15


def test_integer_override_with_wrong_type_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_CANDIDATE_CAP"):
        load_settings({"ESGCHECK_CANDIDATE_CAP": "many"}, tmp_path)


def test_float_override_with_wrong_type_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_JEV_UPPER_THRESHOLD"):
        load_settings({"ESGCHECK_JEV_UPPER_THRESHOLD": "high"}, tmp_path)


def test_lower_threshold_must_be_below_upper(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="lower threshold must be below the upper threshold"):
        load_settings({"ESGCHECK_JEV_LOWER_THRESHOLD": "0.8"}, tmp_path)


def test_probability_above_one_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_JEV_UPPER_THRESHOLD"):
        load_settings({"ESGCHECK_JEV_UPPER_THRESHOLD": "1.5"}, tmp_path)


def test_negative_confidence_cap_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_NO_JEV_CONFIDENCE_CAP"):
        load_settings({"ESGCHECK_NO_JEV_CONFIDENCE_CAP": "-0.1"}, tmp_path)


@pytest.mark.parametrize("name", ["ESGCHECK_CANDIDATE_CAP", "ESGCHECK_MAX_PARALLEL_REQUESTS"])
def test_counts_below_one_are_rejected(tmp_path: Path, name: str) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: "0"}, tmp_path)


def test_another_pinned_jev_version_is_accepted(tmp_path: Path) -> None:
    settings = load_settings({"ESGCHECK_JEV_VERSION": "jev-1.13.0"}, tmp_path)

    assert settings.jev_version == "jev-1.13.0"


@pytest.mark.parametrize("alias", ["jev-latest", "jev-preview"])
def test_moving_jev_alias_is_rejected(tmp_path: Path, alias: str) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_JEV_VERSION") as caught:
        load_settings({"ESGCHECK_JEV_VERSION": alias}, tmp_path)

    assert "pinned version such as jev-1.14.0" in str(caught.value)


@pytest.mark.parametrize("value", ["jev-1.14", "jev", "1.14.0", "jev-1.14.0-beta", "jev-a.b.c"])
def test_malformed_jev_version_is_rejected(tmp_path: Path, value: str) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_JEV_VERSION"):
        load_settings({"ESGCHECK_JEV_VERSION": value}, tmp_path)


def test_key_is_read_from_the_mapping(tmp_path: Path) -> None:
    settings = load_settings({"TYPESAFE_API_KEY": "test-key-2"}, tmp_path)

    assert settings.typesafe_api_key is not None
    assert settings.typesafe_api_key.value == "test-key-2"
    assert settings.anthropic_api_key is None


def test_key_only_in_dotenv_file(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=test-key-1\n")

    settings = load_settings({}, tmp_path)

    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.value == "test-key-1"


def test_environment_wins_over_dotenv_file(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=from-file\n")

    settings = load_settings({"ANTHROPIC_API_KEY": "from-env"}, tmp_path)

    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.value == "from-env"


def test_empty_value_counts_as_missing(tmp_path: Path) -> None:
    settings = load_settings({"TYPESAFE_API_KEY": ""}, tmp_path)

    assert settings.typesafe_api_key is None


def test_empty_environment_value_falls_back_to_dotenv_file(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("TYPESAFE_API_KEY=from-file\n")

    settings = load_settings({"TYPESAFE_API_KEY": ""}, tmp_path)

    assert settings.typesafe_api_key is not None
    assert settings.typesafe_api_key.value == "from-file"


def test_overrides_can_also_come_from_the_dotenv_file(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ESGCHECK_CANDIDATE_CAP=7\n")

    assert load_settings({}, tmp_path).candidate_cap == 7
    assert load_settings({"ESGCHECK_CANDIDATE_CAP": "9"}, tmp_path).candidate_cap == 9


def test_missing_dotenv_file_is_fine(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path)

    assert settings.anthropic_api_key is None
    assert settings.typesafe_api_key is None


def test_secret_value_is_hidden_in_str_and_repr() -> None:
    secret = Secret("secret-value-1")

    assert "secret-value-1" not in str(secret)
    assert "secret-value-1" not in repr(secret)
    assert secret.value == "secret-value-1"


def test_secret_value_is_hidden_in_settings_repr(tmp_path: Path) -> None:
    settings = load_settings({"ANTHROPIC_API_KEY": "secret-value-1"}, tmp_path)

    assert "secret-value-1" not in repr(settings)
    assert "secret-value-1" not in str(settings)


def test_secret_value_is_hidden_in_traceback_with_locals() -> None:
    secret = Secret("secret-value-1")
    try:
        raise RuntimeError(f"boom {len(secret.value)}")
    except RuntimeError as error:
        formatted = "".join(
            traceback.TracebackException.from_exception(error, capture_locals=True).format()
        )

    assert "boom 14" in formatted
    assert "secret = Secret(***)" in formatted
    assert "secret-value-1" not in formatted


def test_dotenv_line_without_equals_sign_is_ignored_with_a_warning(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("# a comment\n\nabc123\nANTHROPIC_API_KEY=test-key-1\n")

    settings = load_settings({}, tmp_path)

    assert settings.warnings == (".env line 3 was ignored: it has no variable name and '='",)
    assert "abc123" not in repr(settings)
    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.value == "test-key-1"


@pytest.mark.parametrize(
    "content",
    [b"ESGCHECK_CANDIDATE_CAP=\xff\xfe\nabc\n", b"ESGCHECK_CANDIDATE_CAP=7\n\xff\n"],
)
def test_dotenv_that_is_not_utf8_gives_a_settings_error(tmp_path: Path, content: bytes) -> None:
    (tmp_path / ".env").write_bytes(content)

    with pytest.raises(SettingsError, match=r"\.env is not valid UTF-8 text"):
        load_settings({}, tmp_path)


def test_non_ascii_digits_in_jev_version_are_rejected(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_JEV_VERSION"):
        load_settings({"ESGCHECK_JEV_VERSION": "jev-١.2.3"}, tmp_path)


def test_malformed_jev_version_message_does_not_talk_about_aliases(tmp_path: Path) -> None:
    with pytest.raises(SettingsError) as caught:
        load_settings({"ESGCHECK_JEV_VERSION": "jev-1.14"}, tmp_path)

    assert "ESGCHECK_JEV_VERSION" in str(caught.value)
    assert "alias" not in str(caught.value)


def test_valid_dotenv_gives_no_warnings(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("# a comment\n\nESGCHECK_CANDIDATE_CAP=7\n")

    assert load_settings({}, tmp_path).warnings == ()


def test_extraction_defaults_without_any_override(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path)

    assert settings.scan_dpi == 200
    assert settings.scan_min_chars == 20
    assert settings.ocr_prompt_version == "ocr_page_v2"
    assert settings.model_max_retries == 3
    assert settings.model_max_tokens == 8192
    assert settings.model_timeout_seconds == 120
    assert settings.scan_max_image_bytes == 7_000_000
    assert settings.scan_max_edge == 8000


@pytest.mark.parametrize("value", ["71", "601", "5000", "0", "-5", "sharp"])
def test_scan_dpi_outside_72_to_600_is_rejected(tmp_path: Path, value: str) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_SCAN_DPI"):
        load_settings({"ESGCHECK_SCAN_DPI": value}, tmp_path)


@pytest.mark.parametrize("value", ["72", "600", "300"])
def test_scan_dpi_inside_the_range_is_accepted(tmp_path: Path, value: str) -> None:
    assert load_settings({"ESGCHECK_SCAN_DPI": value}, tmp_path).scan_dpi == int(value)


@pytest.mark.parametrize("name", ["ESGCHECK_SCAN_MIN_CHARS", "ESGCHECK_MODEL_MAX_RETRIES"])
@pytest.mark.parametrize("value", ["-1", "1.5", "many"])
def test_counts_that_are_not_whole_numbers_from_zero_are_rejected(
    tmp_path: Path, name: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


def test_zero_retries_and_zero_min_chars_are_accepted(tmp_path: Path) -> None:
    settings = load_settings(
        {"ESGCHECK_MODEL_MAX_RETRIES": "0", "ESGCHECK_SCAN_MIN_CHARS": "0"}, tmp_path
    )

    assert settings.model_max_retries == 0
    assert settings.scan_min_chars == 0


def test_unknown_ocr_prompt_version_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_OCR_PROMPT_VERSION"):
        load_settings({"ESGCHECK_OCR_PROMPT_VERSION": "ocr_page_v99"}, tmp_path)


@pytest.mark.parametrize("value", ["../settings", "a/b", "x.md"])
def test_ocr_prompt_version_cannot_point_outside_the_prompt_folder(
    tmp_path: Path, value: str
) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_OCR_PROMPT_VERSION"):
        load_settings({"ESGCHECK_OCR_PROMPT_VERSION": value}, tmp_path)


def test_empty_ocr_prompt_version_keeps_the_default(tmp_path: Path) -> None:
    settings = load_settings({"ESGCHECK_OCR_PROMPT_VERSION": ""}, tmp_path)

    assert settings.ocr_prompt_version == "ocr_page_v2"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ESGCHECK_MODEL_MAX_TOKENS", "255"),
        ("ESGCHECK_MODEL_MAX_TOKENS", "64001"),
        ("ESGCHECK_MODEL_MAX_TOKENS", "lots"),
        ("ESGCHECK_MODEL_TIMEOUT_SECONDS", "4"),
        ("ESGCHECK_MODEL_TIMEOUT_SECONDS", "3601"),
        ("ESGCHECK_MODEL_TIMEOUT_SECONDS", "1.5"),
    ],
)
def test_model_limits_outside_their_range_are_rejected(
    tmp_path: Path, name: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


def test_model_limits_inside_their_range_are_accepted(tmp_path: Path) -> None:
    settings = load_settings(
        {"ESGCHECK_MODEL_MAX_TOKENS": "256", "ESGCHECK_MODEL_TIMEOUT_SECONDS": "3600"}, tmp_path
    )

    assert settings.model_max_tokens == 256
    assert settings.model_timeout_seconds == 3600


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ESGCHECK_SCAN_MAX_IMAGE_BYTES", "9999"),
        ("ESGCHECK_SCAN_MAX_IMAGE_BYTES", "7500001"),
        ("ESGCHECK_SCAN_MAX_IMAGE_BYTES", "big"),
        ("ESGCHECK_SCAN_MAX_EDGE", "499"),
        ("ESGCHECK_SCAN_MAX_EDGE", "8001"),
        ("ESGCHECK_SCAN_MAX_EDGE", "1.5"),
    ],
)
def test_image_limits_outside_their_range_are_rejected(
    tmp_path: Path, name: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


def test_image_limits_inside_their_range_are_accepted(tmp_path: Path) -> None:
    settings = load_settings(
        {"ESGCHECK_SCAN_MAX_IMAGE_BYTES": "10000", "ESGCHECK_SCAN_MAX_EDGE": "500"}, tmp_path
    )

    assert settings.scan_max_image_bytes == 10000
    assert settings.scan_max_edge == 500


def test_catalogue_and_perimeter_defaults_without_any_override(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path)

    assert settings.catalogue_card_prompt_version == "catalogue_card_v1"
    assert settings.catalogue_company_prompt_version == "catalogue_company_v1"
    assert settings.catalogue_file_name_prompt_version == "catalogue_file_name_v1"
    assert settings.perimeter_prompt_version == "perimeter_v1"
    assert settings.catalogue_max_input_chars == 120_000
    assert settings.perimeter_max_input_chars == 400_000


PROMPT_VARIABLES = [
    "ESGCHECK_CATALOGUE_CARD_PROMPT_VERSION",
    "ESGCHECK_CATALOGUE_COMPANY_PROMPT_VERSION",
    "ESGCHECK_CATALOGUE_FILE_NAME_PROMPT_VERSION",
    "ESGCHECK_PERIMETER_PROMPT_VERSION",
]
INPUT_LIMIT_VARIABLES = ["ESGCHECK_CATALOGUE_MAX_INPUT_CHARS", "ESGCHECK_PERIMETER_MAX_INPUT_CHARS"]


@pytest.mark.parametrize("name", PROMPT_VARIABLES)
def test_unknown_catalogue_prompt_version_is_rejected(tmp_path: Path, name: str) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: "no_such_prompt_v99"}, tmp_path)


@pytest.mark.parametrize("name", PROMPT_VARIABLES)
@pytest.mark.parametrize("value", ["../secret", "a/b", "x.md"])
def test_catalogue_prompt_version_cannot_point_outside_the_prompt_folder(
    tmp_path: Path, name: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("ESGCHECK_CATALOGUE_CARD_PROMPT_VERSION", "catalogue_card_prompt_version"),
        ("ESGCHECK_CATALOGUE_COMPANY_PROMPT_VERSION", "catalogue_company_prompt_version"),
        ("ESGCHECK_CATALOGUE_FILE_NAME_PROMPT_VERSION", "catalogue_file_name_prompt_version"),
        ("ESGCHECK_PERIMETER_PROMPT_VERSION", "perimeter_prompt_version"),
    ],
)
def test_existing_prompt_version_is_accepted_and_empty_keeps_the_default(
    tmp_path: Path, name: str, field: str
) -> None:
    assert getattr(load_settings({name: "ocr_page_v1"}, tmp_path), field) == "ocr_page_v1"
    assert getattr(load_settings({name: ""}, tmp_path), field) == getattr(
        load_settings({}, tmp_path), field
    )


@pytest.mark.parametrize("name", INPUT_LIMIT_VARIABLES)
@pytest.mark.parametrize("value", ["999", "2000001", "10", "-5", "1.5", "lots"])
def test_input_limit_outside_1000_to_2000000_is_rejected(
    tmp_path: Path, name: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


@pytest.mark.parametrize(
    ("name", "field"),
    [
        ("ESGCHECK_CATALOGUE_MAX_INPUT_CHARS", "catalogue_max_input_chars"),
        ("ESGCHECK_PERIMETER_MAX_INPUT_CHARS", "perimeter_max_input_chars"),
    ],
)
@pytest.mark.parametrize("value", ["1000", "2000000", "5000"])
def test_input_limit_inside_the_range_is_accepted(
    tmp_path: Path, name: str, field: str, value: str
) -> None:
    assert getattr(load_settings({name: value}, tmp_path), field) == int(value)


@pytest.mark.parametrize(
    "prompt",
    ["catalogue_card_v1", "catalogue_company_v1", "catalogue_file_name_v1", "perimeter_v1"],
)
def test_default_catalogue_prompt_files_exist(prompt: str) -> None:
    assert load_prompt(prompt).text.strip()


def test_objective_parsing_defaults_without_any_override(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path)

    assert settings.objective_parse_prompt_version == "objective_parse_v2"
    assert settings.objectives_split_prompt_version == "objectives_split_v1"
    assert settings.objectives_max_input_chars == 60_000
    assert settings.keyword_languages == ("en", "nl", "fr")
    assert settings.default_data_years == (2024, 2025)
    assert settings.jev_question_max_chars == 300


def test_lists_are_read_from_the_environment(tmp_path: Path) -> None:
    env = {"ESGCHECK_KEYWORD_LANGUAGES": "en, de", "ESGCHECK_DEFAULT_DATA_YEARS": "2023,2022"}

    settings = load_settings(env, tmp_path)

    assert settings.keyword_languages == ("en", "de")
    assert settings.default_data_years == (2022, 2023)


@pytest.mark.parametrize("value", ["en,dutch", "en,nl,en", "EN", "e", "en,,fr", "en,é1", ","])
def test_keyword_languages_must_be_distinct_two_letter_codes(tmp_path: Path, value: str) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_KEYWORD_LANGUAGES"):
        load_settings({"ESGCHECK_KEYWORD_LANGUAGES": value}, tmp_path)


@pytest.mark.parametrize(
    "value", ["2024,25", "2024,2024", "1899", "2101", "twenty", "2024,", "2024.5", "+2024"]
)
def test_default_data_years_must_be_distinct_years(tmp_path: Path, value: str) -> None:
    with pytest.raises(SettingsError, match="ESGCHECK_DEFAULT_DATA_YEARS"):
        load_settings({"ESGCHECK_DEFAULT_DATA_YEARS": value}, tmp_path)


def test_default_data_years_at_the_ends_of_the_range_are_accepted(tmp_path: Path) -> None:
    settings = load_settings({"ESGCHECK_DEFAULT_DATA_YEARS": "2100,1900"}, tmp_path)

    assert settings.default_data_years == (1900, 2100)


@pytest.mark.parametrize(
    "name",
    ["ESGCHECK_OBJECTIVE_PARSE_PROMPT_VERSION", "ESGCHECK_OBJECTIVES_SPLIT_PROMPT_VERSION"],
)
@pytest.mark.parametrize("value", ["objective_parse_v99", "../secret"])
def test_unknown_objective_prompt_version_is_rejected(
    tmp_path: Path, name: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS", "999"),
        ("ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS", "2000001"),
        ("ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS", "many"),
        ("ESGCHECK_JEV_QUESTION_MAX_CHARS", "19"),
        ("ESGCHECK_JEV_QUESTION_MAX_CHARS", "2001"),
        ("ESGCHECK_JEV_QUESTION_MAX_CHARS", "5"),
    ],
)
def test_objective_limit_outside_its_range_is_rejected(
    tmp_path: Path, name: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


def test_objective_limits_and_prompts_are_read_from_the_environment(tmp_path: Path) -> None:
    env = {
        "ESGCHECK_OBJECTIVES_MAX_INPUT_CHARS": "1000",
        "ESGCHECK_JEV_QUESTION_MAX_CHARS": "20",
        "ESGCHECK_OBJECTIVE_PARSE_PROMPT_VERSION": "ocr_page_v1",
        "ESGCHECK_OBJECTIVES_SPLIT_PROMPT_VERSION": "ocr_page_v1",
    }

    settings = load_settings(env, tmp_path)

    assert settings.objectives_max_input_chars == 1000
    assert settings.jev_question_max_chars == 20
    assert settings.objective_parse_prompt_version == "ocr_page_v1"
    assert settings.objectives_split_prompt_version == "ocr_page_v1"


@pytest.mark.parametrize("prompt", ["objective_parse_v2", "objectives_split_v1"])
def test_default_objective_prompt_files_exist(prompt: str) -> None:
    assert load_prompt(prompt).text.strip()


def test_spend_limits_and_prices_defaults(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path)

    assert settings.max_model_requests == 500
    assert settings.max_run_cost_usd == 5.0
    assert settings.model_input_usd_per_mtok == 2.0
    assert settings.model_output_usd_per_mtok == 10.0
    assert settings.ocr_input_usd_per_mtok == 0.1
    assert settings.ocr_output_usd_per_mtok == 0.5


def test_spend_limits_and_prices_can_be_overridden(tmp_path: Path) -> None:
    env = {
        "ESGCHECK_MAX_MODEL_REQUESTS": "0",
        "ESGCHECK_MAX_RUN_COST_USD": "0.25",
        "ESGCHECK_MODEL_INPUT_USD_PER_MTOK": "3",
        "ESGCHECK_MODEL_OUTPUT_USD_PER_MTOK": "20",
        "ESGCHECK_OCR_INPUT_USD_PER_MTOK": "0",
        "ESGCHECK_OCR_OUTPUT_USD_PER_MTOK": "1.5",
    }

    settings = load_settings(env, tmp_path)

    assert settings.max_model_requests == 0
    assert settings.max_run_cost_usd == 0.25
    assert settings.model_input_usd_per_mtok == 3.0
    assert settings.model_output_usd_per_mtok == 20.0
    assert settings.ocr_input_usd_per_mtok == 0.0
    assert settings.ocr_output_usd_per_mtok == 1.5


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ESGCHECK_MAX_MODEL_REQUESTS", "-1"),
        ("ESGCHECK_MAX_MODEL_REQUESTS", "2.5"),
        ("ESGCHECK_MAX_RUN_COST_USD", "nan"),
        ("ESGCHECK_MAX_RUN_COST_USD", "inf"),
        ("ESGCHECK_MAX_RUN_COST_USD", "-0.01"),
        ("ESGCHECK_MODEL_INPUT_USD_PER_MTOK", "-2"),
        ("ESGCHECK_MODEL_OUTPUT_USD_PER_MTOK", "$10"),
        ("ESGCHECK_OCR_INPUT_USD_PER_MTOK", "free"),
        ("ESGCHECK_OCR_OUTPUT_USD_PER_MTOK", "1,5"),
    ],
)
def test_bad_spend_setting_is_rejected(tmp_path: Path, name: str, value: str) -> None:
    with pytest.raises(SettingsError, match=name):
        load_settings({name: value}, tmp_path)


def test_evidence_search_defaults(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path)

    assert (
        settings.jev_absence_threshold,
        settings.estimate_window_chars,
        settings.evidence_max_dataroom_chars,
        settings.evidence_max_tokens,
        settings.evidence_timeout_seconds,
        settings.evidence_effort,
        settings.absence_batch_chars,
        settings.reread_max_input_chars,
        settings.jev_max_state_chars,
        settings.jev_max_request_chars,
    ) == (0.3, 200, 1_200_000, 24_000, 600, "high", 60_000, 200_000, 60_000, 150_000)
    assert (
        settings.jev_input_usd_per_mtok,
        settings.model_cache_write_usd_per_mtok,
        settings.model_cache_read_usd_per_mtok,
    ) == (0.042, 2.50, 0.10)
    assert {"schatting", "estimate", "estimation", "ongeveer"} <= set(settings.estimate_markers)


def test_estimate_markers_can_be_replaced(tmp_path: Path) -> None:
    settings = load_settings({"ESGCHECK_ESTIMATE_MARKERS": " guess, ruw ,"}, tmp_path)

    assert settings.estimate_markers == ("guess", "ruw")


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("ESGCHECK_JEV_ABSENCE_THRESHOLD", "2"),
        ("ESGCHECK_ESTIMATE_WINDOW_CHARS", "0"),
        ("ESGCHECK_EVIDENCE_MAX_DATAROOM_CHARS", "0"),
        ("ESGCHECK_EVIDENCE_MAX_TOKENS", "0"),
        ("ESGCHECK_EVIDENCE_TIMEOUT_SECONDS", "0"),
        ("ESGCHECK_EVIDENCE_EFFORT", "extreme"),
        ("ESGCHECK_ABSENCE_BATCH_CHARS", "many"),
        ("ESGCHECK_REREAD_MAX_INPUT_CHARS", "0"),
        ("ESGCHECK_JEV_MAX_STATE_CHARS", "0"),
        ("ESGCHECK_JEV_MAX_REQUEST_CHARS", "1.5"),
        ("ESGCHECK_JEV_INPUT_USD_PER_MTOK", "-1"),
        ("ESGCHECK_MODEL_CACHE_WRITE_USD_PER_MTOK", "inf"),
        ("ESGCHECK_MODEL_CACHE_READ_USD_PER_MTOK", "x"),
        ("ESGCHECK_ESTIMATE_MARKERS", ","),
    ],
)
def test_a_bad_evidence_setting_names_its_variable(
    tmp_path: Path, variable: str, value: str
) -> None:
    with pytest.raises(SettingsError, match=variable):
        load_settings({variable: value}, tmp_path)
