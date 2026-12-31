"""YAML and normalized configuration coverage for Part 52 rules."""

from decimal import Decimal

import pytest

from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.study.builder import StudyConfiguration


def _yaml(debt: dict[str, object]) -> dict[str, object]:
    return {
        "metadata": {"name": "part52", "version": "1"},
        "dataset": {"identifier": "ern_swr_h720"},
        "cohorts": {"horizon_years": [30]},
        "allocation_policy": {
            "type": "ConstantAllocationPolicy", "equity_allocation": [0.75]
        },
        "withdrawal_policy": {
            "type": "Part52WithdrawalPolicy", "withdrawal_rate": [0.04]
        },
        "debt": debt,
    }


def test_part52_debt_yaml_defaults_and_valid_rules() -> None:
    default = StudyConfiguration.from_mapping(_yaml({}))
    assert default.debt_repays is True
    assert default.debt_on_track is None
    parsed = StudyConfiguration.from_mapping(
        _yaml({"repays": False, "drawdown_threshold": 0.2})
    )
    assert parsed.debt_repays is False
    on_track = StudyConfiguration.from_mapping(
        _yaml({"on_track": {"portfolio_return": "0.05", "loan_rate": "0.02"}})
    )
    assert on_track.debt_on_track == OnTrackRule(Decimal("0.05"), Decimal("0.02"))


@pytest.mark.parametrize(
    "debt",
    [
        {"repays": "false"},
        {"on_track": []},
        {"on_track": {"unknown": 1}},
        {"on_track": {"portfolio_return": -1}},
        {"on_track": {}, "drawdown_threshold": 0.2},
    ],
)
def test_invalid_part52_debt_yaml_is_rejected(debt: dict[str, object]) -> None:
    with pytest.raises((TypeError, ValueError)):
        StudyConfiguration.from_mapping(_yaml(debt))
