"""Independent formula-level evaluation of the Part 52 workbook cohort.

This module deliberately does not import or call the production Part 52
trajectory kernel. It evaluates the workbook's recurrence directly from the
cached ``Return Data`` fixture and the recovered Solver-specification artifact.

The workbook's effective cohort is ``1965-10..1995-10``: 360 withdrawal months
plus one terminal valuation month. The terminal row applies market growth to
the portfolio and debt but performs no withdrawal or loan draw.

The legacy ``draw_threshold_hit`` and ``repay_signal`` fields are aliases for
the selected ``B25`` branch flags (workbook ``AP``/``AU``). They are not fixed
mappings to the real-branch cells ``AN``/``AS``. The branch-specific
``spx_*``, ``real_*``, and ``portfolio_*`` fields retain their actual workbook
column mappings.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast

FIXTURE_PATH = (
    Path(__file__).resolve().parents[2] / "fixtures" / "ern" / "part52_solver_workbook_1965_10.csv"
)
TRAJECTORY_PATH = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "ern"
    / "part52_solver_workbook_1965_10_trajectory.csv"
)
SPEC_PATH = (
    Path(__file__).resolve().parents[2] / "fixtures" / "ern" / "part52_solver_workbook_spec.json"
)

_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWELVE = Decimal("12")
_LTV_FLOOR = Decimal("1.01")
_RATE_TOLERANCE = Decimal("1e-24")
_RATE_MAX_BISECTIONS = 256
_REQUIRED_ROW_COLUMNS = ("date", "cpi", "spx_tr", "bond_10y", "ffr", "spx")


@dataclass(frozen=True)
class Part52WorkbookMonth:
    """One evaluated row of the workbook's ``Calc`` sheet."""

    row: int
    t: int
    date: date
    portfolio: Decimal
    debt: Decimal
    net_worth: Decimal
    consumption: Decimal | None
    withdraw: Decimal | None
    loan_draw: Decimal | None
    debt_after_draw: Decimal
    portfolio_after_withdrawal: Decimal
    net_worth_after: Decimal
    ltv: Decimal
    real_drawdown: Decimal | None
    # Selected-branch aliases (workbook AP/AU), not fixed AN/AS mappings.
    draw_threshold_hit: int | None
    draw_flag: int | None
    repay_signal: int | None
    repay_flag: int | None
    portfolio_real_return: Decimal | None
    debt_real_rate: Decimal | None
    spx_drawdown: Decimal | None = None
    spx_tr_drawdown: Decimal | None = None
    solvency_fv: Decimal | None = None
    on_track: int | None = None
    spx_draw_flag: int | None = None
    spx_tr_draw_flag: int | None = None
    real_draw_flag: int | None = None
    portfolio_draw_flag: int | None = None
    spx_repay_flag: int | None = None
    spx_tr_repay_flag: int | None = None
    real_repay_flag: int | None = None
    portfolio_repay_flag: int | None = None


@dataclass(frozen=True)
class Part52WorkbookEvaluation:
    """Metrics from one formula-level workbook evaluation."""

    withdrawal_rate: Decimal
    borrow_pct: Decimal
    monthly_consumption: Decimal
    months: tuple[Part52WorkbookMonth, ...]
    min_net_worth_target: Decimal
    terminal_net_worth_target: Decimal
    max_ltv_limit: Decimal
    borrow_pct_limit: Decimal

    @property
    def withdrawal_months(self) -> int:
        return len(self.months) - 1

    @property
    def final_portfolio(self) -> Decimal:
        return self.months[-1].portfolio

    @property
    def final_debt(self) -> Decimal:
        return self.months[-1].debt

    @property
    def final_net_worth(self) -> Decimal:
        return self.months[-1].net_worth

    @property
    def min_net_worth(self) -> Decimal:
        return min(month.net_worth for month in self.months)

    @property
    def max_ltv(self) -> Decimal:
        return max(month.ltv for month in self.months)

    @property
    def draw_months(self) -> int:
        return sum(1 for month in self.months if month.draw_flag == 1)

    @property
    def repayment_months(self) -> int:
        return sum(1 for month in self.months if month.repay_flag == 1)

    @property
    def min_net_worth_ok(self) -> bool:
        return self.min_net_worth >= self.min_net_worth_target

    @property
    def terminal_net_worth_ok(self) -> bool:
        return self.final_net_worth >= self.terminal_net_worth_target

    @property
    def max_ltv_ok(self) -> bool:
        return self.max_ltv <= self.max_ltv_limit

    @property
    def borrow_pct_ok(self) -> bool:
        return self.borrow_pct <= self.borrow_pct_limit

    @property
    def strictly_feasible(self) -> bool:
        return (
            self.min_net_worth_ok
            and self.terminal_net_worth_ok
            and self.max_ltv_ok
            and self.borrow_pct_ok
        )


def load_spec(path: Path = SPEC_PATH) -> dict[str, Any]:
    """Load the recovered workbook Solver specification."""
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("Part 52 Solver specification must be a JSON object")
    return data


def load_input_rows(
    path: Path = FIXTURE_PATH,
) -> tuple[dict[str, str], ...]:
    """Load the exact workbook cohort input fixture."""
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["date", "cpi", "spx_tr", "bond_10y", "ffr", "spx"]:
            raise ValueError(f"Unexpected Part 52 fixture columns: {reader.fieldnames!r}")
        return tuple({key: value or "" for key, value in row.items()} for row in reader)


def load_trajectory_rows(
    path: Path = TRAJECTORY_PATH,
) -> tuple[dict[str, str], ...]:
    """Load the cached workbook trajectory fixture."""
    with path.open(newline="", encoding="utf-8") as handle:
        return tuple(
            {key: value or "" for key, value in row.items()} for row in csv.DictReader(handle)
        )


def _decimal(value: object) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"Part 52 numeric value is invalid: {value!r}") from exc


def _ltv(debt: Decimal, portfolio: Decimal) -> Decimal:
    if portfolio > _ZERO:
        return debt / portfolio
    return _LTV_FLOOR


def _required_mapping(mapping: dict[str, Any], key: str, context: str) -> dict[str, Any]:
    value = mapping.get(key)
    if not isinstance(value, dict):
        raise ValueError(f"{context} is missing required object {key!r}")
    return cast(dict[str, Any], value)


def _required_input(inputs: dict[str, Any], cell: str) -> Decimal:
    if cell not in inputs:
        raise ValueError(f"Part 52 workbook inputs are missing required cell {cell!r}")
    return _decimal(inputs[cell])


def _required_limit(limits: dict[str, Any], key: str) -> Decimal:
    limit = limits.get(key)
    if not isinstance(limit, dict) or "value" not in limit:
        raise ValueError(f"Part 52 limits are missing required value {key!r}")
    return _decimal(limit["value"])


def _validate_rows(rows: tuple[dict[str, str], ...]) -> None:
    if not rows:
        raise ValueError("Part 52 input rows must not be empty")
    for row in rows:
        missing = [column for column in _REQUIRED_ROW_COLUMNS if column not in row]
        if missing:
            raise ValueError(
                f"Part 52 input rows are missing required columns: {', '.join(missing)}"
            )


def _monthly_rate(annual_rate: Decimal) -> Decimal:
    return (_ONE + annual_rate) ** (_ONE / _TWELVE) - _ONE


def _future_value(
    rate: Decimal,
    periods: int,
    payment: Decimal,
    present_value: Decimal,
    *,
    payment_at_start: bool,
) -> Decimal:
    if rate == _ZERO:
        return -(present_value + payment * Decimal(periods))
    growth = (_ONE + rate) ** periods
    payment_factor = _ONE + rate if payment_at_start else _ONE
    return -(
        present_value * growth
        + payment * payment_factor * (growth - _ONE) / rate
    )


def excel_rate(
    periods: int,
    payment: Decimal,
    present_value: Decimal,
    future_value: Decimal,
    *,
    payment_at_start: bool,
    guess: Decimal = Decimal("0.04"),
) -> Decimal:
    """Solve Excel ``RATE(periods, payment, present_value, future_value, type, guess)``.

    The equation solved is the workbook-compatible future-value identity
    ``FV(rate, periods, payment, present_value, type) - future_value = 0``.
    A deterministic bisection is used from a bracket around the supplied guess,
    falling back to expanding the upper bracket when necessary. Convergence is
    reached when the bracket width is at most ``1e-24``.
    """
    if periods <= 0:
        raise ValueError(f"Excel RATE periods must be positive, got {periods}")
    if guess <= -_ONE:
        raise ValueError(f"Excel RATE guess must be greater than -1, got {guess}")

    def residual(rate: Decimal) -> Decimal:
        return (
            _future_value(
                rate,
                periods,
                payment,
                present_value,
                payment_at_start=payment_at_start,
            )
            - future_value
        )

    zero_residual = residual(_ZERO)
    if zero_residual == _ZERO:
        return _ZERO

    low = Decimal("-0.999999999999")
    low_residual = residual(low)
    high = max(guess, Decimal("0.1"))
    high_residual = residual(high)
    if high_residual == _ZERO:
        return high
    while (low_residual > _ZERO) == (high_residual > _ZERO):
        high *= _TWELVE / Decimal("10")
        high_residual = residual(high)
        if high > Decimal("1e9"):
            raise ValueError("Excel RATE could not bracket a sign-changing rate")

    for _ in range(_RATE_MAX_BISECTIONS):
        midpoint = (low + high) / Decimal("2")
        if midpoint in (low, high):
            break
        midpoint_residual = residual(midpoint)
        if midpoint_residual == _ZERO:
            return midpoint
        if (low_residual > _ZERO) == (midpoint_residual > _ZERO):
            low = midpoint
            low_residual = midpoint_residual
        else:
            high = midpoint
            high_residual = midpoint_residual
        if high - low <= _RATE_TOLERANCE:
            break
    return (low + high) / Decimal("2")


def baseline_swr(
    evaluation: Part52WorkbookEvaluation,
    *,
    fv_target: Decimal,
) -> Decimal:
    """Reproduce ``Calc!B10`` from the cumulative real-return series.

    Workbook formula: ``(O40-B6)/SUM(O40:O399)*12``, where ``O400=1`` and
    ``O[r]=O[r+1]*(1+N[r+1])`` for the portfolio real return ``N``.
    """
    real_returns: list[Decimal] = []
    for month in evaluation.months[1:]:
        if month.portfolio_real_return is None:
            raise ValueError(f"Month t={month.t} has no portfolio real return")
        real_returns.append(month.portfolio_real_return)
    if not real_returns:
        raise ValueError("Baseline SWR requires at least one return period")
    cumulative_series: list[Decimal] = []
    cumulative = _ONE
    for real_return in reversed(real_returns):
        cumulative *= _ONE + real_return
        cumulative_series.append(cumulative)
    denominator = sum(cumulative_series, _ZERO)
    if denominator == _ZERO:
        raise ValueError("Baseline SWR cumulative-return denominator is zero")
    return (cumulative_series[-1] - fv_target) / denominator * _TWELVE


def real_irr(
    evaluation: Part52WorkbookEvaluation,
    *,
    guess: Decimal = Decimal("0.04"),
) -> Decimal:
    """Reproduce ``Calc!B18``: annualized Excel ``RATE`` on terminal net worth."""
    starting_value = evaluation.months[0].portfolio
    monthly_rate = excel_rate(
        evaluation.withdrawal_months,
        evaluation.monthly_consumption,
        -starting_value,
        evaluation.final_net_worth,
        payment_at_start=True,
        guess=guess,
    )
    return (_ONE + monthly_rate) ** _TWELVE - _ONE


@dataclass(frozen=True)
class _BranchState:
    spx_drawdown: Decimal
    spx_tr_drawdown: Decimal
    real_drawdown: Decimal
    solvency_fv: Decimal
    on_track: int
    spx_draw_flag: int
    spx_tr_draw_flag: int
    real_draw_flag: int
    portfolio_draw_flag: int
    spx_repay_flag: int
    spx_tr_repay_flag: int
    real_repay_flag: int
    portfolio_repay_flag: int

    def draw_flags(self) -> tuple[int, int, int, int]:
        return (
            self.spx_draw_flag,
            self.spx_tr_draw_flag,
            self.real_draw_flag,
            self.portfolio_draw_flag,
        )

    def repay_flags(self) -> tuple[int, int, int, int]:
        return (
            self.spx_repay_flag,
            self.spx_tr_repay_flag,
            self.real_repay_flag,
            self.portfolio_repay_flag,
        )


def _branch_state(
    *,
    spx_drawdown: Decimal,
    spx_tr_drawdown: Decimal,
    real_drawdown: Decimal,
    solvency_fv: Decimal,
    debt: Decimal,
    b23: Decimal,
    b24: Decimal,
    terminal_net_worth_target: Decimal,
) -> _BranchState:
    spx_draw_flag = 1 if spx_drawdown <= b23 else 0
    spx_tr_draw_flag = 1 if spx_tr_drawdown <= b23 else 0
    real_draw_flag = 1 if real_drawdown <= b23 else 0
    on_track = 1 if solvency_fv > terminal_net_worth_target else 0
    portfolio_draw_flag = 1 - on_track
    spx_repay_flag = (
        1 if (spx_draw_flag == 0 and debt > _ZERO and spx_drawdown >= b24) else 0
    )
    spx_tr_repay_flag = (
        1 if (spx_tr_draw_flag == 0 and debt > _ZERO and spx_tr_drawdown >= b24) else 0
    )
    real_repay_flag = (
        1 if (real_draw_flag == 0 and debt > _ZERO and real_drawdown >= b24) else 0
    )
    portfolio_repay_flag = (
        1 if (portfolio_draw_flag == 0 and debt > _ZERO) else 0
    )
    return _BranchState(
        spx_drawdown=spx_drawdown,
        spx_tr_drawdown=spx_tr_drawdown,
        real_drawdown=real_drawdown,
        solvency_fv=solvency_fv,
        on_track=on_track,
        spx_draw_flag=spx_draw_flag,
        spx_tr_draw_flag=spx_tr_draw_flag,
        real_draw_flag=real_draw_flag,
        portfolio_draw_flag=portfolio_draw_flag,
        spx_repay_flag=spx_repay_flag,
        spx_tr_repay_flag=spx_tr_repay_flag,
        real_repay_flag=real_repay_flag,
        portfolio_repay_flag=portfolio_repay_flag,
    )


def _solvency_fv(
    *,
    b25: int,
    portfolio: Decimal,
    debt: Decimal,
    t: int,
    horizon_months: int,
    monthly_consumption: Decimal,
    af35: Decimal,
    af36: Decimal,
) -> Decimal:
    remaining_months = horizon_months - t
    if b25 == 4:
        fv_component = _future_value(
            af35,
            remaining_months,
            monthly_consumption,
            -portfolio,
            payment_at_start=True,
        )
    else:
        fv_component = _ZERO
    return fv_component - debt * (_ONE + af36) ** remaining_months


def evaluate_part52_workbook(
    spec: dict[str, Any],
    rows: tuple[dict[str, str], ...],
    *,
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
) -> Part52WorkbookEvaluation:
    """Evaluate the workbook recurrence for one WR/Borrow% pair.

    The evaluator implements the workbook's actual formulas for the single
    effective cohort. It is not a production simulation path and exposes no
    optimizer.
    """
    cohort = _required_mapping(spec, "cohort", "Part 52 specification")
    if "observation_count" not in cohort:
        raise ValueError("Part 52 cohort is missing required key 'observation_count'")
    observation_count = int(cohort["observation_count"])
    _validate_rows(rows)
    if len(rows) != observation_count:
        raise ValueError(
            f"Input rows {len(rows)} do not match cohort observation count {observation_count}"
        )

    inputs = _required_mapping(spec, "workbook_inputs", "Part 52 specification")
    limits = _required_mapping(spec, "limits", "Part 52 specification")
    b5 = _required_input(inputs, "B5")
    b7 = _required_input(inputs, "B7")
    b8 = _required_input(inputs, "B8")
    b9 = _required_input(inputs, "B9")
    b20 = _required_input(inputs, "B20")
    b22 = _required_input(inputs, "B22")
    b23 = _required_input(inputs, "B23")
    b24 = _required_input(inputs, "B24")
    b25_value = _required_input(inputs, "B25")
    if b25_value != b25_value.to_integral_value():
        raise ValueError(f"Part 52 workbook input B25 must be an integer, got {b25_value}")
    b25 = int(b25_value)
    if b25 not in (1, 2, 3, 4):
        raise ValueError(f"Part 52 workbook input B25 must be one of 1, 2, 3, 4, got {b25}")
    m34 = _required_input(inputs, "M34")
    m36_value = _required_input(inputs, "M36")
    if m36_value not in (_ZERO, _ONE):
        raise ValueError(f"Part 52 workbook input M36 must be 0 or 1, got {m36_value}")
    m36 = int(m36_value)
    ae31 = _required_input(inputs, "AE31")
    ae32 = _required_input(inputs, "AE32")
    ae33 = _required_input(inputs, "AE33")

    min_net_worth_target = _required_limit(limits, "min_net_worth")
    terminal_net_worth_target = _required_limit(limits, "terminal_net_worth")
    max_ltv_limit = _required_limit(limits, "max_ltv")
    borrow_pct_limit = _required_limit(limits, "borrow_pct_upper")

    cpi = tuple(_decimal(row["cpi"]) for row in rows)
    spx = tuple(_decimal(row["spx"]) for row in rows)
    spx_tr = tuple(_decimal(row["spx_tr"]) for row in rows)
    bond_10y = tuple(_decimal(row["bond_10y"]) for row in rows)
    ffr = tuple(_decimal(row["ffr"]) for row in rows)
    dates = tuple(date.fromisoformat(row["date"]) for row in rows)

    monthly_consumption = b5 * withdrawal_rate / _TWELVE
    m35 = _monthly_rate(m34)
    af35 = _monthly_rate(b7 * ae31 + b8 * ae32)
    af36 = _monthly_rate(ae33)
    horizon_months = int(cohort.get("withdrawal_months", observation_count - 1))
    months: list[Part52WorkbookMonth] = []

    portfolio = b5
    debt = _ZERO
    net_worth = portfolio - debt
    consumption = monthly_consumption
    spx_drawdown = _ZERO
    spx_tr_drawdown = _ZERO
    real_drawdown = _ZERO
    solvency_fv = _solvency_fv(
        b25=b25,
        portfolio=portfolio,
        debt=debt,
        t=0,
        horizon_months=horizon_months,
        monthly_consumption=monthly_consumption,
        af35=af35,
        af36=af36,
    )
    branch = _branch_state(
        spx_drawdown=spx_drawdown,
        spx_tr_drawdown=spx_tr_drawdown,
        real_drawdown=real_drawdown,
        solvency_fv=solvency_fv,
        debt=debt,
        b23=b23,
        b24=b24,
        terminal_net_worth_target=terminal_net_worth_target,
    )
    # These legacy fields intentionally alias the selected B25 branch (AP/AU).
    draw_threshold_hit = branch.draw_flags()[b25 - 1]
    draw_flag = draw_threshold_hit
    repay_signal = branch.repay_flags()[b25 - 1]
    repay_flag = repay_signal
    loan_draw = consumption * borrow_pct * draw_flag - repay_flag * min(debt, consumption * b22)
    withdraw = consumption - loan_draw
    debt_after_draw = loan_draw + debt
    portfolio_after_withdrawal = portfolio - withdraw
    net_worth_after = portfolio_after_withdrawal - debt_after_draw
    months.append(
        Part52WorkbookMonth(
            row=40,
            t=0,
            date=dates[0],
            portfolio=portfolio,
            debt=debt,
            net_worth=net_worth,
            consumption=consumption,
            withdraw=withdraw,
            loan_draw=loan_draw,
            debt_after_draw=debt_after_draw,
            portfolio_after_withdrawal=portfolio_after_withdrawal,
            net_worth_after=net_worth_after,
            ltv=_ltv(debt_after_draw, portfolio_after_withdrawal),
            real_drawdown=real_drawdown,
            draw_threshold_hit=draw_threshold_hit,
            draw_flag=draw_flag,
            repay_signal=repay_signal,
            repay_flag=repay_flag,
            portfolio_real_return=None,
            debt_real_rate=None,
            spx_drawdown=branch.spx_drawdown,
            spx_tr_drawdown=branch.spx_tr_drawdown,
            solvency_fv=branch.solvency_fv,
            on_track=branch.on_track,
            spx_draw_flag=branch.spx_draw_flag,
            spx_tr_draw_flag=branch.spx_tr_draw_flag,
            real_draw_flag=branch.real_draw_flag,
            portfolio_draw_flag=branch.portfolio_draw_flag,
            spx_repay_flag=branch.spx_repay_flag,
            spx_tr_repay_flag=branch.spx_tr_repay_flag,
            real_repay_flag=branch.real_repay_flag,
            portfolio_repay_flag=branch.portfolio_repay_flag,
        )
    )

    previous = months[0]
    for t in range(1, observation_count):
        row_number = 40 + t
        cpi_ratio = cpi[t] / cpi[t - 1]
        spx_real_return = spx_tr[t] / spx_tr[t - 1] / cpi_ratio - _ONE
        bond_real_return = bond_10y[t] / bond_10y[t - 1] / cpi_ratio - _ONE
        portfolio_real_return = spx_real_return * b7 + bond_real_return * b8 - b9 / _TWELVE
        if m36 == 1:
            debt_real_rate = m35
        else:
            debt_real_rate = (
                _ONE + ffr[t - 1] / _TWELVE + b20 / _TWELVE
            ) / cpi_ratio - _ONE

        portfolio = previous.portfolio_after_withdrawal * (_ONE + portfolio_real_return)
        debt = previous.debt_after_draw * (_ONE + debt_real_rate)
        net_worth = portfolio - debt

        if t == observation_count - 1:
            solvency_fv = _solvency_fv(
                b25=b25,
                portfolio=portfolio,
                debt=debt,
                t=t,
                horizon_months=horizon_months,
                monthly_consumption=monthly_consumption,
                af35=af35,
                af36=af36,
            )
            on_track = 1 if solvency_fv > terminal_net_worth_target else 0
            months.append(
                Part52WorkbookMonth(
                    row=row_number,
                    t=t,
                    date=dates[t],
                    portfolio=portfolio,
                    debt=debt,
                    net_worth=net_worth,
                    consumption=None,
                    withdraw=None,
                    loan_draw=None,
                    debt_after_draw=debt,
                    portfolio_after_withdrawal=portfolio,
                    net_worth_after=net_worth,
                    ltv=_ltv(debt, portfolio),
                    real_drawdown=None,
                    draw_threshold_hit=None,
                    draw_flag=None,
                    repay_signal=None,
                    repay_flag=None,
                    portfolio_real_return=portfolio_real_return,
                    debt_real_rate=debt_real_rate,
                    solvency_fv=solvency_fv,
                    on_track=on_track,
                )
            )
            continue

        if (
            previous.spx_drawdown is None
            or previous.spx_tr_drawdown is None
            or previous.real_drawdown is None
        ):
            raise ValueError("Previous non-terminal month has no drawdown value")
        spx_drawdown = min(
            _ZERO,
            (_ONE + previous.spx_drawdown) * spx[t] / spx[t - 1] - _ONE,
        )
        spx_tr_drawdown = min(
            _ZERO,
            (_ONE + previous.spx_tr_drawdown) * spx_tr[t] / spx_tr[t - 1] - _ONE,
        )
        real_drawdown = min(
            _ZERO,
            (_ONE + previous.real_drawdown) * spx_tr[t] / spx_tr[t - 1] / cpi_ratio - _ONE,
        )
        solvency_fv = _solvency_fv(
            b25=b25,
            portfolio=portfolio,
            debt=debt,
            t=t,
            horizon_months=horizon_months,
            monthly_consumption=monthly_consumption,
            af35=af35,
            af36=af36,
        )
        branch = _branch_state(
            spx_drawdown=spx_drawdown,
            spx_tr_drawdown=spx_tr_drawdown,
            real_drawdown=real_drawdown,
            solvency_fv=solvency_fv,
            debt=debt,
            b23=b23,
            b24=b24,
            terminal_net_worth_target=terminal_net_worth_target,
        )
        # These legacy fields intentionally alias the selected B25 branch (AP/AU).
        draw_threshold_hit = branch.draw_flags()[b25 - 1]
        draw_flag = draw_threshold_hit
        repay_signal = branch.repay_flags()[b25 - 1]
        repay_flag = repay_signal
        consumption = monthly_consumption
        loan_draw = consumption * borrow_pct * draw_flag - repay_flag * min(debt, consumption * b22)
        withdraw = consumption - loan_draw
        debt_after_draw = loan_draw + debt
        portfolio_after_withdrawal = portfolio - withdraw
        net_worth_after = portfolio_after_withdrawal - debt_after_draw
        months.append(
            Part52WorkbookMonth(
                row=row_number,
                t=t,
                date=dates[t],
                portfolio=portfolio,
                debt=debt,
                net_worth=net_worth,
                consumption=consumption,
                withdraw=withdraw,
                loan_draw=loan_draw,
                debt_after_draw=debt_after_draw,
                portfolio_after_withdrawal=portfolio_after_withdrawal,
                net_worth_after=net_worth_after,
                ltv=_ltv(debt_after_draw, portfolio_after_withdrawal),
                real_drawdown=real_drawdown,
                draw_threshold_hit=draw_threshold_hit,
                draw_flag=draw_flag,
                repay_signal=repay_signal,
                repay_flag=repay_flag,
                portfolio_real_return=portfolio_real_return,
                debt_real_rate=debt_real_rate,
                spx_drawdown=branch.spx_drawdown,
                spx_tr_drawdown=branch.spx_tr_drawdown,
                solvency_fv=branch.solvency_fv,
                on_track=branch.on_track,
                spx_draw_flag=branch.spx_draw_flag,
                spx_tr_draw_flag=branch.spx_tr_draw_flag,
                real_draw_flag=branch.real_draw_flag,
                portfolio_draw_flag=branch.portfolio_draw_flag,
                spx_repay_flag=branch.spx_repay_flag,
                spx_tr_repay_flag=branch.spx_tr_repay_flag,
                real_repay_flag=branch.real_repay_flag,
                portfolio_repay_flag=branch.portfolio_repay_flag,
            )
        )
        previous = months[-1]

    return Part52WorkbookEvaluation(
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
        monthly_consumption=monthly_consumption,
        months=tuple(months),
        min_net_worth_target=min_net_worth_target,
        terminal_net_worth_target=terminal_net_worth_target,
        max_ltv_limit=max_ltv_limit,
        borrow_pct_limit=borrow_pct_limit,
    )


__all__ = [
    "FIXTURE_PATH",
    "SPEC_PATH",
    "TRAJECTORY_PATH",
    "Part52WorkbookEvaluation",
    "Part52WorkbookMonth",
    "baseline_swr",
    "evaluate_part52_workbook",
    "excel_rate",
    "load_input_rows",
    "load_spec",
    "load_trajectory_rows",
    "real_irr",
]
