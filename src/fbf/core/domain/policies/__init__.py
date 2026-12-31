"""Domain policies (base protocols, concrete policies, and type enums)."""

from __future__ import annotations

from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.concrete import (
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
    allocation_identity,
    resolve_target_weights,
)
from fbf.core.domain.policies.decisions import WithdrawalDecision
from fbf.core.domain.policies.escalating_withdrawal import EscalatingWithdrawalPolicy
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy, GlidepathCadence
from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule, Part52WithdrawalPolicy
from fbf.core.domain.policies.policy import Policy
from fbf.core.domain.policies.types import AllocationPolicyType, WithdrawalPolicyType
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy

__all__ = [
    "AllocationPolicy",
    "AllocationPolicyType",
    "BuyAndHoldAllocationPolicy",
    "ConstantAllocationPolicy",
    "ConstantWithdrawalPolicy",
    "EscalatingWithdrawalPolicy",
    "FixedRealWithdrawalPolicy",
    "GlidepathAllocationPolicy",
    "GlidepathCadence",
    "OnTrackRule",
    "Part49WithdrawalPolicy",
    "Part52WithdrawalPolicy",
    "Policy",
    "WithdrawalDecision",
    "WithdrawalFrequency",
    "WithdrawalPolicy",
    "WithdrawalPolicyType",
    "allocation_identity",
    "resolve_target_weights",
]
