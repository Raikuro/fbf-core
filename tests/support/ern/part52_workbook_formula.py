"""Independent formula-level evaluation of the Part 52 workbook cohort.

This module deliberately does not import or call the production Part 52
trajectory kernel. It evaluates the workbook's recurrence directly from the
cached ``Return Data`` fixture and the recovered Solver-specification artifact.

The workbook's effective cohort is ``1965-10..1995-10``: 360 withdrawal months
plus one terminal valuation month. The terminal row applies market growth to
the portfolio and debt but performs no withdrawal or loan draw.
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
_REQUIRED_ROW_COLUMNS = ("date", "cpi", "spx_tr", "bond_10y", "ffr")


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
    draw_threshold_hit: int | None
    draw_flag: int | None
    repay_signal: int | None
    repay_flag: int | None
    portfolio_real_return: Decimal | None
    debt_real_rate: Decimal | None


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
        if reader.fieldnames != ["date", "cpi", "spx_tr", "bond_10y", "ffr"]:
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


def _active_trigger_flags(
    real_drawdown: Decimal,
    debt: Decimal,
    b23: Decimal,
    b24: Decimal,
) -> tuple[int, int, int, int]:
    draw_threshold_hit = 1 if real_drawdown <= b23 else 0
    draw_flag = draw_threshold_hit
    repay_signal = (
        1 if (draw_threshold_hit == 0 and debt > _ZERO and real_drawdown >= b24) else 0
    )
    repay_flag = repay_signal
    return draw_threshold_hit, draw_flag, repay_signal, repay_flag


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
    if b25 != 3:
        raise ValueError(
            f"This single-cohort evaluator supports the active workbook DD model B25=3, got {b25}"
        )

    min_net_worth_target = _required_limit(limits, "min_net_worth")
    terminal_net_worth_target = _required_limit(limits, "terminal_net_worth")
    max_ltv_limit = _required_limit(limits, "max_ltv")
    borrow_pct_limit = _required_limit(limits, "borrow_pct_upper")

    cpi = tuple(_decimal(row["cpi"]) for row in rows)
    spx_tr = tuple(_decimal(row["spx_tr"]) for row in rows)
    bond_10y = tuple(_decimal(row["bond_10y"]) for row in rows)
    ffr = tuple(_decimal(row["ffr"]) for row in rows)
    dates = tuple(date.fromisoformat(row["date"]) for row in rows)

    monthly_consumption = b5 * withdrawal_rate / _TWELVE
    months: list[Part52WorkbookMonth] = []

    portfolio = b5
    debt = _ZERO
    net_worth = portfolio - debt
    consumption = monthly_consumption
    real_drawdown = _ZERO
    draw_threshold_hit, draw_flag, repay_signal, repay_flag = _active_trigger_flags(
        real_drawdown,
        debt,
        b23,
        b24,
    )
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
        )
    )

    previous = months[0]
    for t in range(1, observation_count):
        row_number = 40 + t
        cpi_ratio = cpi[t] / cpi[t - 1]
        spx_real_return = spx_tr[t] / spx_tr[t - 1] / cpi_ratio - _ONE
        bond_real_return = bond_10y[t] / bond_10y[t - 1] / cpi_ratio - _ONE
        portfolio_real_return = spx_real_return * b7 + bond_real_return * b8 - b9 / _TWELVE
        debt_real_rate = (_ONE + ffr[t - 1] / _TWELVE + b20 / _TWELVE) / cpi_ratio - _ONE

        portfolio = previous.portfolio_after_withdrawal * (_ONE + portfolio_real_return)
        debt = previous.debt_after_draw * (_ONE + debt_real_rate)
        net_worth = portfolio - debt

        if t == observation_count - 1:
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
                )
            )
            continue

        previous_drawdown = previous.real_drawdown
        if previous_drawdown is None:
            raise ValueError("Previous non-terminal month has no drawdown value")
        real_drawdown = min(
            _ZERO,
            (_ONE + previous_drawdown) * spx_tr[t] / spx_tr[t - 1] / cpi_ratio - _ONE,
        )
        draw_threshold_hit, draw_flag, repay_signal, repay_flag = _active_trigger_flags(
            real_drawdown,
            debt,
            b23,
            b24,
        )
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
    "evaluate_part52_workbook",
    "load_input_rows",
    "load_spec",
    "load_trajectory_rows",
]
