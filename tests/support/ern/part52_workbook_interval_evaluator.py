"""Sound interval evaluation of the Part 52 workbook branches.

This module is test-only research support for Part 52 Phase D2.1/D3. It
evaluates the workbook recurrence with the outward-rounded intervals in
:mod:`tests.support.ern.part52_workbook_interval` and returns enclosures of
the three feasibility metrics:

* minimum net worth across the cohort;
* terminal net worth;
* maximum LTV across the cohort.

All recovered ``B25 = 1, 2, 3, 4`` branches and both ``M36 = 0, 1`` debt-rate
modes are supported. The point evaluator and scan-and-refine optimizer remain
the authoritative D1 behavior.

Input validation
----------------
Input loading mirrors the scalar workbook evaluator: ``AE31``, ``AE32``,
``AE33``, the four required ``limits`` values, ``M34``, the derived
monthly-rate validation, and every row's date and ``spx`` values are required
even though some branches do not use all of them. Intentional differences from
the scalar evaluator are limited to the explicitly supported scope: at least two
cohort rows are required and only the three active feasibility metrics are
evaluated.

``M36=1`` uses the exact-real twelfth-root interval for the debt real rate
(``M35``). Root enclosures use scaled integer bounds and preserve exact-real
containment across ordinary and extreme finite Decimal magnitudes. A root
input outside the real domain raises
:class:`UnsupportedIntervalInputError`; configured resource or precision limits
raise :class:`IntervalPrecisionExhaustionError`; an internal exact-containment
invariant violation raises :class:`IntervalContainmentError`. These failures are
propagated rather than converted into finite enclosures or infeasibility
proofs.

Branch handling
---------------
The selected draw and repayment flags follow the scalar workbook recurrence:

* ``B25=1`` uses the SPX drawdown; ``B25=2`` uses total-return SPX drawdown;
  ``B25=3`` uses real SPX drawdown; ``B25=4`` uses the solvency future-value
  comparison against the terminal net-worth limit.
* Repayment requires the branch draw flag to be zero. ``B25=1..3`` additionally
  require positive debt and the selected drawdown to be at least ``B24``;
  ``B25=4`` requires positive debt.
* When an interval crosses a branch threshold, every possible
  ``(draw_flag, repay_flag)`` combination is evaluated and the resulting
  portfolio/debt states are hulled conservatively. The
  ``min(debt, consumption * B22)`` operation is enclosed by interval minimum,
  and a repayment branch uses the ``debt > 0`` slice conservatively.
* ``B25=4`` encloses its solvency future value with the division-free polynomial
  identity for the future-value factor, so intervals crossing a zero or
  negative rate remain sound without dividing by a rate interval.

LTV division and one-sided bounds
---------------------------------
LTV is evaluated with the workbook formula: ``debt / portfolio`` for strictly
positive portfolio and the exact fallback ``1.01`` for non-positive portfolio.
When the portfolio interval is strictly positive, division is sound. When it is
entirely non-positive, the result is exactly ``[1.01, 1.01]``. When it crosses
zero, a zero-debt interval gives ``[0, 1.01]``; otherwise a finite enclosure is
not generally available. In that case ``max_ltv`` is unavailable and the
evaluator preserves any independently justified one-sided bounds in
``max_ltv_lower_bound`` and ``max_ltv_upper_bound``. These bounds never
substitute a convenient finite value for an unbounded or unresolved interval.
They support division-free feasibility/infeasibility reasoning in the certified
optimizer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, DecimalException
from typing import Any, cast

from tests.support.ern import part52_workbook_formula as formula
from tests.support.ern.part52_workbook_interval import (
    DecimalInterval,
    IntervalContainmentError,
    monthly_rate_interval,
)

_REQUIRED_ROW_COLUMNS = ("date", "cpi", "spx_tr", "bond_10y", "ffr", "spx")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWELVE = Decimal("12")
_LTV_FLOOR = Decimal("1.01")


class UnsupportedPart52BranchError(ValueError):
    """Raised when an unsupported Part 52 branch is requested by a caller."""


@dataclass(frozen=True, slots=True)
class Part52WorkbookIntervalEvaluation:
    """Sound enclosures and one-sided bounds for the workbook metrics."""

    withdrawal_rate: DecimalInterval
    borrow_pct: DecimalInterval
    monthly_consumption: DecimalInterval
    min_net_worth: DecimalInterval
    terminal_net_worth: DecimalInterval
    max_ltv: DecimalInterval | None
    unresolved_reasons: tuple[str, ...] = ()
    max_ltv_lower_bound: Decimal | None = None
    max_ltv_upper_bound: Decimal | None = None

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
    b25: int
    m34: Decimal
    m36: int
    ae31: Decimal
    ae32: Decimal
    ae33: Decimal
    horizon_months: int
    terminal_net_worth_target: Decimal


@dataclass(frozen=True, slots=True)
class _LtvBounds:
    interval: DecimalInterval | None
    lower: Decimal | None
    upper: Decimal | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class _MonthState:
    portfolio_after: DecimalInterval
    debt_after: DecimalInterval
    ltv_bounds: _LtvBounds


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


def _af35_annual_rate_interval(inputs: _Inputs) -> DecimalInterval:
    return (
        DecimalInterval.point(inputs.b7) * DecimalInterval.point(inputs.ae31)
        + DecimalInterval.point(inputs.b8) * DecimalInterval.point(inputs.ae32)
    )


def _af35_monthly_rate_interval(inputs: _Inputs) -> DecimalInterval:
    return monthly_rate_interval(_af35_annual_rate_interval(inputs))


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

    m36_value = _required_input(inputs, "M36")
    if m36_value not in (_ZERO, _ONE):
        raise ValueError(f"Part 52 workbook input M36 must be 0 or 1, got {m36_value}")

    horizon_months = int(cohort.get("withdrawal_months", observation_count - 1))
    if horizon_months < 0:
        raise ValueError("Part 52 cohort withdrawal_months must be non-negative")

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
        b25=b25,
        m34=_required_input(inputs, "M34"),
        m36=int(m36_value),
        ae31=ae31,
        ae32=ae32,
        ae33=ae33,
        horizon_months=horizon_months,
        terminal_net_worth_target=formula._required_limit(limits, "terminal_net_worth"),
    )

    monthly_rate_interval(result.m34)
    _af35_monthly_rate_interval(result)
    monthly_rate_interval(ae33)
    return result


def _negate(interval: DecimalInterval) -> DecimalInterval:
    return DecimalInterval(
        interval.upper.copy_negate(),
        interval.lower.copy_negate(),
    )


def _pow_and_geometric_sum(
    base: DecimalInterval,
    exponent: int,
) -> tuple[DecimalInterval, DecimalInterval]:
    """Return enclosures of ``base**exponent`` and ``sum(base**k)``."""
    if exponent < 0:
        raise ValueError(f"interval geometric sum requires non-negative exponent, got {exponent}")
    one = DecimalInterval.point(_ONE)
    zero = DecimalInterval.point(_ZERO)
    if exponent == 0:
        return one, zero

    half_power, half_sum = _pow_and_geometric_sum(base, exponent // 2)
    even_power = half_power * half_power
    even_sum = half_sum + half_power * half_sum
    if exponent % 2 == 0:
        return even_power, even_sum
    return even_power * base, even_sum + even_power


def _future_value_interval(
    rate: DecimalInterval,
    periods: int,
    payment: DecimalInterval,
    present_value: DecimalInterval,
    *,
    payment_at_start: bool,
) -> DecimalInterval:
    one = DecimalInterval.point(_ONE)
    growth_factor = one + rate
    growth, geometric_sum = _pow_and_geometric_sum(growth_factor, periods)
    payment_factor = growth_factor if payment_at_start else one
    return _negate(
        present_value * growth
        + payment * payment_factor * geometric_sum
    )


def _solvency_fv_interval(
    *,
    b25: int,
    portfolio: DecimalInterval,
    debt: DecimalInterval,
    t: int,
    horizon_months: int,
    monthly_consumption: DecimalInterval,
    af35: DecimalInterval,
    af36: DecimalInterval,
) -> DecimalInterval:
    remaining_months = horizon_months - t
    if remaining_months < 0:
        raise ValueError(
            f"Part 52 solvency horizon {horizon_months} precedes terminal row t={t}"
        )
    if b25 == 4:
        fv_component = _future_value_interval(
            af35,
            remaining_months,
            monthly_consumption,
            _negate(portfolio),
            payment_at_start=True,
        )
    else:
        fv_component = DecimalInterval.point(_ZERO)
    debt_growth = (DecimalInterval.point(_ONE) + af36).pow_int(remaining_months)
    return fv_component - debt * debt_growth


def _possible_draw_flags(
    value: DecimalInterval,
    threshold: Decimal,
) -> tuple[int, ...]:
    if value.upper <= threshold:
        return (1,)
    if value.lower > threshold:
        return (0,)
    return (0, 1)


def _possible_repay_flags(
    drawdown: DecimalInterval,
    debt: DecimalInterval,
    b24: Decimal,
) -> tuple[int, ...]:
    if debt.upper <= _ZERO:
        return (0,)
    if debt.lower > _ZERO and drawdown.lower >= b24:
        return (1,)
    if drawdown.upper >= b24:
        return (0, 1)
    return (0,)


def _possible_portfolio_repay_flags(debt: DecimalInterval) -> tuple[int, ...]:
    if debt.lower > _ZERO:
        return (1,)
    if debt.upper > _ZERO:
        return (0, 1)
    return (0,)


def _branch_combinations_drawdown(
    drawdown: DecimalInterval,
    debt: DecimalInterval,
    b23: Decimal,
    b24: Decimal,
) -> tuple[tuple[int, int], ...]:
    combinations: list[tuple[int, int]] = []
    for draw_flag in _possible_draw_flags(drawdown, b23):
        if draw_flag == 1:
            combinations.append((1, 0))
            continue
        for repay_flag in _possible_repay_flags(drawdown, debt, b24):
            combinations.append((0, repay_flag))
    return tuple(combinations)


def _branch_combinations_solvency(
    solvency_fv: DecimalInterval,
    debt: DecimalInterval,
    terminal_net_worth_target: Decimal,
) -> tuple[tuple[int, int], ...]:
    combinations: list[tuple[int, int]] = []
    for draw_flag in _possible_draw_flags(solvency_fv, terminal_net_worth_target):
        if draw_flag == 1:
            combinations.append((1, 0))
            continue
        for repay_flag in _possible_portfolio_repay_flags(debt):
            combinations.append((0, repay_flag))
    return tuple(combinations)


def _ltv_bounds(
    debt: DecimalInterval,
    portfolio: DecimalInterval,
) -> _LtvBounds:
    if portfolio.lower > _ZERO:
        try:
            quotient = debt / portfolio
        except DecimalException as exc:
            return _LtvBounds(
                None,
                None,
                None,
                f"maximum LTV division exceeded Decimal precision or range: {exc}",
            )
        return _LtvBounds(quotient, quotient.lower, quotient.upper, None)
    if portfolio.upper <= _ZERO:
        point = DecimalInterval.point(_LTV_FLOOR)
        return _LtvBounds(point, _LTV_FLOOR, _LTV_FLOOR, None)
    if debt.lower == _ZERO and debt.upper == _ZERO:
        interval = DecimalInterval(_ZERO, _LTV_FLOOR)
        return _LtvBounds(interval, _ZERO, _LTV_FLOOR, None)

    reason = "maximum LTV denominator interval contains zero"
    if debt.upper <= _ZERO:
        return _LtvBounds(None, None, _LTV_FLOOR, reason)
    if debt.lower > _ZERO:
        try:
            quotient_lower = (
                DecimalInterval.point(debt.lower)
                / DecimalInterval.point(portfolio.upper)
            )
        except DecimalException as exc:
            return _LtvBounds(
                None,
                None,
                None,
                f"maximum LTV division exceeded Decimal precision or range: {exc}",
            )
        return _LtvBounds(
            None,
            min(_LTV_FLOOR, quotient_lower.lower),
            None,
            reason,
        )
    if debt.lower == _ZERO:
        return _LtvBounds(None, _ZERO, None, reason)
    return _LtvBounds(None, None, None, reason)


def _month_ltv_bounds(states: tuple[_MonthState, ...]) -> _LtvBounds:
    intervals = tuple(state.ltv_bounds.interval for state in states)
    if all(interval is not None for interval in intervals):
        hull = cast(DecimalInterval, intervals[0])
        for candidate in intervals[1:]:
            hull = hull.hull(cast(DecimalInterval, candidate))
        interval: DecimalInterval | None = hull
    else:
        interval = None

    lowers = tuple(state.ltv_bounds.lower for state in states)
    if all(lower is not None for lower in lowers):
        lower: Decimal | None = min(cast(Decimal, value) for value in lowers)
    else:
        lower = None

    uppers = tuple(state.ltv_bounds.upper for state in states)
    if all(upper is not None for upper in uppers):
        upper: Decimal | None = max(cast(Decimal, value) for value in uppers)
    else:
        upper = None

    reason = next(
        (
            state.ltv_bounds.reason
            for state in states
            if state.ltv_bounds.reason is not None
        ),
        None,
    )
    return _LtvBounds(interval, lower, upper, reason)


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
        ltv_bounds=_ltv_bounds(debt_after, portfolio_after),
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
        ltv_bounds=_LtvBounds(None, None, None, None),
    )


def _drawdown_step(
    previous: DecimalInterval,
    series: tuple[DecimalInterval, ...],
    t: int,
    *,
    cpi_ratio: DecimalInterval | None = None,
) -> DecimalInterval:
    ratio = series[t] / series[t - 1]
    if cpi_ratio is not None:
        ratio = ratio / cpi_ratio
    raw = (DecimalInterval.point(_ONE) + previous) * ratio - DecimalInterval.point(_ONE)
    return DecimalInterval.point(_ZERO).min(raw)


def evaluate_part52_workbook_interval(
    spec: dict[str, Any],
    rows: tuple[dict[str, str], ...],
    *,
    withdrawal_rate: DecimalInterval,
    borrow_pct: DecimalInterval,
) -> Part52WorkbookIntervalEvaluation:
    """Return sound enclosures for all recovered B25 workbook branches."""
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
    spx = tuple(DecimalInterval.point(_decimal(row["spx"])) for row in rows)
    spx_tr = tuple(DecimalInterval.point(_decimal(row["spx_tr"])) for row in rows)
    bond_10y = tuple(DecimalInterval.point(_decimal(row["bond_10y"])) for row in rows)
    ffr = tuple(DecimalInterval.point(_decimal(row["ffr"])) for row in rows)

    monthly_consumption = b5 * withdrawal_rate / twelve
    b9_over_twelve = b9 / twelve
    b20_over_twelve = b20 / twelve
    m35 = monthly_rate_interval(inputs.m34) if inputs.m36 == 1 else None
    af35 = _af35_monthly_rate_interval(inputs) if inputs.b25 == 4 else None
    af36 = monthly_rate_interval(inputs.ae33) if inputs.b25 == 4 else None

    portfolio = b5
    debt = zero
    net_worth = portfolio - debt
    min_net_worth = net_worth
    terminal_net_worth: DecimalInterval | None = None
    max_ltv: DecimalInterval | None = None
    max_ltv_lower_bound: Decimal | None = None
    max_ltv_upper_bound: Decimal | None = None
    max_ltv_upper_unbounded = False
    max_ltv_unresolved = False
    unresolved_reasons: list[str] = []

    portfolio_after = b5
    debt_after = zero
    drawdown = zero

    def record_ltv(row_number: int, bounds: _LtvBounds) -> None:
        nonlocal max_ltv
        nonlocal max_ltv_lower_bound
        nonlocal max_ltv_upper_bound
        nonlocal max_ltv_upper_unbounded
        nonlocal max_ltv_unresolved

        if bounds.interval is None:
            if not max_ltv_unresolved:
                max_ltv_unresolved = True
                reason = bounds.reason or "maximum LTV denominator interval contains zero"
                unresolved_reasons.append(f"row {row_number}: {reason}")
        elif max_ltv is None:
            max_ltv = bounds.interval
        else:
            max_ltv = max_ltv.max(bounds.interval)

        if bounds.lower is not None:
            max_ltv_lower_bound = (
                bounds.lower
                if max_ltv_lower_bound is None
                else max(max_ltv_lower_bound, bounds.lower)
            )

        if bounds.upper is None:
            max_ltv_upper_unbounded = True
            max_ltv_upper_bound = None
        elif not max_ltv_upper_unbounded:
            max_ltv_upper_bound = (
                bounds.upper
                if max_ltv_upper_bound is None
                else max(max_ltv_upper_bound, bounds.upper)
            )

    for t in range(observation_count):
        cpi_ratio: DecimalInterval | None = None
        if t > 0:
            cpi_ratio = cpi[t] / cpi[t - 1]
            spx_real_return = spx_tr[t] / spx_tr[t - 1] / cpi_ratio - one
            bond_real_return = bond_10y[t] / bond_10y[t - 1] / cpi_ratio - one
            portfolio_real_return = (
                spx_real_return * b7 + bond_real_return * b8 - b9_over_twelve
            )
            if inputs.m36 == 1:
                if m35 is None:
                    raise IntervalContainmentError("M36=1 requires a monthly rate")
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
                record_ltv(40 + t, _ltv_bounds(debt, portfolio))
                continue

            if inputs.b25 == 1:
                drawdown = _drawdown_step(drawdown, spx, t)
            elif inputs.b25 == 2:
                drawdown = _drawdown_step(drawdown, spx_tr, t)
            elif inputs.b25 == 3:
                assert cpi_ratio is not None
                drawdown = _drawdown_step(drawdown, spx_tr, t, cpi_ratio=cpi_ratio)

        if inputs.b25 == 4:
            if af35 is None or af36 is None:
                raise IntervalContainmentError("B25=4 requires solvency rate intervals")
            solvency_fv = _solvency_fv_interval(
                b25=inputs.b25,
                portfolio=portfolio,
                debt=debt,
                t=t,
                horizon_months=inputs.horizon_months,
                monthly_consumption=monthly_consumption,
                af35=af35,
                af36=af36,
            )
            branches = _branch_combinations_solvency(
                solvency_fv,
                debt,
                inputs.terminal_net_worth_target,
            )
        else:
            branches = _branch_combinations_drawdown(drawdown, debt, b23, b24)

        states: list[_MonthState] = []
        for draw_flag, repay_flag in branches:
            states.append(
                _apply_branch(
                    portfolio=portfolio,
                    debt=debt,
                    consumption=monthly_consumption,
                    borrow_pct=borrow_pct,
                    b22=b22,
                    draw_flag=draw_flag,
                    repay_flag=repay_flag,
                )
            )

        record_ltv(40 + t, _month_ltv_bounds(tuple(states)))
        merged = _merge_states(tuple(states))
        portfolio_after = merged.portfolio_after
        debt_after = merged.debt_after

    if terminal_net_worth is None:
        raise RuntimeError("Part 52 interval evaluator did not reach the terminal row")

    if max_ltv_unresolved or max_ltv is None:
        final_max_ltv = None
        final_lower_bound = max_ltv_lower_bound
        final_upper_bound = (
            None if max_ltv_upper_unbounded else max_ltv_upper_bound
        )
    else:
        final_max_ltv = max_ltv
        final_lower_bound = max_ltv.lower
        final_upper_bound = max_ltv.upper

    return Part52WorkbookIntervalEvaluation(
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
        monthly_consumption=monthly_consumption,
        min_net_worth=min_net_worth,
        terminal_net_worth=terminal_net_worth,
        max_ltv=final_max_ltv,
        unresolved_reasons=tuple(unresolved_reasons),
        max_ltv_lower_bound=final_lower_bound,
        max_ltv_upper_bound=final_upper_bound,
    )


__all__ = [
    "Part52WorkbookIntervalEvaluation",
    "UnsupportedPart52BranchError",
    "evaluate_part52_workbook_interval",
]
