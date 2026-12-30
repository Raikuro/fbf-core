"""Domain models, entities, and financial valuation services."""

from __future__ import annotations

from fbf.core.domain.model.allocation import Allocation, AllocationTarget
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.loan import (
    InvestmentLoan,
    LoanRepayment,
    ReferenceRate,
    VariableRate,
)
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.concrete import (
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
)
from fbf.core.domain.policies.decisions import WithdrawalDecision
from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy
from fbf.core.domain.policies.policy import Policy
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy

__all__ = [
    "Money",
    "Currency",
    "Portfolio",
    "AssetHolding",
    "AssetClass",
    "ExternalCashFlowSchedule",
    "Dataset",
    "InvestmentLoan",
    "LoanRepayment",
    "ReferenceRate",
    "VariableRate",
    "MarketSnapshot",
    "Allocation",
    "AllocationTarget",
    "Policy",
    "AllocationPolicy",
    "WithdrawalPolicy",
    "WithdrawalDecision",
    "ConstantAllocationPolicy",
    "ConstantWithdrawalPolicy",
    "FixedRealWithdrawalPolicy",
    "GlidepathAllocationPolicy",
]
