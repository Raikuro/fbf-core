"""A value that a check of the configuration refuses is named by its setting."""

from __future__ import annotations

from typing import Any

import pytest

from fbf.core.study import StudyConfiguration

_BASE: dict[str, Any] = {
    "cohorts": {"horizon_years": [30]},
    "allocation_policy": {"type": "ConstantAllocationPolicy", "equity_allocation": [0.6]},
    "withdrawal_policy": {"type": "FixedRealWithdrawalPolicy", "withdrawal_rate": [0.04]},
}


def _projection(**settings: Any) -> dict[str, Any]:
    return {"dataset": {"projection": settings}}


def _experiment(**settings: Any) -> dict[str, Any]:
    experiment = {"id": "one", "withdrawal_rate": 0.04, "final_value_target": 0} | settings
    return {
        "withdrawal_policy": {"type": "FixedRealWithdrawalPolicy"},
        "experiments": [experiment],
    }


def _debt(policy: str, **settings: Any) -> dict[str, Any]:
    return {
        "withdrawal_policy": {"type": policy, "withdrawal_rate": [0.04]},
        "debt": settings,
    }


def _omy(**settings: Any) -> dict[str, Any]:
    omy = {
        "contribution_amount": 1,
        "equity_weight": 0.5,
        "bond_weight": 0.5,
        "original_initial_wealth": 1,
    } | settings
    return {"omy": omy}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        (_experiment(withdrawal_rate=-1), "experiments[0]: experiment withdrawal_rate must"),
        (_experiment(final_value_target=-1), "experiments[0]: experiment final_value_target"),
        (
            {"allocation_policy": {"type": "ConstantAllocationPolicy",
                                   "allocations": {"equity": "NaN", "bond": 1}}},
            "allocation_policy.allocations['equity'] must be within [0, 1]",
        ),
        (
            {"allocation_policy": {"type": "ConstantAllocationPolicy",
                                   "equity_allocation": ["NaN"]}},
            "allocation_policy.equity_allocation[0] must be within [0, 1]",
        ),
        (
            {"withdrawal_policy": {"type": "FixedRealWithdrawalPolicy",
                                   "withdrawal_rate": [-1]}},
            "withdrawal_policy.withdrawal_rate[0] must",
        ),
        (
            _projection(phase_months=-1),
            "dataset.projection: projection phase_months must be non-negative",
        ),
        (_projection(inflation={"mode": "up"}), "dataset.projection.inflation: inflation mode"),
        (_projection(ffr={"policy": "up"}), "dataset.projection.ffr: ffr policy mode"),
        (
            _projection(equity={"annual_real_return": "x"}),
            "dataset.projection.equity.annual_real_return must be a decimal number",
        ),
        (_debt("Part49WithdrawalPolicy", interest_rate=[-1]), "debt.interest_rate[0] must"),
        (_debt("Part49WithdrawalPolicy", ltv_enforcement=1), "debt.ltv_enforcement must"),
        (_debt("Part49WithdrawalPolicy", ltv_is_failure=None), "debt.ltv_is_failure must"),
        (_debt("Part49WithdrawalPolicy", interest_rate_is_real=1), "debt.interest_rate_is_real"),
        (_debt("Part52WithdrawalPolicy", repays=None), "debt.repays must be a boolean"),
        (_debt("Part52WithdrawalPolicy", borrow_pct=2), "debt.borrow_pct must"),
        (_debt("Part52WithdrawalPolicy", borrow_pct=[2]), "debt.borrow_pct[0] must"),
        (_debt("Part52WithdrawalPolicy", drawdown_threshold=[2]), "debt.drawdown_threshold[0]"),
        (
            _debt("Part52WithdrawalPolicy", on_track={}, drawdown_threshold=0.2),
            "debt.on_track cannot be combined with debt.drawdown_threshold",
        ),
        (_omy(duration_months=None), "omy.duration_months must be a positive integer"),
        (_omy(duration_months=True), "omy.duration_months must be a positive integer"),
        (
            {"social_security": {"monthly_amount": 0, "start_year": 1}},
            "social_security.monthly_amount must be positive",
        ),
        (
            {"social_security": {"monthly_amount": float("nan"), "start_year": 1}},
            "social_security.monthly_amount must be positive",
        ),
        (
            {"social_security": {"monthly_amount": float("inf"), "start_year": 1}},
            "social_security.monthly_amount must be positive",
        ),
        (
            {"social_security": {"monthly_amount": 1, "start_year": 0}},
            "social_security.start_year must be an integer at least 1",
        ),
        (
            {"social_security": {"monthly_amount": 1, "start_year": None}},
            "social_security.monthly_amount and social_security.start_year must both be set",
        ),
    ],
)
def test_invalid_value_is_refused_with_its_setting(
    changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError) as error:
        StudyConfiguration.from_mapping(_BASE | changes)

    assert message in str(error.value)
