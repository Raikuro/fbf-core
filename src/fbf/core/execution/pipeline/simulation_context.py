"""Application simulation context.

Contains simulation configuration that belongs to the Application layer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.loan import InvestmentLoan
from fbf.core.domain.model.money import Money
from fbf.core.domain.model.portfolio import Portfolio
from fbf.core.domain.policies import AllocationPolicy, WithdrawalPolicy
from fbf.core.domain.validation import (
    validate_decimal_greater_than_minus_one_sequence,
    validate_non_negative_decimal,
    validate_non_negative_decimal_sequence,
    validate_unit_interval_decimal,
)


@dataclass(frozen=True)
class SimulationContext:
    experiment_name: str
    cohort: str
    start_date: date
    horizon_months: int
    initial_wealth: Money
    initial_portfolio: Portfolio
    dataset: Dataset
    allocation_policy: AllocationPolicy
    withdrawal_policy: WithdrawalPolicy
    final_value_target: Decimal | None = None
    withdrawal_base: Money | None = None
    external_cash_flow_schedule: ExternalCashFlowSchedule | None = None
    loan_draw_rate: Decimal | None = None
    interest_rate: Decimal | None = None
    interest_rate_schedule: tuple[Decimal, ...] | None = None
    reference_rates: tuple[Decimal, ...] | None = None
    ltv_limit: Decimal | None = None
    ltv_enforcement: bool = True
    expense_ratio: Decimal | None = None
    debt_interest_rate_is_real: bool = False
    ltv_is_failure: bool = True
    loans: tuple[InvestmentLoan, ...] = ()

    def __post_init__(self) -> None:
        if self.interest_rate is not None:
            validate_non_negative_decimal(
                self.interest_rate, field="interest_rate"
            )
        if self.final_value_target is not None:
            validate_non_negative_decimal(
                self.final_value_target, field="final_value_target"
            )
        if self.interest_rate_schedule is not None:
            validate_decimal_greater_than_minus_one_sequence(
                self.interest_rate_schedule, field="interest_rate_schedule"
            )
        if self.reference_rates is not None:
            validate_non_negative_decimal_sequence(
                self.reference_rates, field="reference_rates"
            )
        if self.ltv_limit is not None:
            validate_unit_interval_decimal(
                self.ltv_limit,
                field="ltv_limit",
            )
        if self.loan_draw_rate is not None:
            validate_non_negative_decimal(
                self.loan_draw_rate, field="loan_draw_rate"
            )
        if self.expense_ratio is not None:
            validate_non_negative_decimal(
                self.expense_ratio, field="expense_ratio"
            )
        if not isinstance(self.ltv_is_failure, bool):
            raise ValueError("ltv_is_failure must be a boolean")
        if not isinstance(self.loans, tuple) or any(
            not isinstance(loan, InvestmentLoan) for loan in self.loans
        ):
            raise ValueError("loans must be a tuple of InvestmentLoan instances")
        if self.withdrawal_base is not None:
            if not isinstance(self.withdrawal_base, Money):
                raise TypeError(
                    "SimulationContext.withdrawal_base must be a Money instance or None"
                )
            if self.withdrawal_base.amount <= 0:
                raise ValueError("SimulationContext.withdrawal_base must be positive")
            if self.withdrawal_base.currency != self.initial_wealth.currency:
                raise ValueError(
                    "SimulationContext.withdrawal_base currency must match initial_wealth"
                )
        if self.external_cash_flow_schedule is not None:
            if not isinstance(
                self.external_cash_flow_schedule, ExternalCashFlowSchedule
            ):
                raise TypeError(
                    "SimulationContext.external_cash_flow_schedule must be an "
                    "ExternalCashFlowSchedule instance or None"
                )
            if (
                self.external_cash_flow_schedule.monthly_amount.currency
                != self.initial_wealth.currency
            ):
                raise ValueError(
                    "SimulationContext.external_cash_flow_schedule currency must "
                    "match initial_wealth"
                )
            effective_horizon = self.horizon_months - 1
            if self.external_cash_flow_schedule.end_period > effective_horizon:
                raise ValueError(
                    "SimulationContext.external_cash_flow_schedule.end_period must "
                    "not exceed horizon_months - 1"
                )
            scheduled_horizon = self.external_cash_flow_schedule.horizon_transitions
            if scheduled_horizon is not None and scheduled_horizon != effective_horizon:
                raise ValueError(
                    "SimulationContext.external_cash_flow_schedule horizon_transitions "
                    "must match horizon_months - 1"
                )
