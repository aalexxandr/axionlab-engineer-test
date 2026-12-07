"""The parse prompt: its worked example must satisfy the code that checks real answers."""

import json
import re

from esgcheck.model.prompts import load_prompt
from esgcheck.objectives.answer import Sources, build_parse, check_answer
from esgcheck.settings import Settings


def test_the_example_in_the_parse_prompt_passes_the_check() -> None:
    settings = Settings()
    prompt = load_prompt(settings.objective_parse_prompt_version).text
    request = re.search(r"Input:\n\n```\n(.*?)\n```", prompt, re.DOTALL)
    answer = re.search(r"Answer:\n\n```json\n(.*?)\n```", prompt, re.DOTALL)
    assert request is not None
    assert answer is not None
    _, objective, counting_rules, definitions = re.split(r"== \w+ ==\n", request.group(1))
    value = json.loads(answer.group(1))
    sources = Sources(value["number"], objective, counting_rules, definitions)

    problems = check_answer(
        value, sources, settings.keyword_languages, settings.jev_question_max_chars
    )

    assert problems == []
    assert build_parse(value, settings.keyword_languages).conditions
