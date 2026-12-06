"""Recomputation of simple Excel formulas whose result was not stored in the workbook.

Supported: numbers, cell references (with `$` and a sheet prefix), ranges, `+ - * /`, unary
minus, parentheses and `SUM`, `AVERAGE`, `MIN`, `MAX`. Anything else is unresolved.
"""

import math
import re
from typing import Final, Protocol

from openpyxl.utils import range_boundaries


class Cells(Protocol):
    """The cells a formula can refer to."""

    def value(self, sheet: str, coordinate: str) -> object:
        """The value of a cell; raises `FormulaError` for a formula that cannot be resolved."""
        ...

    def existing(self, sheet: str, left: int, top: int, right: int, bottom: int) -> list[str]:
        """The cells that exist inside a range (columns and rows counted from 1), in order.

        Cells that do not exist are empty, and every supported function skips empty cells of a
        range, so the others need not be visited. Raises `FormulaError` for an unknown sheet.
        """
        ...


_REF = r"(?:(?:'(?:[^']|'')+'|[A-Za-z0-9_.]+)!)?\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?"
_TOKEN = re.compile(
    rf"\s*(?:(?P<number>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    rf"|(?P<ref>{_REF})(?![\w(])"
    rf"|(?P<name>[A-Za-z_][A-Za-z0-9_.]*)(?=\()"
    rf"|(?P<op>[-+*/(),]))"
)
_FUNCTIONS: Final = ("SUM", "AVERAGE", "MIN", "MAX")
_MAX_NESTING: Final = 64  # the nesting depth Excel itself allows


class FormulaError(Exception):
    """The formula cannot be recomputed; the message names the reason."""


class _Parser:
    def __init__(self, formula: str, sheet: str, cells: Cells) -> None:
        self._tokens = self._tokenize(formula)
        self._position = 0
        self._sheet = sheet
        self._cells = cells
        self._nesting = 0

    @staticmethod
    def _tokenize(formula: str) -> list[tuple[str, str]]:
        tokens: list[tuple[str, str]] = []
        position = 0
        while position < len(formula):
            if not formula[position:].strip():
                break
            match = _TOKEN.match(formula, position)
            if match is None or match.end() == position:
                raise FormulaError(f"cannot read the formula near {formula[position:][:10]!r}")
            kind = match.lastgroup or ""
            tokens.append((kind, match.group(kind)))
            position = match.end()
        return tokens

    def _peek(self) -> tuple[str, str]:
        if self._position < len(self._tokens):
            return self._tokens[self._position]
        return ("end", "")

    def _next(self) -> tuple[str, str]:
        token = self._peek()
        self._position += 1
        return token

    def parse(self) -> float:
        value = self._expression()
        if self._peek()[0] != "end":
            raise FormulaError("unexpected text after the expression")
        return value

    def _enter(self) -> None:
        self._nesting += 1
        if self._nesting > _MAX_NESTING:
            raise FormulaError("formula nested too deeply")

    def _expression(self) -> float:
        self._enter()
        try:
            return self._sum()
        finally:
            self._nesting -= 1

    def _sum(self) -> float:
        value = self._term()
        while self._peek() in (("op", "+"), ("op", "-")):
            operator = self._next()[1]
            right = self._term()
            value = value + right if operator == "+" else value - right
        return value

    def _term(self) -> float:
        value = self._unary()
        while self._peek() in (("op", "*"), ("op", "/")):
            operator = self._next()[1]
            right = self._unary()
            if operator == "*":
                value *= right
            elif right == 0:
                raise FormulaError("division by zero")
            else:
                value /= right
        return value

    def _unary(self) -> float:
        self._enter()
        try:
            if self._peek() == ("op", "-"):
                self._next()
                return -self._unary()
            if self._peek() == ("op", "+"):
                self._next()
                return self._unary()
            return self._primary()
        finally:
            self._nesting -= 1

    def _primary(self) -> float:
        kind, text = self._next()
        if kind == "number":
            return float(text)
        if kind == "op" and text == "(":
            value = self._expression()
            if self._next() != ("op", ")"):
                raise FormulaError("missing closing parenthesis")
            return value
        if kind == "ref":
            values = self._values(text)
            if len(values) == 1 and values[0] is None:
                return 0.0
            number = _number(values[0]) if len(values) == 1 else None
            if number is None:
                raise FormulaError("a range or a non-numeric cell used in arithmetic")
            return number
        if kind == "name":
            return self._function(text.upper())
        raise FormulaError("unexpected end of the formula" if kind == "end" else "unexpected text")

    def _function(self, name: str) -> float:
        if name not in _FUNCTIONS:
            raise FormulaError(f"unsupported function {name}")
        if self._next() != ("op", "("):
            raise FormulaError("missing opening parenthesis")
        numbers: list[float] = []
        while True:
            kind, text = self._peek()
            if kind == "ref" and self._argument_is_plain_reference():
                for value in self._values(self._next()[1]):
                    number = _number(value)
                    if number is not None:
                        numbers.append(number)
            else:
                numbers.append(self._expression())
            separator = self._next()
            if separator == ("op", ")"):
                break
            if separator != ("op", ","):
                raise FormulaError("missing closing parenthesis")
        return _aggregate(name, numbers)

    def _argument_is_plain_reference(self) -> bool:
        """A reference that is a whole argument (so text cells are skipped, not an error)."""
        following = self._tokens[self._position + 1 : self._position + 2]
        return not following or following[0] in (("op", ","), ("op", ")"))

    def _values(self, reference: str) -> list[object]:
        sheet, _, cells = reference.rpartition("!")
        name = self._sheet if not sheet else sheet.strip("'").replace("''", "'")
        cells = cells.replace("$", "")
        if ":" not in cells:
            return [self._cells.value(name, cells)]
        left, top, right, bottom = range_boundaries(cells)
        if left is None or top is None or right is None or bottom is None:
            raise FormulaError("open range")
        existing = self._cells.existing(
            name, min(left, right), min(top, bottom), max(left, right), max(top, bottom)
        )
        return [self._cells.value(name, coordinate) for coordinate in existing]


def _number(value: object) -> float | None:
    """The value as a number; None for text, booleans and empty cells."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _aggregate(name: str, numbers: list[float]) -> float:
    if name == "SUM":
        return sum(numbers)
    if name == "AVERAGE":
        if not numbers:
            raise FormulaError("average of no numbers")
        return sum(numbers) / len(numbers)
    if not numbers:
        return 0.0
    return min(numbers) if name == "MIN" else max(numbers)


def evaluate(formula: str, sheet: str, cells: Cells) -> float:
    """The value of `formula` (with or without the leading `=`) written on `sheet`."""
    text = formula[1:] if formula.startswith("=") else formula
    result = _Parser(text, sheet, cells).parse()
    if not math.isfinite(result):
        raise FormulaError("the result is too large to be a number")
    return result
