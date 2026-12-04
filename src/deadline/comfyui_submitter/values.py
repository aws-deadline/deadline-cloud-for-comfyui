# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
"""
The values that the Int Values, Float Values and Text Values nodes produce, and what Combine Values
makes of them. It doesn't import ComfyUI, so the nodes, the submitter's task planning and the
tests share it. frontend/src/extensions/deadline-cloud/value_preview.ts follows the same rules
for the preview line on each node.
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

# The value nodes' class IDs and display names. value_nodes.py defines the nodes.
INT_VALUES = "DeadlineIntValues"
FLOAT_VALUES = "DeadlineFloatValues"
TEXT_VALUES = "DeadlineTextValues"
COMBINE_VALUES = "DeadlineCombineValues"
DISPLAY_NAMES = {
    INT_VALUES: "Int Values",
    FLOAT_VALUES: "Float Values",
    TEXT_VALUES: "Text Values",
    COMBINE_VALUES: "Combine Values",
}

RANGE = "Range"
LIST = "List"
MODES = (RANGE, LIST)

# The whole numbers Int Values takes: 64-bit seeds, as KSampler's seed takes them, and negative
# 64-bit numbers.
MIN_INT = -(2**63)
MAX_INT = 2**64 - 1
# The numbers Float Values' widgets take. A list can hold any finite number.
FLOAT_LIMIT = 1e15
# The most values one node makes. MAX_TASKS in submit.py is lower, but a local run can make more.
MAX_VALUES = 100_000
# Combine Values' inputs and outputs, a to p.
COMBINE_NAMES = tuple("abcdefghijklmnop")

_INT = re.compile(r"[+-]?[0-9]+", re.ASCII)
_FLOAT = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", re.ASCII)
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_BLANK = re.compile(r"[ \t]*")


def _list_items(text: Any, what: str) -> list[str]:
    if type(text) is not str:
        raise ValueError(f"{what}: values must be text.")
    if not text.strip(" \t"):
        raise ValueError(f"{what} has no values. Type them separated by commas, such as 1, 2, 3.")
    items = [item.strip(" \t") for item in text.split(",")]
    if any(not item for item in items):
        raise ValueError(f"{what} has an empty value between commas.")
    return items


def _check_count(count: int, what: str) -> None:
    if count > MAX_VALUES:
        raise ValueError(f"{what} makes {count:,} values, over the limit of {MAX_VALUES:,}.")


def int_values(
    mode: Any, start: Any = 0, end: Any = 0, step: Any = 1, values: Any = ""
) -> list[int]:
    """
    The whole numbers of an Int Values node. Range goes from start toward end in steps of step,
    counting down when start is after end, and includes end when a step lands on it. List is
    the comma-separated numbers in values. Raises ValueError.
    """
    what = "Int Values"
    if mode == LIST:
        numbers = []
        for item in _list_items(values, what):
            if not _INT.fullmatch(item):
                raise ValueError(f"{what}: {item!r} isn't a whole number.")
            numbers.append(int(item))
        _check_count(len(numbers), what)
    elif mode == RANGE:
        for name, value in (("start", start), ("end", end), ("step", step)):
            # type() rather than isinstance(), so True isn't a number.
            if type(value) is not int:
                raise ValueError(f"{what}: {name} must be a whole number.")
        if step < 1:
            raise ValueError(f"{what}: step must be at least 1.")
        count = abs(end - start) // step + 1
        _check_count(count, what)
        direction = 1 if end >= start else -1
        numbers = [start + direction * step * index for index in range(count)]
    else:
        raise ValueError(f"{what}: mode must be Range or List, not {mode!r}.")
    for number in numbers:
        if not MIN_INT <= number <= MAX_INT:
            raise ValueError(f"{what}: {number} is outside the 64-bit range that seeds use.")
    return numbers


def _decimal(value: Any, name: str, what: str) -> tuple[int, int]:
    """A float as an exact decimal, mantissa × 10**exponent, from its shortest repr."""
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{what}: {name} must be a number.")
    sign, digits, exponent = Decimal(repr(float(value))).as_tuple()
    assert isinstance(exponent, int)
    mantissa = int("".join(map(str, digits)))
    return (-mantissa if sign else mantissa), exponent


def _float(mantissa: int, exponent: int) -> float:
    """The float nearest mantissa × 10**exponent. Python's int division rounds correctly."""
    return float(mantissa * 10**exponent) if exponent >= 0 else mantissa / 10**-exponent


def float_values(
    mode: Any, start: Any = 0.0, end: Any = 0.0, step: Any = 1.0, values: Any = ""
) -> list[float]:
    """
    The numbers of a Float Values node. Range is worked out in decimal from the widgets' values,
    so 5.0 to 8.0 in steps of 0.5 is exactly 7 values and 0.1 steps don't drift. Raises
    ValueError.
    """
    what = "Float Values"
    if mode == LIST:
        numbers = []
        for item in _list_items(values, what):
            number = float(item) if _FLOAT.fullmatch(item) else math.nan
            if not math.isfinite(number):
                raise ValueError(f"{what}: {item!r} isn't a number.")
            numbers.append(number)
        _check_count(len(numbers), what)
    elif mode == RANGE:
        decimals = [
            _decimal(value, name, what)
            for name, value in (("start", start), ("end", end), ("step", step))
        ]
        # Worked out in whole numbers of the smallest decimal place, as the frontend's preview does.
        exponent = min(power for _, power in decimals)
        first, last, size = (mantissa * 10 ** (power - exponent) for mantissa, power in decimals)
        if size <= 0:
            raise ValueError(f"{what}: step must be more than 0.")
        count = abs(last - first) // size + 1
        _check_count(count, what)
        direction = 1 if last >= first else -1
        numbers = [_float(first + direction * size * index, exponent) for index in range(count)]
    else:
        raise ValueError(f"{what}: mode must be Range or List, not {mode!r}.")
    # -0.0 reads the same as 0.0 and is named the same.
    return [number + 0.0 for number in numbers]


def text_values(values: Any) -> list[str]:
    """
    The lines of a Text Values node, one value each. Commas don't separate them, since prompts
    have commas. Blank lines are skipped, and each line keeps its own spaces. Raises ValueError.
    """
    what = "Text Values"
    if type(values) is not str:
        raise ValueError(f"{what}: values must be text.")
    lines = [line for line in _LINE_BREAK.split(values) if not _BLANK.fullmatch(line)]
    if not lines:
        raise ValueError(f"{what} has no values. Type one value on each line.")
    _check_count(len(lines), what)
    return lines


def combinations(lists: Sequence[Sequence[Any]]) -> list[list[Any]]:
    """
    Every combination of the lists' items, as one list per input: the first list changes slowest,
    as in seed 1 with each cfg, then seed 2. Combine Values outputs these.
    """
    if not lists:
        return []
    count = math.prod(len(items) for items in lists)
    if count > MAX_VALUES:
        raise ValueError(
            f"Combine Values makes {count:,} combinations, over the limit of {MAX_VALUES:,}."
        )
    rows = list(itertools.product(*lists))
    return [[row[index] for row in rows] for index in range(len(lists))]


def format_float(value: float) -> str:
    """
    A float as the preview line, file names and Deadline Cloud monitor show it: the shortest text
    that reads back as the same number, always with a decimal point, as in 5.0, 6.5 and 1.0e-05.
    """
    text = repr(float(value) + 0.0)
    mantissa, e, exponent = text.partition("e")
    if "." not in mantissa and mantissa not in ("inf", "-inf", "nan"):
        mantissa += ".0"
    return mantissa + e + exponent


def format_value(value: Any) -> str:
    """A value node's value as file names show it."""
    if isinstance(value, float):
        return format_float(value)
    return str(value)
