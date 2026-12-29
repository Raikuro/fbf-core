"""Shared Social Security external-cash-flow schedule construction."""

from __future__ import annotations

from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.money import Money
from fbf.core.execution.errors import UnsupportedConfigurationError


def build_social_security_schedule(
    *,
    total_horizon_months: int,
    omy_months: int,
    start_year: int,
    monthly_amount: Money,
) -> ExternalCashFlowSchedule:
    """Build a Social Security schedule for a study retirement horizon."""
    if total_horizon_months <= 0:
        raise ValueError("total_horizon_months must be positive")
    if omy_months < 0:
        raise ValueError("omy_months must be non-negative")
    if omy_months >= total_horizon_months:
        raise UnsupportedConfigurationError(
            "Part 42 Social Security requires at least one retirement transition"
        )
    if not isinstance(start_year, int) or isinstance(start_year, bool):
        raise TypeError("start_year must be an int")
    if not isinstance(monthly_amount, Money):
        raise TypeError("monthly_amount must be a Money instance")

    retirement_transitions = total_horizon_months - omy_months
    absolute_start_transition = (start_year - 1) * 12
    start_period = absolute_start_transition - omy_months
    end_period = retirement_transitions
    if start_period < 0 or start_period >= end_period:
        raise UnsupportedConfigurationError(
            "Part 42 Social Security has no payments in this horizon: "
            f"total_horizon_months={total_horizon_months}, "
            f"omy_months={omy_months}, start_year={start_year}"
        )

    return ExternalCashFlowSchedule(
        start_period=start_period,
        end_period=end_period,
        monthly_amount=monthly_amount,
        horizon_transitions=retirement_transitions,
    )
