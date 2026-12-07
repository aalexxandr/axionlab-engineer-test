"""Settings: defaults for models, thresholds and caps, with ESGCHECK_* overrides."""

import io
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

_PREFIX = "ESGCHECK_"
_ANTHROPIC_KEY = "ANTHROPIC_API_KEY"
_TYPESAFE_KEY = "TYPESAFE_API_KEY"
_JEV_VERSION = re.compile(r"jev-\d+\.\d+\.\d+", re.ASCII)
_JEV_ALIAS = re.compile(r"jev-[a-z]+", re.ASCII)
_PROMPT_NAME = re.compile(r"[A-Za-z0-9_]+", re.ASCII)
_LANGUAGE = re.compile(r"[a-z]{2}", re.ASCII)
_YEAR = re.compile(r"\d{4}", re.ASCII)
FIRST_YEAR = 1900
LAST_YEAR = 2100
PROMPT_DIR = Path(__file__).parent / "prompts"
_EFFORTS = ("low", "medium", "high", "xhigh", "max")


class SettingsError(ValueError):
    """A setting has a value that cannot be used."""


@dataclass(frozen=True, repr=False)
class Secret:
    """An API key. Its text form never shows the value."""

    value: str

    def __repr__(self) -> str:
        return "Secret(***)"

    __str__ = __repr__


@dataclass(frozen=True)
class Settings:
    model_id: str = "claude-sonnet-5-5"
    ocr_model_id: str = "claude-haiku-5-5"
    jev_version: str = "jev-1.14.0"
    jev_upper_threshold: float = 0.7
    jev_lower_threshold: float = 0.3
    candidate_cap: int = 15
    absence_confidence_cap: float = 0.75
    no_jev_confidence_cap: float = 0.6
    cache_dir: Path = Path(".cache")
    max_parallel_requests: int = 4
    scan_dpi: int = 200
    scan_min_chars: int = 20
    scan_max_image_bytes: int = 7_000_000
    scan_max_edge: int = 8000
    ocr_prompt_version: str = "ocr_page_v2"
    catalogue_card_prompt_version: str = "catalogue_card_v1"
    catalogue_company_prompt_version: str = "catalogue_company_v1"
    catalogue_file_name_prompt_version: str = "catalogue_file_name_v1"
    perimeter_prompt_version: str = "perimeter_v1"
    catalogue_max_input_chars: int = 120_000
    perimeter_max_input_chars: int = 400_000
    objective_parse_prompt_version: str = "objective_parse_v2"
    objectives_split_prompt_version: str = "objectives_split_v1"
    objectives_max_input_chars: int = 60_000
    keyword_languages: tuple[str, ...] = ("en", "nl", "fr")
    default_data_years: tuple[int, ...] = (2024, 2025)
    jev_question_max_chars: int = 300
    jev_absence_threshold: float = 0.3  # a document at or above it is read again
    jev_max_state_chars: int = 60_000  # the largest document slice of one Jev request
    jev_max_request_chars: int = 150_000  # the slice and its questions together
    estimate_markers: tuple[str, ...] = (
        "schatting",
        "geschat",
        "raming",
        "estimate",
        "estimated",
        "estimation",
        "management estimate",
        "approx",
        "ongeveer",
        "estimé",
        "estimée",
    )
    estimate_window_chars: int = 200  # how far around a quote an estimate word counts
    evidence_max_dataroom_chars: int = 1_200_000
    evidence_max_tokens: int = 24_000
    evidence_timeout_seconds: int = 600
    evidence_effort: str = "high"
    absence_batch_chars: int = 60_000
    reread_max_input_chars: int = 200_000
    evidence_candidates_prompt_version: str = "evidence_candidates_v1"
    evidence_extract_prompt_version: str = "evidence_extract_v1"
    absence_scan_prompt_version: str = "absence_scan_v1"
    model_max_retries: int = 3
    model_max_tokens: int = 8192
    model_timeout_seconds: int = 120
    max_model_requests: int = 500  # per run, retries included
    max_run_cost_usd: float = 5.0  # per run, estimated from the prices below
    model_input_usd_per_mtok: float = 2.0  # US dollars per million tokens of the main model
    model_output_usd_per_mtok: float = 10.0
    ocr_input_usd_per_mtok: float = 0.1  # the same for the scan model
    ocr_output_usd_per_mtok: float = 0.5
    model_cache_write_usd_per_mtok: float = 2.50  # the main model's prompt cache
    model_cache_read_usd_per_mtok: float = 0.10
    jev_input_usd_per_mtok: float = 0.042
    anthropic_api_key: Secret | None = None
    typesafe_api_key: Secret | None = None
    warnings: tuple[str, ...] = ()


def _override(env: Mapping[str, str], field: str) -> tuple[str, str] | None:
    """Return (variable name, value) when the override is set and not empty."""
    variable = _PREFIX + field.upper()
    value = env.get(variable)
    if not value:
        return None
    return variable, value


def _text(env: Mapping[str, str], field: str, default: str) -> str:
    found = _override(env, field)
    return default if found is None else found[1]


def _jev_version(env: Mapping[str, str], default: str) -> str:
    found = _override(env, "jev_version")
    if found is None:
        return default
    variable, raw = found
    if not _JEV_VERSION.fullmatch(raw):
        message = f"{variable} must be a pinned version such as jev-1.14.0, got {raw!r}"
        if _JEV_ALIAS.fullmatch(raw):
            message += " (moving aliases like jev-latest are not allowed)"
        raise SettingsError(message)
    return raw


def _count(
    env: Mapping[str, str],
    field: str,
    default: int,
    *,
    minimum: int = 1,
    maximum: int | None = None,
) -> int:
    found = _override(env, field)
    if found is None:
        return default
    variable, raw = found
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{variable} must be a whole number, got {raw!r}") from None
    if value < minimum:
        raise SettingsError(f"{variable} must be at least {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise SettingsError(f"{variable} must be at most {maximum}, got {value}")
    return value


def _prompt_version(env: Mapping[str, str], field: str, default: str) -> str:
    found = _override(env, field)
    if found is None:
        return default
    variable, raw = found
    if not _PROMPT_NAME.fullmatch(raw) or not (PROMPT_DIR / f"{raw}.md").is_file():
        raise SettingsError(f"{variable} must name an existing prompt file, got {raw!r}")
    return raw


def _number(env: Mapping[str, str], field: str) -> tuple[str, float] | None:
    """(variable name, value) of an override that is a number, or None when there is none."""
    found = _override(env, field)
    if found is None:
        return None
    variable, raw = found
    try:
        return variable, float(raw)
    except ValueError:
        raise SettingsError(f"{variable} must be a number, got {raw!r}") from None


def _probability(env: Mapping[str, str], field: str, default: float) -> float:
    found = _number(env, field)
    if found is None:
        return default
    variable, value = found
    if not 0.0 <= value <= 1.0:
        raise SettingsError(f"{variable} must be between 0 and 1, got {value}")
    return value


def _amount(env: Mapping[str, str], field: str, default: float) -> float:
    """A sum of money or a price: a finite number of zero or more."""
    found = _number(env, field)
    if found is None:
        return default
    variable, value = found
    if not math.isfinite(value) or value < 0:
        raise SettingsError(f"{variable} must be a finite number of zero or more, got {value}")
    return value


def _items(raw: str) -> list[str]:
    """The comma-separated items of an override, without surrounding spaces."""
    return [item.strip() for item in raw.split(",")]


def _distinct_items(raw: str, pattern: re.Pattern[str]) -> list[str] | None:
    """The items of a list override, or None when one does not match or is repeated."""
    items = _items(raw)
    if len(set(items)) != len(items) or not all(pattern.fullmatch(item) for item in items):
        return None
    return items


def _languages(env: Mapping[str, str], field: str, default: tuple[str, ...]) -> tuple[str, ...]:
    found = _override(env, field)
    if found is None:
        return default
    variable, raw = found
    items = _distinct_items(raw, _LANGUAGE)
    if items is None:
        raise SettingsError(
            f"{variable} must be distinct two-letter lower-case language codes "
            f"separated by commas, got {raw!r}"
        )
    return tuple(items)


def _years(env: Mapping[str, str], field: str, default: tuple[int, ...]) -> tuple[int, ...]:
    found = _override(env, field)
    if found is None:
        return default
    variable, raw = found
    items = _distinct_items(raw, _YEAR)
    years = sorted(int(item) for item in items or ())
    if not years or years[0] < FIRST_YEAR or years[-1] > LAST_YEAR:
        raise SettingsError(
            f"{variable} must be distinct years from {FIRST_YEAR} to {LAST_YEAR} "
            f"separated by commas, got {raw!r}"
        )
    return tuple(years)


def _effort(env: Mapping[str, str], field: str, default: str) -> str:
    found = _override(env, field)
    if found is None:
        return default
    variable, raw = found
    if raw not in _EFFORTS:
        raise SettingsError(f"{variable} must be one of {', '.join(_EFFORTS)}, got {raw!r}")
    return raw


def _words(env: Mapping[str, str], field: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """A list of words or phrases separated by commas."""
    found = _override(env, field)
    if found is None:
        return default
    variable, raw = found
    words = tuple(item for item in _items(raw) if item)
    if not words:
        raise SettingsError(f"{variable} must name at least one word, got {raw!r}")
    return words


def _read_dotenv(cwd: Path) -> str:
    """The text of `.env` in `cwd`, or an empty text when there is no such file."""
    path = cwd / ".env"
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise SettingsError(f"{path} is not valid UTF-8 text") from None


def _merged_environment(env: Mapping[str, str], dotenv_text: str) -> dict[str, str]:
    """The `.env` text under the given environment; empty values count as missing."""
    from_file = dotenv_values(stream=io.StringIO(dotenv_text), interpolate=False)
    merged = {name: value for name, value in from_file.items() if value}
    merged.update({name: value for name, value in env.items() if value})
    return merged


def _dotenv_warnings(dotenv_text: str) -> tuple[str, ...]:
    """Name the lines of `.env` that have no `=`. Only line numbers are reported, never content."""
    warnings = []
    for number, line in enumerate(dotenv_text.splitlines(), start=1):
        text = line.strip()
        if text and not text.startswith("#") and "=" not in text:
            warnings.append(f".env line {number} was ignored: it has no variable name and '='")
    return tuple(warnings)


def _secret(env: Mapping[str, str], name: str) -> Secret | None:
    value = env.get(name)
    return Secret(value) if value else None


def load_settings(process_env: Mapping[str, str], cwd: Path) -> Settings:
    dotenv_text = _read_dotenv(cwd)
    env = _merged_environment(process_env, dotenv_text)
    defaults = Settings()
    upper = _probability(env, "jev_upper_threshold", defaults.jev_upper_threshold)
    lower = _probability(env, "jev_lower_threshold", defaults.jev_lower_threshold)
    if lower >= upper:
        raise SettingsError(
            f"the lower threshold must be below the upper threshold (lower {lower}, upper {upper})"
        )
    return Settings(
        model_id=_text(env, "model_id", defaults.model_id),
        ocr_model_id=_text(env, "ocr_model_id", defaults.ocr_model_id),
        jev_version=_jev_version(env, defaults.jev_version),
        jev_upper_threshold=upper,
        jev_lower_threshold=lower,
        candidate_cap=_count(env, "candidate_cap", defaults.candidate_cap),
        absence_confidence_cap=_probability(
            env, "absence_confidence_cap", defaults.absence_confidence_cap
        ),
        no_jev_confidence_cap=_probability(
            env, "no_jev_confidence_cap", defaults.no_jev_confidence_cap
        ),
        cache_dir=Path(_text(env, "cache_dir", str(defaults.cache_dir))),
        max_parallel_requests=_count(env, "max_parallel_requests", defaults.max_parallel_requests),
        scan_dpi=_count(env, "scan_dpi", defaults.scan_dpi, minimum=72, maximum=600),
        scan_min_chars=_count(env, "scan_min_chars", defaults.scan_min_chars, minimum=0),
        scan_max_image_bytes=_count(
            env,
            "scan_max_image_bytes",
            defaults.scan_max_image_bytes,
            minimum=10_000,
            maximum=7_500_000,
        ),
        scan_max_edge=_count(
            env, "scan_max_edge", defaults.scan_max_edge, minimum=500, maximum=8000
        ),
        ocr_prompt_version=_prompt_version(env, "ocr_prompt_version", defaults.ocr_prompt_version),
        catalogue_card_prompt_version=_prompt_version(
            env, "catalogue_card_prompt_version", defaults.catalogue_card_prompt_version
        ),
        catalogue_company_prompt_version=_prompt_version(
            env, "catalogue_company_prompt_version", defaults.catalogue_company_prompt_version
        ),
        catalogue_file_name_prompt_version=_prompt_version(
            env, "catalogue_file_name_prompt_version", defaults.catalogue_file_name_prompt_version
        ),
        perimeter_prompt_version=_prompt_version(
            env, "perimeter_prompt_version", defaults.perimeter_prompt_version
        ),
        catalogue_max_input_chars=_count(
            env,
            "catalogue_max_input_chars",
            defaults.catalogue_max_input_chars,
            minimum=1000,
            maximum=2_000_000,
        ),
        perimeter_max_input_chars=_count(
            env,
            "perimeter_max_input_chars",
            defaults.perimeter_max_input_chars,
            minimum=1000,
            maximum=2_000_000,
        ),
        objective_parse_prompt_version=_prompt_version(
            env, "objective_parse_prompt_version", defaults.objective_parse_prompt_version
        ),
        objectives_split_prompt_version=_prompt_version(
            env, "objectives_split_prompt_version", defaults.objectives_split_prompt_version
        ),
        objectives_max_input_chars=_count(
            env,
            "objectives_max_input_chars",
            defaults.objectives_max_input_chars,
            minimum=1000,
            maximum=2_000_000,
        ),
        jev_question_max_chars=_count(
            env,
            "jev_question_max_chars",
            defaults.jev_question_max_chars,
            minimum=20,
            maximum=2000,
        ),
        jev_absence_threshold=_probability(
            env, "jev_absence_threshold", defaults.jev_absence_threshold
        ),
        estimate_markers=_words(env, "estimate_markers", defaults.estimate_markers),
        estimate_window_chars=_count(env, "estimate_window_chars", defaults.estimate_window_chars),
        evidence_effort=_effort(env, "evidence_effort", defaults.evidence_effort),
        evidence_max_dataroom_chars=_count(
            env, "evidence_max_dataroom_chars", defaults.evidence_max_dataroom_chars
        ),
        evidence_max_tokens=_count(env, "evidence_max_tokens", defaults.evidence_max_tokens),
        evidence_timeout_seconds=_count(
            env, "evidence_timeout_seconds", defaults.evidence_timeout_seconds
        ),
        absence_batch_chars=_count(env, "absence_batch_chars", defaults.absence_batch_chars),
        reread_max_input_chars=_count(
            env, "reread_max_input_chars", defaults.reread_max_input_chars
        ),
        jev_max_state_chars=_count(env, "jev_max_state_chars", defaults.jev_max_state_chars),
        jev_max_request_chars=_count(env, "jev_max_request_chars", defaults.jev_max_request_chars),
        evidence_candidates_prompt_version=_prompt_version(
            env,
            "evidence_candidates_prompt_version",
            defaults.evidence_candidates_prompt_version,
        ),
        evidence_extract_prompt_version=_prompt_version(
            env, "evidence_extract_prompt_version", defaults.evidence_extract_prompt_version
        ),
        absence_scan_prompt_version=_prompt_version(
            env, "absence_scan_prompt_version", defaults.absence_scan_prompt_version
        ),
        keyword_languages=_languages(env, "keyword_languages", defaults.keyword_languages),
        default_data_years=_years(env, "default_data_years", defaults.default_data_years),
        model_max_retries=_count(env, "model_max_retries", defaults.model_max_retries, minimum=0),
        model_max_tokens=_count(
            env, "model_max_tokens", defaults.model_max_tokens, minimum=256, maximum=64000
        ),
        model_timeout_seconds=_count(
            env,
            "model_timeout_seconds",
            defaults.model_timeout_seconds,
            minimum=5,
            maximum=3600,
        ),
        max_model_requests=_count(
            env, "max_model_requests", defaults.max_model_requests, minimum=0
        ),
        max_run_cost_usd=_amount(env, "max_run_cost_usd", defaults.max_run_cost_usd),
        model_input_usd_per_mtok=_amount(
            env, "model_input_usd_per_mtok", defaults.model_input_usd_per_mtok
        ),
        model_output_usd_per_mtok=_amount(
            env, "model_output_usd_per_mtok", defaults.model_output_usd_per_mtok
        ),
        ocr_input_usd_per_mtok=_amount(
            env, "ocr_input_usd_per_mtok", defaults.ocr_input_usd_per_mtok
        ),
        ocr_output_usd_per_mtok=_amount(
            env, "ocr_output_usd_per_mtok", defaults.ocr_output_usd_per_mtok
        ),
        model_cache_write_usd_per_mtok=_amount(
            env, "model_cache_write_usd_per_mtok", defaults.model_cache_write_usd_per_mtok
        ),
        model_cache_read_usd_per_mtok=_amount(
            env, "model_cache_read_usd_per_mtok", defaults.model_cache_read_usd_per_mtok
        ),
        jev_input_usd_per_mtok=_amount(
            env, "jev_input_usd_per_mtok", defaults.jev_input_usd_per_mtok
        ),
        anthropic_api_key=_secret(env, _ANTHROPIC_KEY),
        typesafe_api_key=_secret(env, _TYPESAFE_KEY),
        warnings=_dotenv_warnings(dotenv_text),
    )
