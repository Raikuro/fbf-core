"""Settings that a study would ignore are refused with their path and reason."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any

import pytest

from fbf.core import StudyDefinition
from fbf.core.domain import Currency, Money
from fbf.core.study import StudyConfiguration


def _base_study() -> dict[str, Any]:
    return {
        "metadata": {"name": "test"},
        "dataset": {"identifier": "ern_swr_h720"},
        "cohorts": {"horizon_years": [30]},
        "allocation_policy": {
            "type": "ConstantAllocationPolicy",
            "equity_allocation": [0.75],
        },
        "withdrawal_policy": {
            "type": "FixedRealWithdrawalPolicy",
            "withdrawal_rate": [0.04],
        },
    }


def _study(
    *,
    withdrawal: str = "FixedRealWithdrawalPolicy",
    entry: dict[str, Any] | None = None,
    debt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    data = _base_study()
    data["withdrawal_policy"] = {
        "type": withdrawal,
        "withdrawal_rate": [0.04],
    }
    if entry is not None:
        data["allocation_policy"] = {
            "type": "ConstantAllocationPolicy",
            "configurations": [entry],
        }
    if debt is not None:
        data["debt"] = debt
    return data


def _experiment_study(debt: dict[str, Any]) -> dict[str, Any]:
    data = _base_study()
    data["withdrawal_policy"] = {"type": "Part52WithdrawalPolicy"}
    data["experiments"] = [
        {
            "id": "base",
            "withdrawal_rate": 0.04,
            "final_value_target": 0.25,
        }
    ]
    data["debt"] = debt
    return data


def _config(**overrides: Any) -> StudyConfiguration:
    values: dict[str, Any] = {
        "name": "test",
        "description": "",
        "version": "1",
        "allocation_policy_type": "ConstantAllocationPolicy",
        "allocation_policy_values": (Decimal("0.75"),),
        "withdrawal_policy_type": "Part49WithdrawalPolicy",
        "withdrawal_policy_values": (Decimal("0.04"),),
        "horizon_years": (30,),
    }
    values.update(overrides)
    return StudyConfiguration(**values)


def _add_unknown(
    data: dict[str, Any], path: tuple[str, ...], key: str
) -> None:
    current = data
    for part in path:
        nested = current.get(part)
        if not isinstance(nested, dict):
            nested = {}
            current[part] = nested
        current = nested
    current[key] = "unexpected"


@pytest.mark.parametrize(
    ("path", "section", "key"),
    [
        ((), "the study", "expense_ratios"),
        (("metadata",), "metadata", "author"),
        (("dataset",), "dataset", "source"),
        (("dataset", "projection"), "dataset.projection", "months"),
        (
            ("dataset", "projection", "equity"),
            "dataset.projection.equity",
            "return",
        ),
        (
            ("dataset", "projection", "bonds"),
            "dataset.projection.bonds",
            "return",
        ),
        (
            ("dataset", "projection", "inflation"),
            "dataset.projection.inflation",
            "rate",
        ),
        (("dataset", "projection", "ffr"), "dataset.projection.ffr", "curve"),
        (("cohorts",), "cohorts", "start"),
        (("allocation_policy",), "allocation_policy", "weights"),
        (("withdrawal_policy",), "withdrawal_policy", "kind"),
        (("omy",), "omy", "extra"),
        (("social_security",), "social_security", "extra"),
        (("debt",), "debt", "loan"),
        (("debt", "variable_rate"), "debt.variable_rate", "index"),
    ],
)
def test_unknown_yaml_keys_are_refused(
    path: tuple[str, ...], section: str, key: str
) -> None:
    data = _base_study()
    _add_unknown(data, path, key)
    message = rf"^{re.escape(section)} has unknown keys: {re.escape(key)}$"
    with pytest.raises(ValueError, match=message):
        StudyConfiguration.from_mapping(data)


def test_unknown_explicit_configuration_keys_are_refused() -> None:
    data = _study(
        entry={"equity_allocation": 0.75, "extra": 1},
    )
    with pytest.raises(
        ValueError,
        match=r"^allocation_policy\.configurations\[0\] has unknown keys: extra$",
    ):
        StudyConfiguration.from_mapping(data)


def test_unknown_experiment_keys_are_refused() -> None:
    data = _base_study()
    data["withdrawal_policy"] = {"type": "FixedRealWithdrawalPolicy"}
    data["experiments"] = [
        {
            "id": "base",
            "withdrawal_rate": 0.04,
            "final_value_target": 0.25,
            "extra": 1,
        }
    ]
    with pytest.raises(
        ValueError, match=r"^experiments\[0\] has unknown keys: extra$"
    ):
        StudyConfiguration.from_mapping(data)


def test_unknown_loan_keys_are_refused() -> None:
    data = _base_study()
    data["loans"] = [{"amount": 1, "extra": 1}]
    with pytest.raises(ValueError, match=r"^loans\[0\] has unknown keys: extra$"):
        StudyConfiguration.from_mapping(data)


def test_unknown_on_track_keys_keep_the_existing_message() -> None:
    data = _study(debt={"on_track": {"extra": 1}})
    with pytest.raises(ValueError, match=r"^Unknown debt\.on_track keys: extra$"):
        StudyConfiguration.from_mapping(data)


def test_unknown_non_string_explicit_entry_key_is_refused() -> None:
    with pytest.raises(
        ValueError,
        match=r"^allocation_policy\.configurations\[0\] has unknown keys: 0$",
    ):
        _config(
            allocation_policy_values=(),
            explicit_configurations=({0: "x"},),
        )


def test_allocation_policy_refuses_parameters_of_another_type() -> None:
    data = _base_study()
    data["allocation_policy"]["start_equity"] = [0.5]
    with pytest.raises(
        ValueError, match=r"^allocation_policy has unknown keys: start_equity$"
    ):
        StudyConfiguration.from_mapping(data)


@pytest.mark.parametrize("mode", ["configurations", "experiments"])
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("interest_rate", [0.03]),
        ("borrow_pct", [0.2]),
        ("drawdown_threshold", [0.2]),
    ],
)
def test_debt_lists_are_refused_with_explicit_modes(
    mode: str, field: str, value: list[float]
) -> None:
    debt = {field: value}
    if mode == "configurations":
        data = _study(
            withdrawal="Part52WithdrawalPolicy",
            entry={"equity_allocation": 0.75},
            debt=debt,
        )
        mode_name = "allocation_policy.configurations"
    else:
        data = _experiment_study(debt)
        mode_name = "experiments"
    expected = f"debt.{field} cannot be lists with {mode_name}"
    with pytest.raises(ValueError, match=re.escape(expected)):
        StudyConfiguration.from_mapping(data)


@pytest.mark.parametrize(
    ("debt", "name"),
    [
        ({"borrow_pct": 0.2}, "debt.borrow_pct"),
        ({"borrow_pct": [0.2]}, "debt.borrow_pct"),
        ({"drawdown_threshold": 0.2}, "debt.drawdown_threshold"),
        ({"drawdown_threshold": [0.2]}, "debt.drawdown_threshold"),
        ({"repays": False}, "debt.repays"),
        ({"on_track": {"portfolio_return": 0.05}}, "debt.on_track"),
    ],
)
def test_part49_refuses_unused_debt_settings(
    debt: dict[str, Any], name: str
) -> None:
    data = _study(withdrawal="Part49WithdrawalPolicy", debt=debt)
    expected = f"Part49WithdrawalPolicy does not use {name}"
    with pytest.raises(ValueError, match=re.escape(expected)):
        StudyConfiguration.from_mapping(data)


@pytest.mark.parametrize(
    ("name", "value"),
    [("borrow_pct", 0.2), ("drawdown_threshold", 0.2)],
)
def test_part49_refuses_unused_debt_entry_settings(
    name: str, value: float
) -> None:
    data = _study(
        withdrawal="Part49WithdrawalPolicy",
        entry={"equity_allocation": 0.75, name: value},
    )
    expected = (
        "Part49WithdrawalPolicy does not use "
        f"allocation_policy.configurations[0].{name}"
    )
    with pytest.raises(ValueError, match=re.escape(expected)):
        StudyConfiguration.from_mapping(data)


def test_part52_refuses_loan_draw_rate() -> None:
    data = _study(
        withdrawal="Part52WithdrawalPolicy",
        debt={"interest_rate": 0.03, "loan_draw_rate": 0.01},
    )
    with pytest.raises(
        ValueError,
        match=re.escape("Part52WithdrawalPolicy does not use debt.loan_draw_rate"),
    ):
        StudyConfiguration.from_mapping(data)


_DEBT_SETTINGS: list[tuple[dict[str, Any], str]] = [
    ({"interest_rate": 0.03}, "debt.interest_rate"),
    ({"interest_rate": [0.03]}, "debt.interest_rate"),
    ({"ltv_limit": 0.75}, "debt.ltv_limit"),
    (
        {"interest_rate": 0.03, "loan_draw_rate": 0.01},
        "debt.loan_draw_rate",
    ),
    ({"borrow_pct": 0.2}, "debt.borrow_pct"),
    ({"borrow_pct": [0.2]}, "debt.borrow_pct"),
    ({"drawdown_threshold": 0.2}, "debt.drawdown_threshold"),
    ({"drawdown_threshold": [0.2]}, "debt.drawdown_threshold"),
    ({"on_track": {"portfolio_return": 0.05}}, "debt.on_track"),
    (
        {"variable_rate": {"reference": "federal_funds", "spread": 0.005}},
        "debt.variable_rate",
    ),
    (
        {
            "variable_rate": {
                "reference": "federal_funds",
                "spread": 0.005,
                "inflation_adjustment": 0.02,
            }
        },
        "debt.variable_rate",
    ),
    ({"interest_rate_is_real": True}, "debt.interest_rate_is_real"),
    ({"repays": False}, "debt.repays"),
    ({"ltv_enforcement": False}, "debt.ltv_enforcement"),
    ({"ltv_is_failure": False}, "debt.ltv_is_failure"),
]


@pytest.mark.parametrize(
    "policy", ["FixedRealWithdrawalPolicy", "ConstantWithdrawalPolicy"]
)
@pytest.mark.parametrize(("debt", "name"), _DEBT_SETTINGS)
def test_other_policies_refuse_debt_or_ffr_settings(
    policy: str, debt: dict[str, Any], name: str
) -> None:
    data = _study(withdrawal=policy, debt=debt)
    with pytest.raises(
        ValueError,
        match=re.escape(f"{policy} does not use debt or FFR settings: "),
    ) as exc:
        StudyConfiguration.from_mapping(data)
    assert name in str(exc.value)


@pytest.mark.parametrize(
    "policy", ["FixedRealWithdrawalPolicy", "ConstantWithdrawalPolicy"]
)
@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("borrow_pct", 0.2),
        ("drawdown_threshold", 0.2),
        ("interest_rate", 0.03),
    ],
)
def test_other_policies_refuse_debt_entry_settings(
    policy: str, name: str, value: float
) -> None:
    data = _study(
        withdrawal=policy,
        entry={"equity_allocation": 0.75, name: value},
    )
    expected = (
        f"{policy} does not use debt or FFR settings: "
        f"allocation_policy.configurations[0].{name}"
    )
    with pytest.raises(ValueError, match=re.escape(expected)):
        StudyConfiguration.from_mapping(data)


@pytest.mark.parametrize(
    "policy", ["Part49WithdrawalPolicy", "Part52WithdrawalPolicy"]
)
@pytest.mark.parametrize(
    ("key", "value", "field"),
    [
        ("interest_rate", 0.03, "debt.interest_rate"),
        ("interest_rate", [0.03, 0.04], "debt.interest_rate"),
        ("interest_rate_is_real", True, "debt.interest_rate_is_real"),
    ],
)
def test_variable_rate_refuses_fixed_rate_settings(
    policy: str, key: str, value: Any, field: str
) -> None:
    data = _study(
        withdrawal=policy,
        debt={
            "variable_rate": {"reference": "federal_funds", "spread": 0.005},
            key: value,
        },
    )
    expected = f"debt.variable_rate cannot be combined with {field}"
    with pytest.raises(ValueError, match=re.escape(expected)):
        StudyConfiguration.from_mapping(data)


def test_variable_rate_refuses_fixed_rate_in_configuration_entry() -> None:
    data = _study(
        withdrawal="Part52WithdrawalPolicy",
        entry={"equity_allocation": 0.75, "interest_rate": 0.03},
        debt={"variable_rate": {"reference": "federal_funds", "spread": 0.005}},
    )
    expected = (
        "debt.variable_rate cannot be combined with "
        "allocation_policy.configurations[0].interest_rate"
    )
    with pytest.raises(ValueError, match=re.escape(expected)):
        StudyConfiguration.from_mapping(data)


def test_inflation_adjustment_without_variable_rate_is_refused() -> None:
    with pytest.raises(
        ValueError,
        match=re.escape(
            "debt.variable_rate.inflation_adjustment is ignored without "
            "debt.variable_rate"
        ),
    ):
        _config(ffr_inflation_adjustment=Decimal("0.02"))


def test_part49_accepts_variable_rate_with_loan_draw_rate() -> None:
    data = _study(
        withdrawal="Part49WithdrawalPolicy",
        debt={
            "loan_draw_rate": 0.01,
            "variable_rate": {"reference": "federal_funds", "spread": 0.005},
        },
    )
    config = StudyConfiguration.from_mapping(data)
    assert config.debt_loan_draw_rate == Decimal("0.01")
    assert config.ffr_spread == Decimal("0.005")


def test_explicit_configuration_accepts_debt_parameters() -> None:
    data = _study(
        withdrawal="Part52WithdrawalPolicy",
        entry={
            "equity_allocation": 0.75,
            "borrow_pct": 0.2,
            "drawdown_threshold": 0.2,
            "interest_rate": 0.03,
        },
    )
    config = StudyConfiguration.from_mapping(data)
    assert config.explicit_configurations is not None


def test_glidepath_configuration_entry_accepts_glidepath_parameters() -> None:
    data = _base_study()
    data["allocation_policy"] = {
        "type": "GlidepathAllocationPolicy",
        "configurations": [
            {
                "type": "GlidepathAllocationPolicy",
                "start_equity": 0.75,
                "end_equity": 0.5,
                "slope": 0.1,
                "mode": "linear",
            }
        ],
    }
    config = StudyConfiguration.from_mapping(data)
    assert config.explicit_configurations is not None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("withdrawal_rate", 0.04),
        ("horizon_years", 30),
        ("final_value_target", 0.25),
    ],
)
def test_explicit_configuration_refuses_overwritten_axis_keys(
    name: str, value: float
) -> None:
    data = _study(
        withdrawal="Part52WithdrawalPolicy",
        entry={"equity_allocation": 0.75, name: value},
    )
    expected = (
        f"allocation_policy.configurations[0].{name} is overwritten "
        "by the study axes"
    )
    with pytest.raises(ValueError, match=re.escape(expected)):
        StudyConfiguration.from_mapping(data)


def test_a_stored_definition_with_an_ignored_setting_is_refused() -> None:
    definition = StudyDefinition(_config(), Money(Decimal(1000), Currency.EUR))
    stored = json.loads(definition.to_text())
    stored["config"]["debt_borrow_pct"] = "0.4"
    with pytest.raises(ValueError, match=r"Part49WithdrawalPolicy does not use debt\.borrow_pct"):
        StudyDefinition.from_text(json.dumps(stored))
