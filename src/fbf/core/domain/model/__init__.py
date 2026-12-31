"""Domain model package.

Contains core domain concepts and value objects such as assets, allocations, portfolios, and money.
"""

from .allocation import Allocation, AllocationTarget
from .asset import AssetClass
from .cash_flow import ExternalCashFlowSchedule
from .dataset import Dataset
from .loan import (
    InvestmentLoan,
    LoanRepayment,
    ReferenceRate,
    VariableRate,
)
from .market_snapshot import MarketSnapshot
from .money import Money
from .portfolio import AssetHolding, Portfolio
from .return_sequence import ReturnSequence

__all__ = [
    "Allocation",
    "AllocationTarget",
    "AssetClass",
    "AssetHolding",
    "Dataset",
    "ExternalCashFlowSchedule",
    "InvestmentLoan",
    "LoanRepayment",
    "MarketSnapshot",
    "Money",
    "Portfolio",
    "ReferenceRate",
    "ReturnSequence",
    "VariableRate",
]
