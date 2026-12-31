from dataclasses import replace
from decimal import Decimal

import pytest

from fbf.core.study.builder import StudyConfiguration


def _base_yaml() -> dict[str, object]:
    return {
        "metadata": {"name": "Social Security"},
        "allocation_policy": {
            "type": "ConstantAllocationPolicy",
            "equity_allocation": [0.75],
        },
        "withdrawal_policy": {
            "type": "FixedRealWithdrawalPolicy",
            "withdrawal_rate": [0.04],
        },
        "cohorts": {"horizon_years": [30]},
    }


def test_social_security_defaults_and_parsing() -> None:
    data = _base_yaml()
    data["social_security"] = {
        "monthly_amount": "3000",
        "start_year": 31,
    }
    config = StudyConfiguration.from_mapping(data)
    assert config.social_security_monthly_amount == Decimal(3000)
    assert config.social_security_start_year == 31


@pytest.mark.parametrize(
    "section",
    [
        {},
        {"monthly_amount": "3000"},
        {"start_year": 31},
        {"monthly_amount": "3000", "start_year": 31, "extra": 1},
    ],
)
def test_social_security_refuses_malformed_sections(
    section: dict[str, object],
) -> None:
    data = _base_yaml()
    data["social_security"] = section
    with pytest.raises(ValueError):
        StudyConfiguration.from_mapping(data)


@pytest.mark.parametrize(
    ("amount", "start_year"),
    [
        ("0", 31),
        ("-1", 31),
        ("3000", 0),
        ("3000", True),
    ],
)
def test_social_security_refuses_invalid_values(
    amount: object,
    start_year: object,
) -> None:
    data = _base_yaml()
    data["social_security"] = {
        "monthly_amount": amount,
        "start_year": start_year,
    }
    with pytest.raises(ValueError):
        StudyConfiguration.from_mapping(data)


def test_omy_duration_defaults_to_12() -> None:
    data = _base_yaml()
    data["omy"] = {
        "contribution_amount": "5000",
        "equity_weight": "0.75",
        "bond_weight": "0.25",
        "original_initial_wealth": "2000000",
    }
    config = StudyConfiguration.from_mapping(data)
    assert config.omy_duration_months == 12


@pytest.mark.parametrize("duration", [0, -12, True, 12.0, "12"])
def test_omy_duration_must_be_positive_integer(duration: object) -> None:
    data = _base_yaml()
    data["omy"] = {
        "contribution_amount": "5000",
        "equity_weight": "0.75",
        "bond_weight": "0.25",
        "original_initial_wealth": "2000000",
        "duration_months": duration,
    }
    with pytest.raises(ValueError):
        StudyConfiguration.from_mapping(data)


def test_omy_duration_without_other_fields_is_refused() -> None:
    data = _base_yaml()
    data["omy"] = {"duration_months": 24}
    with pytest.raises(ValueError):
        StudyConfiguration.from_mapping(data)


def test_social_security_refuses_debt_instead_of_ignoring_the_income() -> None:
    data = _base_yaml()
    data["social_security"] = {"monthly_amount": "3000", "start_year": 21}
    data["debt"] = {"interest_rate": "0.01", "loan_draw_rate": "0.02"}
    with pytest.raises(ValueError, match="debt or FFR"):
        StudyConfiguration.from_mapping(data)


def test_direct_construction_validates_the_new_fields() -> None:
    config = StudyConfiguration.from_mapping(_base_yaml())
    omy = {
        "omy_contribution_amount": Decimal(5000),
        "omy_equity_weight": Decimal("0.75"),
        "omy_bond_weight": Decimal("0.25"),
        "omy_original_initial_wealth": Decimal(2000000),
    }
    assert config.omy_duration_months is None
    assert replace(config, **omy).omy_duration_months == 12  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="requires the other omy fields"):
        replace(config, omy_duration_months=24)
    with pytest.raises(ValueError, match="must both be set"):
        replace(config, social_security_start_year=31)
