"""Data-only policy carriers used during persistence reconstruction.

Persisted policies preserve their parameters but deliberately do not carry
executable behaviour. Executing one is an explicit error: callers must reload
the original study configuration instead of treating a persisted row as a
runnable policy.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from fbf.core.domain.model.decision_context import DecisionContext
from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.decisions import AllocationDecision, WithdrawalDecision
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy

from .errors import PersistedPolicyNotExecutableError

_NOT_EXECUTABLE_MESSAGE = (
    "Persisted policy data is not executable. Reload the original study "
    "configuration to obtain a runnable policy."
)


class PersistedAllocationPolicy(AllocationPolicy):
    """Data-only allocation policy reconstructed from persisted parameters."""

    def __init__(
        self,
        equity_allocation: str | None = None,
        allocations: Mapping[str, str] | None = None,
    ) -> None:
        self.equity_allocation = equity_allocation
        self.allocations = dict(allocations) if allocations is not None else None

    def decide(self, context: DecisionContext) -> AllocationDecision:
        raise PersistedPolicyNotExecutableError(_NOT_EXECUTABLE_MESSAGE)


class PersistedWithdrawalPolicy(WithdrawalPolicy):
    """Data-only withdrawal policy reconstructed from persisted parameters."""

    def __init__(self, withdrawal_rate: str = "0.04") -> None:
        self.withdrawal_rate = withdrawal_rate

    def decide(self, context: DecisionContext) -> WithdrawalDecision:
        raise PersistedPolicyNotExecutableError(_NOT_EXECUTABLE_MESSAGE)


def allocation_policy_from_parameters(
    parameters: Mapping[str, Any],
) -> PersistedAllocationPolicy:
    """Build a data-only allocation policy from stored parameters."""
    raw_allocations = parameters.get("allocations")
    if isinstance(raw_allocations, Mapping):
        return PersistedAllocationPolicy(
            allocations={
                str(asset_id): str(weight)
                for asset_id, weight in raw_allocations.items()
            }
        )
    return PersistedAllocationPolicy(
        equity_allocation=str(parameters.get("equity_allocation", "1.0"))
    )


def withdrawal_policy_from_parameters(
    parameters: Mapping[str, Any],
) -> PersistedWithdrawalPolicy:
    """Build a data-only withdrawal policy from stored parameters."""
    return PersistedWithdrawalPolicy(
        withdrawal_rate=str(parameters.get("withdrawal_rate", "0.04"))
    )
