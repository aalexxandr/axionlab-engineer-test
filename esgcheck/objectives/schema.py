"""The JSON schema of a parse answer, and the check that an answer has its shape.

The shape is checked here, so the later checks can rely on the types. The logic tree is written
out to a fixed depth, which keeps the schema free of recursion.
"""

from collections.abc import Mapping, Sequence
from typing import Any, get_args

from esgcheck.objectives.model import (
    Comparator,
    ConditionKind,
    Operator,
    QuantityKind,
    QuestionKind,
    ReadingKind,
    ReadingSource,
    Source,
)

Schema = dict[str, Any]

LOGIC_DEPTH = 4

_STRING: Schema = {"type": "string"}
_INTEGER: Schema = {"type": "integer"}
_NULL: Schema = {"type": "null"}
_STRINGS: Schema = {"type": "array", "items": _STRING}


def _object(**properties: Schema) -> Schema:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _array(items: Schema) -> Schema:
    return {"type": "array", "items": items}


def _one_of(alias: object) -> Schema:
    """One of the values of a `Literal` type of the model."""
    return {"type": "string", "enum": list(get_args(alias))}


def _or_null(schema: Schema) -> Schema:
    return {"anyOf": [schema, _NULL]}


def _logic(depth: int) -> Schema:
    items = _STRING if depth == 1 else {"anyOf": [_STRING, _logic(depth - 1)]}
    return _object(op=_one_of(Operator), items=_array(items))


_MAYBE_INTEGER: Schema = {"type": ["integer", "null"]}
_QUOTE = {"source": _one_of(Source), "quote": _STRING}


def parse_schema(languages: Sequence[str], max_question_chars: int | None = None) -> Schema:
    """The schema of one objective's answer, with a keyword list for each language.

    A question limit is stated for the model; the answer check is what enforces it.
    """
    numeric = _object(
        quantity=_STRING,
        kind=_one_of(QuantityKind),
        comparator=_one_of(Comparator),
        threshold={"type": "number"},
        threshold_text=_STRING,
        unit=_STRING,
        numerator=_STRING,
        denominator={"type": ["string", "null"]},
    )
    deadline = _object(month=_INTEGER, day=_INTEGER, year_offset=_INTEGER, **_QUOTE)
    condition = _object(
        id=_STRING,
        type=_one_of(ConditionKind),
        statement=_STRING,
        numeric=_or_null(numeric),
        deadline=_or_null(deadline),
        evidence_items=_STRINGS,
        definitions=_STRINGS,
        external_norms=_array(_object(name=_STRING, used_for=_STRING)),
        keywords=_object(**{language: _STRINGS for language in languages}),
        **_QUOTE,
    )
    item = _object(
        id=_STRING,
        document_type=_STRING,
        elements=_array(_object(id=_STRING, text=_STRING)),
    )
    question_text = _STRING
    if max_question_chars is not None:
        question_text = {**_STRING, "maxLength": max_question_chars}
    return _object(
        number=_STRING,
        title=_STRING,
        reading=_object(
            kind=_one_of(ReadingKind),
            month=_MAYBE_INTEGER,
            day=_MAYBE_INTEGER,
            year_offset=_MAYBE_INTEGER,
            source=_one_of(ReadingSource),
            quote=_STRING,
        ),
        conditions=_array(condition),
        logic=_logic(LOGIC_DEPTH),
        evidence=_object(items=_array(item), **_QUOTE),
        questions=_array(_object(kind=_one_of(QuestionKind), target=_STRING, text=question_text)),
        reference_codes=_array(_object(code=_STRING, **_QUOTE)),
        special_cases=_array(_object(text=_STRING, **_QUOTE)),
    )


def _is_type(value: object, name: str) -> bool:
    if name == "null":
        return value is None
    if name in ("integer", "number"):
        kinds = int if name == "integer" else (int, float)
        return isinstance(value, kinds) and not isinstance(value, bool)
    return isinstance(value, {"string": str, "object": dict, "array": list}[name])


def shape_problems(value: object, schema: Mapping[str, Any], where: str = "answer") -> list[str]:
    """Where `value` does not have the shape of `schema` (the subset this module writes)."""
    if "anyOf" in schema:
        # report the problems of the alternative that has the value's own type
        for option in schema["anyOf"]:
            if _is_type(value, option["type"]):
                return shape_problems(value, option, where)
        names = " or ".join(option["type"] for option in schema["anyOf"])
        return [f"{where}: must be {names}"]
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if not any(_is_type(value, kind) for kind in kinds):
        return [f"{where}: must be {' or '.join(kinds)}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where}: must be one of {', '.join(schema['enum'])}"]
    if isinstance(value, list):
        return [
            problem
            for position, item in enumerate(value)
            for problem in shape_problems(item, schema["items"], f"{where}[{position}]")
        ]
    if isinstance(value, dict):
        wanted = schema["properties"]
        problems = [f"{where}: `{name}` is missing" for name in wanted if name not in value]
        problems += [f"{where}: `{name}` is not expected" for name in value if name not in wanted]
        for name, item in value.items():
            if name in wanted:
                problems += shape_problems(item, wanted[name], f"{where}.{name}")
        return problems
    return []
