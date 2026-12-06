import dataclasses
from pathlib import Path

from esgcheck.settings import Settings, load_settings

EXAMPLE = Path(__file__).resolve().parent.parent / ".env.example"


def test_copied_example_leaves_both_keys_not_available(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")

    settings = load_settings({}, tmp_path)

    assert settings.anthropic_api_key is None
    assert settings.typesafe_api_key is None
    assert settings.warnings == ()
    assert settings == Settings()


def test_uncommented_overrides_in_the_example_equal_the_defaults(tmp_path: Path) -> None:
    lines = EXAMPLE.read_text(encoding="utf-8").splitlines()
    uncommented = [line[2:] for line in lines if line.startswith("# ESGCHECK_")]
    (tmp_path / ".env").write_text("\n".join(uncommented) + "\n", encoding="utf-8")

    settings = load_settings({}, tmp_path)

    assert settings == Settings()


def test_example_has_an_override_for_every_tunable_setting() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    keys = {"anthropic_api_key", "typesafe_api_key", "warnings"}
    tunable = [field.name for field in dataclasses.fields(Settings) if field.name not in keys]

    for name in tunable:
        assert f"# ESGCHECK_{name.upper()}=" in text
