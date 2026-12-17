"""Sound interval evaluation of the active Part 52 ``B25=3`` workbook model.

This module is test-only research support for Part 52 Phase D2.1. It evaluates
the workbook recurrence with the outward-rounded intervals in
:mod:`tests.support.ern.part52_workbook_interval` and returns enclosures of
the three feasibility metrics:

* minimum net worth across the cohort;
* terminal net worth;
* maximum LTV across the cohort.

Only the active ``B25=3`` branch is supported. ``B25=1``, ``B25=2``, and
``B25=4`` are rejected explicitly rather than approximated. The point
evaluator and scan-and-refine optimizer remain the authoritative D1 behavior.

Input validation
----------------
Input loading mirrors the scalar workbook evaluator: ``AE31``, ``AE32``,
``AE33``, the four required ``limits`` values, ``M34``, the derived
monthly-rate validation, and every row's date and ``spx`` values are required
even though the three interval metrics do not use all of them. Intentional
differences from the scalar evaluator are limited to the explicitly supported
scope: non-active ``B25`` branches are rejected, at least two cohort rows are
required, and only the active ``B25=3`` metrics are evaluated.

``M36=1`` adds a supported-domain limitation. The debt real rate is enclosed
with the exact twelfth-root interval, whose bisection supports growth factors
only within the configured iteration domain. Some extreme ``M34`` values
accepted by the scalar evaluator can exceed that domain; the interval evaluator
then raises :class:`RuntimeError` because the exact root enclosure cannot
converge within the configured iteration limit. This is a documented
supported-domain limitation, not malformed-input validation, and it does not
weaken the exact-real enclosure guarantee for supported inputs.

Branch handling
---------------
The ``B25=3`` selected draw flag depends only on the market real drawdown and
``B23``. The selected repayment flag also depends on debt being positive and
on ``B24``. When an interval crosses a branch threshold, the evaluator keeps
every possible ``(draw_flag, repay_flag)`` combination for that month and
takes the hull of the resulting states. The ``min(debt, consumption * B22)``
operation is enclosed by interval minimum. A repayment branch uses the
``debt > 0`` slice of the debt interval conservatively.

LTV division is the only division whose denominator can contain zero. When
the portfolio interval crosses zero, the workbook's non-positive fallback
``1.01`` coexists with an unbounded positive-portfolio ratio. Unless the debt
interval is exactly zero, the evaluator reports maximum LTV as unresolved
rather than returning a finite enclosure. Other metrics remain enclosed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, cast

from tests.support.ern import part52_workbook_formula as formula
from tests.support.ern.part52_workbook_interval import (
    DecimalInterval,
    monthly_rate_interval,
)

_REQUIRED_ROW_COLUMNS = ("date", "cpi", "spx_tr", "bond_10y", "ffr", "spx")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWELVE = Decimal("12")
_LTV_FLOOR = Decimal("1.01")


class UnsupportedPart52BranchError(ValueError):
    """Raised when a non-active ``B25`` branch is requested."""


@dataclass(frozen=True, slots=True)
class Part52WorkbookIntervalEvaluation:
    """Sound enclosures for the active Part 52 workbook metrics."""

    withdrawal_rate: DecimalInterval
    borrow_pct: DecimalInterval
    monthly_consumption: DecimalInterval
    min_net_worth: DecimalInterval
    terminal_net_worth: DecimalInterval
    max_ltv: DecimalInterval | None
    unresolved_reasons: tuple[str, ...] = ()

    @property
    def max_ltv_is_bounded(self) -> bool:
        """Return whether maximum LTV has a finite enclosure."""
        return self.max_ltv is not None


@dataclass(frozen=True, slots=True)
class _Inputs:
    observation_count: int
    b5: Decimal
    b7: Decimal
    b8: Decimal
    b9: Decimal
    b20: Decimal
    b22: Decimal
    b23: Decimal
    b24: Decimal
    m34: Decimal
    m36: int


@dataclass(frozen=True, slots=True)
class _MonthState:
    portfolio_after: DecimalInterval
    debt_after: DecimalInterval
    monthly_ltv: DecimalInterval | None


def _decimal(value: object) -> Decimal:
    return formula._decimal(value)


def _required_mapping(mapping: dict[str, Any], key: str, context: str) -> dict[str, Any]:
    value = mapping.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{context} is missing required object {key!r}")
    return cast(dict[str, Any], value)


def _required_input(inputs: dict[str, Any], cell: str) -> Decimal:
    if cell not in inputs:
        raise ValueError(f"Part 52 workbook inputs are missing required cell {cell!r}")
    return _decimal(inputs[cell])


def _validate_rows(rows: tuple[dict[str, str], ...]) -> None:
    if not rows:
        raise ValueError("Part 52 input rows must not be empty")
    for row in rows:
        missing = [column for column in _REQUIRED_ROW_COLUMNS if column not in row]
        if missing:
            raise ValueError(
                f"Part 52 input rows are missing required columns: {', '.join(missing)}"
            )


def _load_inputs(
    spec: dict[str, Any],
    rows: tuple[dict[str, str], ...],
) -> _Inputs:
    cohort = _required_mapping(spec, "cohort", "Part 52 specification")
    if "observation_count" not in cohort:
        raise ValueError("Part 52 cohort is missing required key 'observation_count'")
    observation_count = int(cohort["observation_count"])
    _validate_rows(rows)
    if len(rows) != observation_count:
        raise ValueError(
            f"Input rows {len(rows)} do not match cohort observation count {observation_count}"
        )
    if observation_count < 2:
        raise ValueError("Part 52 interval evaluator requires at least two cohort rows")
    for row in rows:
        date.fromisoformat(row["date"])
        _decimal(row["spx"])

    inputs = _required_mapping(spec, "workbook_inputs", "Part 52 specification")
    b25_value = _required_input(inputs, "B25")
    if b25_value != b25_value.to_integral_value():
        raise ValueError(f"Part 52 workbook input B25 must be an integer, got {b25_value}")
    b25 = int(b25_value)
    if b25 not in (1, 2, 3, 4):
        raise ValueError(f"Part 52 workbook input B25 must be one of 1, 2, 3, 4, got {b25}")
    if b25 != 3:
        raise UnsupportedPart52BranchError(
            "Part 52 interval evaluator supports only active B25=3; "
            f"B25={b25} is unsupported"
        )

    m36_value = _required_input(inputs, "M36")
    if m36_value not in (_ZERO, _ONE):
        raise ValueError(f"Part 52 workbook input M36 must be 0 or 1, got {m36_value}")

    result = _Inputs(
        observation_count=observation_count,
        b5=_required_input(inputs, "B5"),
        b7=_required_input(inputs, "B7"),
        b8=_required_input(inputs, "B8"),
        b9=_required_input(inputs, "B9"),
        b20=_required_input(inputs, "B20"),
        b22=_required_input(inputs, "B22"),
        b23=_required_input(inputs, "B23"),
        b24=_required_input(inputs, "B24"),
        m34=_required_input(inputs, "M34"),
        m36=int(m36_value),
    )

    ae31 = _required_input(inputs, "AE31")
    ae32 = _required_input(inputs, "AE32")
    ae33 = _required_input(inputs, "AE33")
    limits = _required_mapping(spec, "limits", "Part 52 specification")
    for limit_name in (
        "min_net_worth",
        "terminal_net_worth",
        "max_ltv",
        "borrow_pct_upper",
    ):
        formula._required_limit(limits, limit_name)

    formula._monthly_rate(result.m34)
    formula._monthly_rate(result.b7 * ae31 + result.b8 * ae32)
    formula._monthly_rate(ae33)
    return result


def _possible_draw_flags(
    real_drawdown: DecimalInterval,
    b23: Decimal,
) -> tuple[int, ...]:
    if real_drawdown.upper <= b23:
        return (1,)
    if real_drawdown.lower > b23:
        return (0,)
    return (0, 1)


def _possible_repay_flags(
    real_drawdown: DecimalInterval,
    debt: DecimalInterval,
    b24: Decimal,
) -> tuple[int, ...]:
    definitely_positive_debt = debt.lower > _ZERO
    possibly_positive_debt = debt.upper > _ZERO
    definitely_repayable_drawdown = real_drawdown.lower >= b24
    possibly_repayable_drawdown = real_drawdown.upper >= b24

    if definitely_positive_debt and definitely_repayable_drawdown:
        return (1,)
    if possibly_positive_debt and possibly_repayable_drawdown:
        return (0, 1)
    return (0,)


def _branch_combinations(
    real_drawdown: DecimalInterval,
    debt: DecimalInterval,
    b23: Decimal,
    b24: Decimal,
) -> tuple[tuple[int, int], ...]:
    combinations: list[tuple[int, int]] = []
    for draw_flag in _possible_draw_flags(real_drawdown, b23):
        if draw_flag == 1:
            combinations.append((1, 0))
            continue
        for repay_flag in _possible_repay_flags(real_drawdown, debt, b24):
            combinations.append((0, repay_flag))
    return tuple(combinations)


def _ltv_interval(
    debt: DecimalInterval,
    portfolio: DecimalInterval,
) -> DecimalInterval | None:
    if portfolio.lower > _ZERO:
        return debt / portfolio
    if portfolio.upper <= _ZERO:
        return DecimalInterval.point(_LTV_FLOOR)
    if debt.lower == _ZERO and debt.upper == _ZERO:
        return DecimalInterval(_ZERO, _LTV_FLOOR)
    return None


def _apply_branch(
    *,
    portfolio: DecimalInterval,
    debt: DecimalInterval,
    consumption: DecimalInterval,
    borrow_pct: DecimalInterval,
    b22: DecimalInterval,
    draw_flag: int,
    repay_flag: int,
) -> _MonthState:
    draw_component = consumption * borrow_pct * DecimalInterval.point(Decimal(draw_flag))
    repayment_amount = DecimalInterval.point(_ZERO)
    effective_debt = debt
    if repay_flag == 1:
        effective_debt = DecimalInterval(max(debt.lower, _ZERO), debt.upper)
        repayment_amount = effective_debt.min(consumption * b22)

    loan_draw = draw_component - repayment_amount
    withdraw = consumption - loan_draw
    debt_after = loan_draw + effective_debt
    portfolio_after = portfolio - withdraw
    return _MonthState(
        portfolio_after=portfolio_after,
        debt_after=debt_after,
        monthly_ltv=_ltv_interval(debt_after, portfolio_after),
    )


def _merge_states(states: tuple[_MonthState, ...]) -> _MonthState:
    portfolio_after = states[0].portfolio_after
    debt_after = states[0].debt_after
    for state in states[1:]:
        portfolio_after = portfolio_after.hull(state.portfolio_after)
        debt_after = debt_after.hull(state.debt_after)
    return _MonthState(
        portfolio_after=portfolio_after,
        debt_after=debt_after,
        monthly_ltv=None,
    )


def evaluate_part52_workbook_interval(
    spec: dict[str, Any],
    rows: tuple[dict[str, str], ...],
    *,
    withdrawal_rate: DecimalInterval,
    borrow_pct: DecimalInterval,
) -> Part52WorkbookIntervalEvaluation:
    """Return sound enclosures for the active ``B25=3`` workbook metrics."""
    inputs = _load_inputs(spec, rows)
    observation_count = inputs.observation_count

    b5 = DecimalInterval.point(inputs.b5)
    b7 = DecimalInterval.point(inputs.b7)
    b8 = DecimalInterval.point(inputs.b8)
    b9 = DecimalInterval.point(inputs.b9)
    b20 = DecimalInterval.point(inputs.b20)
    b22 = DecimalInterval.point(inputs.b22)
    b23 = inputs.b23
    b24 = inputs.b24
    zero = DecimalInterval.point(_ZERO)
    one = DecimalInterval.point(_ONE)
    twelve = DecimalInterval.point(_TWELVE)

    cpi = tuple(DecimalInterval.point(_decimal(row["cpi"])) for row in rows)
    spx_tr = tuple(DecimalInterval.point(_decimal(row["spx_tr"])) for row in rows)
    bond_10y = tuple(DecimalInterval.point(_decimal(row["bond_10y"])) for row in rows)
    ffr = tuple(DecimalInterval.point(_decimal(row["ffr"])) for row in rows)

    monthly_consumption = b5 * withdrawal_rate / twelve
    b9_over_twelve = b9 / twelve
    b20_over_twelve = b20 / twelve
    m35 = monthly_rate_interval(inputs.m34) if inputs.m36 == 1 else None

    portfolio = b5
    debt = zero
    net_worth = portfolio - debt
    min_net_worth = net_worth
    terminal_net_worth: DecimalInterval | None = None
    max_ltv: DecimalInterval | None = None
    max_ltv_unresolved = False
    unresolved_reasons: list[str] = []

    portfolio_after = b5
    debt_after = zero
    real_drawdown = zero

    for t in range(observation_count):
        if t > 0:
            cpi_ratio = cpi[t] / cpi[t - 1]
            spx_real_return = spx_tr[t] / spx_tr[t - 1] / cpi_ratio - one
            bond_real_return = bond_10y[t] / bond_10y[t - 1] / cpi_ratio - one
            portfolio_real_return = spx_real_return * b7 + bond_real_return * b8 - b9_over_twelve
            if inputs.m36 == 1:
                if m35 is None:
                    raise RuntimeError("M36=1 requires a monthly rate")
                debt_real_rate = m35
            else:
                debt_real_rate = (
                    one + ffr[t - 1] / twelve + b20_over_twelve
                ) / cpi_ratio - one

            portfolio = portfolio_after * (one + portfolio_real_return)
            debt = debt_after * (one + debt_real_rate)
            net_worth = portfolio - debt
            min_net_worth = min_net_worth.min(net_worth)

            if t == observation_count - 1:
                terminal_net_worth = net_worth
                terminal_ltv = _ltv_interval(debt, portfolio)
                if terminal_ltv is None:
                    if not max_ltv_unresolved:
                        max_ltv_unresolved = True
                        unresolved_reasons.append(
                            f"row {40 + t}: maximum LTV denominator interval contains zero"
                        )
                elif max_ltv is None:
                    max_ltv = terminal_ltv
                else:
                    max_ltv = max_ltv.max(terminal_ltv)
                continue

            raw_drawdown = (
                (one + real_drawdown) * spx_tr[t] / spx_tr[t - 1] / cpi_ratio - one
            )
            real_drawdown = zero.min(raw_drawdown)

        branches = _branch_combinations(real_drawdown, debt, b23, b24)
        states: list[_MonthState] = []
        month_ltv: DecimalInterval | None = None
        month_ltv_unresolved = False
        for draw_flag, repay_flag in branches:
            state = _apply_branch(
                portfolio=portfolio,
                debt=debt,
                consumption=monthly_consumption,
                borrow_pct=borrow_pct,
                b22=b22,
                draw_flag=draw_flag,
                repay_flag=repay_flag,
            )
            if state.monthly_ltv is None:
                month_ltv_unresolved = True
            elif month_ltv is None:
                month_ltv = state.monthly_ltv
            else:
                month_ltv = month_ltv.hull(state.monthly_ltv)
            states.append(state)

        if month_ltv_unresolved:
            if not max_ltv_unresolved:
                max_ltv_unresolved = True
                unresolved_reasons.append(
                    f"row {40 + t}: maximum LTV denominator interval contains zero"
                )
        elif month_ltv is not None:
            max_ltv = month_ltv if max_ltv is None else max_ltv.max(month_ltv)

        merged = _merge_states(tuple(states))
        portfolio_after = merged.portfolio_after
        debt_after = merged.debt_after

    if terminal_net_worth is None:
        raise RuntimeError("Part 52 interval evaluator did not reach the terminal row")

    return Part52WorkbookIntervalEvaluation(
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
        monthly_consumption=monthly_consumption,
        min_net_worth=min_net_worth,
        terminal_net_worth=terminal_net_worth,
        max_ltv=None if max_ltv_unresolved else max_ltv,
        unresolved_reasons=tuple(unresolved_reasons),
    )


__all__ = [
    "Part52WorkbookIntervalEvaluation",
    "UnsupportedPart52BranchError",
    "evaluate_part52_workbook_interval",
]
