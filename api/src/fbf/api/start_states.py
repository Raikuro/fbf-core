"""Conditions on the state of the market at the start of a cohort, and the cohorts that meet them.

A condition is ``cape`` or ``drawdown``, then ``<``, ``<=``, ``>``, ``>=``, or ``=``, then a
decimal number that is finite and not negative, such as ``cape>20``. ``cape=none`` chooses the
cohorts without CAPE, which no condition with a number chooses.
"""

from __future__ import annotations

import operator
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

_OPERATORS: dict[str, Callable[[Decimal, Decimal], bool]] = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "=": operator.eq,
}
_CONDITION = re.compile(r"(cape|drawdown) *(<=|>=|<|>|=) *(.*)", re.DOTALL)
# Decimal also reads signs, underscores, other digits, infinities, and NaN.
_NUMBER = re.compile(r"([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?")


class MalformedCondition(ValueError):
    """A text is not a condition."""

    def __init__(self, text: str) -> None:
        super().__init__(
            f"{text!r} is not a condition: write cape or drawdown, then <, <=, >, >=, or =, "
            "then a number that is not negative, such as cape>20, or cape=none"
        )


class NoCohortMatches(Exception):
    """No cohort of a run meets all the conditions."""

    def __init__(self, conditions: Sequence[Condition]) -> None:
        texts = " and ".join(condition.text for condition in conditions)
        super().__init__(f"no cohort of the run matches {texts}")


@dataclass(frozen=True, slots=True)
class Condition:
    """One condition. ``value`` is None only for ``cape=none``."""

    text: str
    variable: Literal["cape", "drawdown"]
    operator: str
    value: Decimal | None

    def holds(self, cape: Decimal | None, drawdown: Decimal) -> bool:
        state = cape if self.variable == "cape" else drawdown
        if self.value is None:
            return state is None
        return state is not None and _OPERATORS[self.operator](state, self.value)


def parse_condition(text: str) -> Condition:
    match = _CONDITION.fullmatch(text)
    if match is None:
        raise MalformedCondition(text)
    variable: Literal["cape", "drawdown"] = "cape" if match[1] == "cape" else "drawdown"
    sign, number = match[2], match[3]
    if (variable, sign, number) == ("cape", "=", "none"):
        return Condition(text, variable, sign, None)
    if _NUMBER.fullmatch(number) is None:
        raise MalformedCondition(text)
    try:
        value = Decimal(number)
    except InvalidOperation:  # an exponent that no Decimal holds
        raise MalformedCondition(text) from None
    if not value.is_finite():
        raise MalformedCondition(text)
    return Condition(text, variable, sign, value)


def parse_conditions(texts: Iterable[str]) -> tuple[Condition, ...]:
    return tuple(parse_condition(text) for text in texts)


def choose_cohorts(
    conditions: Sequence[Condition],
    capes: Sequence[Decimal | None],
    drawdowns: Sequence[Decimal],
) -> list[int]:
    """Return the indexes of the cohorts that meet every condition.

    Raises ``NoCohortMatches`` when none does.
    """
    chosen = [
        index
        for index, (cape, drawdown) in enumerate(zip(capes, drawdowns, strict=True))
        if all(condition.holds(cape, drawdown) for condition in conditions)
    ]
    if not chosen:
        raise NoCohortMatches(conditions)
    return chosen
