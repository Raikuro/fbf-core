"""Part 52: highest withdrawal rate of one cohort, and its share of borrowing.

The article keeps three conditions: a lowest net worth, a final net worth, and a
highest loan as a share of the portfolio.  With a fixed share of borrowing, sales and
loan grow with the withdrawal rate, so bisection finds the highest valid rate.  With a
fixed rate, the valid shares can form separate intervals, so the share is searched over
its whole range.  See decision D044.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_FLOOR, Decimal
from typing import cast

from fbf.core.domain.model.money import Money
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule, Part52WithdrawalPolicy
from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_unit_interval_decimal,
)
from fbf.core.execution import _extract_simulation_contexts
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.part52_numba_executor import (
    Part52FeasibilityMetrics,
    evaluate_part52_feasibility,
    prepare_part52_metrics,
)
from fbf.core.study import StudyConfiguration, build_study_plan

_SHARE_STEPS = 1000
_REFINE_ITERATIONS = 40
_BISECTION_ITERATIONS = 50
# At this rate the first monthly withdrawal is the whole initial portfolio.
_HIGHEST_RATE = 12.0
_ROUNDING = Decimal("1e-8")


@dataclass(frozen=True)
class Part52Optimum:
    """Highest valid withdrawal rate, its share of borrowing, and the metrics of both."""

    withdrawal_rate: Decimal
    borrow_pct: Decimal
    metrics: Part52FeasibilityMetrics


def optimize_part52_context(
    context: SimulationContext,
    *,
    min_net_worth_target: Decimal = Decimal("1000"),
    final_net_worth_target: Decimal | None = None,
    max_loan_to_portfolio_limit: Decimal = Decimal("0.5"),
) -> Part52Optimum | None:
    """Optimize the cohort of *context*, or return None if even a zero rate is not valid.

    The withdrawal rate and share of the context are ignored.  So is its LTV enforcement:
    the loan limit is a condition here, and a forced sale would hide that it was passed.
    ``final_net_worth_target`` defaults to 25% of the initial portfolio.

    The share is searched in steps of 0.001, and every local maximum is refined.  A
    maximum narrower than the step could be missed.  The rate is rounded down to 8
    decimals, so the result always meets the conditions.
    """
    context = replace(context, ltv_enforcement=False)
    initial_value, simulate = prepare_part52_metrics(context)
    if final_net_worth_target is None:
        final_net_worth_target = initial_value * Decimal("0.25")
    validate_non_negative_decimal(min_net_worth_target, field="min_net_worth_target")
    validate_non_negative_decimal(final_net_worth_target, field="final_net_worth_target")
    validate_unit_interval_decimal(
        max_loan_to_portfolio_limit, field="max_loan_to_portfolio_limit"
    )
    monthly_base = float(initial_value) / 12.0
    lowest = float(min_net_worth_target)
    final = float(final_net_worth_target)
    highest_loan = float(max_loan_to_portfolio_limit)

    def is_valid(rate: float, share: float) -> bool:
        (_, survives, _, _, _), metrics = simulate(monthly_base * rate, share)
        return bool(
            survives
            and metrics[0] >= lowest
            and metrics[1] <= highest_loan
            and metrics[2] >= final
        )

    def highest_rate(share: float) -> float:
        low, high = 0.0, _HIGHEST_RATE
        for _ in range(_BISECTION_ITERATIONS):
            middle = (low + high) / 2
            if is_valid(middle, share):
                low = middle
            else:
                high = middle
        return low

    # Without withdrawals there is no loan, so the share does not matter.
    if not is_valid(0.0, 0.0):
        return None

    shares = [step / _SHARE_STEPS for step in range(_SHARE_STEPS + 1)]
    rates = [highest_rate(share) for share in shares]
    candidates = list(zip(rates, shares, strict=True))
    for index, rate in enumerate(rates):
        rises = index == 0 or rate > rates[index - 1]
        if not rises or (index < _SHARE_STEPS and rate < rates[index + 1]):
            continue
        low = shares[max(index - 1, 0)]
        high = shares[min(index + 1, _SHARE_STEPS)]
        for _ in range(_REFINE_ITERATIONS):
            third = (high - low) / 3
            if highest_rate(low + third) < highest_rate(high - third):
                low += third
            else:
                high -= third
        middle = (low + high) / 2
        candidates.append((highest_rate(middle), middle))

    _, best_share = max(candidates, key=lambda item: (item[0], -item[1]))
    borrow_pct = Decimal(str(best_share)).quantize(_ROUNDING)
    withdrawal_rate = Decimal(str(highest_rate(float(borrow_pct)))).quantize(
        _ROUNDING, rounding=ROUND_FLOOR
    )
    policy = cast(Part52WithdrawalPolicy, context.withdrawal_policy)
    metrics = evaluate_part52_feasibility(
        replace(
            context,
            withdrawal_policy=Part52WithdrawalPolicy(
                withdrawal_rate,
                borrow_pct,
                policy.drawdown_threshold,
                repays=policy.repays,
                on_track=policy.on_track,
                frequency=policy.frequency,
            ),
        ),
        min_net_worth_target=min_net_worth_target,
        final_net_worth_target=final_net_worth_target,
        max_loan_to_portfolio_limit=max_loan_to_portfolio_limit,
    )
    return Part52Optimum(withdrawal_rate, borrow_pct, metrics)


def optimize_part52(
    *,
    data_dir: str,
    initial_wealth: Money,
    first_withdrawal: date,
    drawdown_threshold: Decimal | None = None,
    ffr_spread: Decimal | None = None,
    debt_interest_rate: Decimal | None = None,
    equity_allocation: Decimal = Decimal("0.75"),
    expense_ratio: Decimal = Decimal("0.0005"),
    horizon_years: int = 30,
    min_net_worth_target: Decimal = Decimal("1000"),
    final_net_worth_target: Decimal | None = None,
    max_loan_to_portfolio_limit: Decimal = Decimal("0.5"),
    repays: bool = True,
    on_track: OnTrackRule | None = None,
    debt_interest_rate_is_real: bool = False,
) -> Part52Optimum | None:
    """Find the highest withdrawal rate of one cohort and its share of borrowing.

    The defaults are those of the article.  ``first_withdrawal`` is the month of the first
    withdrawal, one month before the article's label: 1965-10 for "November 1965".
    Borrowing happens while the equity index is at least ``drawdown_threshold`` below its
    high; a threshold of 0 borrows every month.  Give either ``ffr_spread`` (over the
    federal funds rate) or ``debt_interest_rate`` (fixed).

    Returns None if the conditions cannot be met even without withdrawals.  See
    :func:`optimize_part52_context` for the search and its limits.
    """
    if (ffr_spread is None) == (debt_interest_rate is None):
        raise ValueError("Give exactly one of ffr_spread and debt_interest_rate")
    if debt_interest_rate_is_real and ffr_spread is not None:
        raise ValueError(
            "debt_interest_rate_is_real does not support an FFR interest schedule"
        )
    built = build_study_plan(
        StudyConfiguration(
            name="part52_optimizer",
            description="Part 52 optimization of one cohort",
            version="1.0",
            allocation_policy_type="ConstantAllocationPolicy",
            allocation_policy_values=(equity_allocation,),
            withdrawal_policy_type="Part52WithdrawalPolicy",
            withdrawal_policy_values=(Decimal("0"),),
            horizon_years=(horizon_years,),
            cohort_start_date=first_withdrawal,
            cohort_end_date=first_withdrawal,
            debt_interest_rate=debt_interest_rate,
            debt_ltv_enforcement=False,
            debt_borrow_pct=Decimal("0"),
            debt_drawdown_threshold=(
                None if on_track is not None else (drawdown_threshold or Decimal("0"))
            ),
            debt_repays=repays,
            debt_on_track=on_track,
            debt_interest_rate_is_real=debt_interest_rate_is_real,
            ffr_spread=ffr_spread,
            expense_ratio=expense_ratio,
        ),
        data_dir,
        initial_wealth,
    )
    contexts = _extract_simulation_contexts(built.plan)
    if len(contexts) != 1:
        raise ValueError(
            f"Expected one cohort that starts on {first_withdrawal}, got {len(contexts)}"
        )
    return optimize_part52_context(
        contexts[0],
        min_net_worth_target=min_net_worth_target,
        final_net_worth_target=final_net_worth_target,
        max_loan_to_portfolio_limit=max_loan_to_portfolio_limit,
    )
