"""A study with one more year of work takes no debt or FFR setting, and says which one."""

from __future__ import annotations

import copy
from dataclasses import fields
from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.study import StudyConfiguration
from fbf.core.study.builder import load_study_inputs

_ONE = Decimal("0.5")

# A value that differs from the default, and the setting that the message must name.
_SETTINGS: dict[str, tuple[object, str]] = {
    "debt_interest_rate": (_ONE, "debt.interest_rate"),
    "debt_interest_rate_values": ((_ONE,), "debt.interest_rate"),
    "debt_ltv_limit": (_ONE, "debt.ltv_limit"),
    "debt_ltv_enforcement": (False, "debt.ltv_enforcement"),
    "debt_ltv_is_failure": (False, "debt.ltv_is_failure"),
    "debt_loan_draw_rate": (_ONE, "debt.loan_draw_rate"),
    "debt_interest_rate_is_real": (True, "debt.interest_rate_is_real"),
    "debt_borrow_pct": (_ONE, "debt.borrow_pct"),
    "debt_borrow_pct_values": ((_ONE,), "debt.borrow_pct"),
    "debt_drawdown_threshold": (_ONE, "debt.drawdown_threshold"),
    "debt_drawdown_threshold_values": ((_ONE,), "debt.drawdown_threshold"),
    "debt_repays": (False, "debt.repays"),
    "debt_on_track": (OnTrackRule(), "debt.on_track"),
    "ffr_spread": (_ONE, "ffr_spread"),
    "ffr_inflation_adjustment": (_ONE, "ffr_inflation_adjustment"),
}


def _omy_study() -> StudyConfiguration:
    return StudyConfiguration.from_mapping(
        {
            "cohorts": {"horizon_years": [30]},
            "allocation_policy": {
                "type": "ConstantAllocationPolicy",
                "equity_allocation": [0.6],
            },
            "withdrawal_policy": {
                "type": "FixedRealWithdrawalPolicy",
                "withdrawal_rate": [0.04],
            },
            "omy": {
                "contribution_amount": 1000,
                "equity_weight": 0.6,
                "bond_weight": 0.4,
                "original_initial_wealth": 1000000,
            },
        }
    )


def test_every_debt_field_has_a_case() -> None:
    names = {
        field.name
        for field in fields(StudyConfiguration)
        if field.name.startswith(("debt_", "ffr_"))
    }

    assert set(_SETTINGS) == names


@pytest.mark.parametrize("name", _SETTINGS)
def test_omy_study_refuses_each_debt_setting(name: str, tmp_path: Path) -> None:
    value, setting = _SETTINGS[name]
    config = copy.copy(_omy_study())
    # The other checks of the configuration are not the subject here.
    object.__setattr__(config, name, value)

    with pytest.raises(ValueError) as error:
        load_study_inputs(config, str(tmp_path))

    assert str(error.value) == f"OMY studies do not support: {setting}"
