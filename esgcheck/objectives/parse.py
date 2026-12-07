"""The objectives step: split the file, parse each objective with the model and report."""

import logging
from dataclasses import replace

from esgcheck.documents import NO_KEY
from esgcheck.log import log_cause, stage_logger
from esgcheck.model.client import ModelClient, Unavailable
from esgcheck.model.prompts import load_prompt
from esgcheck.objectives.answer import Sources, build_parse, check_answer, plain_decimal
from esgcheck.objectives.model import Condition, Logic, Objective, ObjectivesFile, Parse
from esgcheck.objectives.schema import parse_schema
from esgcheck.objectives.split import split_objectives
from esgcheck.settings import Settings


def read_objectives(
    text: str, settings: Settings, model: ModelClient, logger: logging.Logger
) -> ObjectivesFile:
    """The objectives of a file, each parsed or marked unavailable with the cause; never raises."""
    calls, cached = model.calls, model.cached
    found = split_objectives(text, settings, model, logger)
    prompt = load_prompt(settings.objective_parse_prompt_version)
    languages = settings.keyword_languages
    schema = parse_schema(languages, settings.jev_question_max_chars)

    def parse(objective: Objective) -> Objective:
        request = _request_text(objective, found, settings)
        if len(request) > settings.objectives_max_input_chars:
            cause = (
                f"the request has {len(request)} characters, "
                "over the limit objectives_max_input_chars"
            )
            return replace(objective, cause=cause)
        sources = Sources(objective.number, objective.text, found.counting_rules, found.definitions)
        result = model.ask_json(
            prompt,
            request,
            schema,
            lambda value: check_answer(value, sources, languages, settings.jev_question_max_chars),
            structured=False,
        )
        if isinstance(result, Unavailable):
            return replace(objective, cause=result.reason)
        return replace(objective, status="parsed", parse=build_parse(result.value, languages))

    objectives = tuple(model.map_parallel(parse, found.objectives))
    result = replace(found, objectives=objectives)
    _warn(objectives, logger)
    _report(result, model.calls - calls, model.cached - cached, logger)
    return result


def _request_text(objective: Objective, found: ObjectivesFile, settings: Settings) -> str:
    """One block per source a quote may name, so the model can name it."""
    return "\n".join(
        (
            "== objective ==",
            objective.text,
            "== counting_rules ==",
            found.counting_rules,
            "== definitions ==",
            found.definitions,
            f"keyword languages: {', '.join(settings.keyword_languages)}",
        )
    )


def _warn(objectives: tuple[Objective, ...], logger: logging.Logger) -> None:
    if any(objective.cause == NO_KEY for objective in objectives):  # one line, not one each
        logger.warning("the objectives were not parsed: %s", NO_KEY)
    for objective in objectives:
        if objective.cause and objective.cause != NO_KEY:
            log_cause(
                stage_logger(logger, objective=objective.number),
                objective.cause,
                "the objective was not parsed: %s",
                objective.cause,
            )


def _report(result: ObjectivesFile, calls: int, cached: int, logger: logging.Logger) -> None:
    parsed = sum(objective.status == "parsed" for objective in result.objectives)
    logger.info(
        "objectives: found %d, parsed %d, unavailable %d, years %s, split %s, calls %d, cached %d",
        len(result.objectives),
        parsed,
        len(result.objectives) - parsed,
        ", ".join(str(year) for year in result.data_years),
        result.split_method,
        calls,
        cached,
    )
    for objective in result.objectives:
        if objective.parse is not None:
            of_objective = stage_logger(logger, objective=objective.number)
            for line in _parse_lines(objective.parse):
                of_objective.info("%s", " ".join(line.split()))  # model text stays on its line


def _parse_lines(parse: Parse) -> list[str]:
    rule = parse.reading
    reading = f"reading {rule.kind}"
    if rule.month is not None and rule.day is not None:
        reading += f" {rule.day:02}-{rule.month:02} of year +{rule.year_offset}"
    numeric = sum(condition.kind == "numeric" for condition in parse.conditions)
    summary = (
        f"{reading}, conditions {len(parse.conditions)} "
        f"(numeric {numeric}, semantic {len(parse.conditions) - numeric}), "
        f"logic {_logic_text(parse.logic)}"
    )
    return [summary, *(_condition_line(condition) for condition in parse.conditions)]


def _logic_text(logic: Logic) -> str:
    items = (item if isinstance(item, str) else _logic_text(item) for item in logic.items)
    return f"{logic.op}({', '.join(items)})"


def _condition_line(condition: Condition) -> str:
    line = f"condition {condition.id} {condition.kind}"
    if condition.numeric is None:
        line += f": {condition.statement.rstrip(' .')}"
    else:
        spec = condition.numeric
        line += (
            f" {spec.kind}: {spec.quantity} {spec.comparator} "
            f"{plain_decimal(spec.threshold)} {spec.unit}"
        )
        if spec.denominator:
            line += f", of {spec.denominator}"
    if condition.deadline is not None:
        due = condition.deadline
        line += f", by {due.day:02}-{due.month:02} of year +{due.year_offset}"
    if condition.external_norms:
        line += f", norms: {'; '.join(norm.name for norm in condition.external_norms)}"
    return line
