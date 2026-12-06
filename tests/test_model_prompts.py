from pathlib import Path

import pytest

from esgcheck.model.prompts import Prompt, PromptError, load_prompt


def test_the_prompt_is_read_from_its_versioned_file(tmp_path: Path) -> None:
    (tmp_path / "demo_v1.md").write_text("Read the page.\n", encoding="utf-8")

    assert load_prompt("demo_v1", tmp_path) == Prompt("demo_v1", "Read the page.\n")


def test_the_shipped_ocr_prompt_exists() -> None:
    prompt = load_prompt("ocr_page_v2")

    assert prompt.version == "ocr_page_v2"
    assert prompt.text.strip()


@pytest.mark.parametrize("version", ["../secret", "a/b", "", "a b", "v1.md"])
def test_a_version_that_is_not_a_plain_name_is_refused(tmp_path: Path, version: str) -> None:
    with pytest.raises(PromptError):
        load_prompt(version, tmp_path)


def test_a_missing_prompt_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(PromptError, match="nothing_v1"):
        load_prompt("nothing_v1", tmp_path)


def test_the_ocr_prompt_tells_the_model_to_read_a_rotated_page_without_comment() -> None:
    text = load_prompt("ocr_page_v2").text.lower()

    assert "rotated or upside down" in text
    assert "correct orientation" in text
    assert "do not mention the rotation" in text
    assert "do not repeat lines" in text


def test_the_previous_ocr_prompt_version_stays_available_for_old_cache_entries() -> None:
    assert load_prompt("ocr_page_v1").text.strip()
