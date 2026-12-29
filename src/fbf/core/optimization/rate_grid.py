"""Highest withdrawal rate of a study that ran a grid of rates (D048)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from fbf.core.study.internal.parameter.types import ParameterScalar

_RATE = "withdrawal_rate"


@dataclass(frozen=True, slots=True)
class HighestRate:
    """Highest tested rate of the configurations that differ only in their rate.

    ``configuration_index`` is the configuration with that rate, or None if not even the lowest
    rate reaches the target. ``next_rate`` is the lowest tested rate that does not reach it, or
    None if all do: the highest rate may then be above those tested.
    """

    parameters: Mapping[str, ParameterScalar]
    withdrawal_rate: Decimal | None
    configuration_index: int | None
    next_rate: Decimal | None


def highest_withdrawal_rates(
    configurations: Sequence[Mapping[str, ParameterScalar]],
    successes: Sequence[int],
    simulations: int,
    target: Decimal,
) -> tuple[HighestRate, ...]:
    """Find the highest rate that reaches a target, for each combination of the other parameters.

    ``successes`` has the successful simulations of each configuration, out of ``simulations``.
    A rate reaches the target if that share is at least ``target``. The result is the highest rate
    for which it and every lower tested rate reach it, so a rate above a failing one never counts.
    The id of an experiment is one of the other parameters, so each experiment gives a result.
    """
    if len(configurations) != len(successes):
        raise ValueError("successes must have one number for each configuration")
    if simulations <= 0:
        raise ValueError("simulations must be positive")
    if any(not 0 <= count <= simulations for count in successes):
        raise ValueError("successes must be between 0 and simulations")
    if not target.is_finite() or not 0 < target <= 1:
        raise ValueError("target must be above 0 and at most 1")
    needed = Fraction(target) * simulations

    groups: dict[frozenset[tuple[str, ParameterScalar]], list[tuple[Decimal, int]]] = {}
    for index, parameters in enumerate(configurations):
        if _RATE not in parameters:
            raise ValueError(f"configuration {index} has no {_RATE}")
        others = frozenset(item for item in parameters.items() if item[0] != _RATE)
        groups.setdefault(others, []).append((Decimal(str(parameters[_RATE])), index))

    results = []
    for rates in groups.values():
        rates.sort()
        reached = 0
        while reached < len(rates) and successes[rates[reached][1]] >= needed:
            reached += 1
        highest = rates[reached - 1] if reached else None
        results.append(
            HighestRate(
                parameters={
                    name: value
                    for name, value in configurations[rates[0][1]].items()
                    if name != _RATE
                },
                withdrawal_rate=None if highest is None else highest[0],
                configuration_index=None if highest is None else highest[1],
                next_rate=rates[reached][0] if reached < len(rates) else None,
            )
        )
    return tuple(results)
