"""Configuration, weight and definition contracts for investment loans."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core.domain.model.loan import (
    InvestmentLoan,
    LoanRepayment,
    ReferenceRate,
    VariableRate,
)
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import ConstantAllocationPolicy
from fbf.core.study.builder import (
    StudyConfiguration,
    _build_unified_parameter_configs,
    _make_policy_resolver,
)
from fbf.core.study.definition import StudyDefinition
from tests.support.yaml import load_yaml


def _loan(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "amount": "0.5",
        "interest_rate": "0.03",
        "repayment": "at_end",
        "ltv_enforcement": False,
        "ltv_is_failure": False,
    }
    values.update(overrides)
    # A key set to None is left out, as in the YAML of a user.
    return {key: value for key, value in values.items() if value is not None}


def _data(*, loans: Any = None, allocation: dict[str, Any] | None = None) -> dict[str, Any]:
    default_weight = "1.5" if loans is not None else "0.5"
    data: dict[str, Any] = {
        "metadata": {"name": "loans", "description": "fixed loans"},
        "cohorts": {"horizon_years": [10]},
        "allocation_policy": allocation
        or {
            "type": "ConstantAllocationPolicy",
            "equity_allocation": [default_weight],
        },
        "withdrawal_policy": {
            "type": "FixedRealWithdrawalPolicy",
            "withdrawal_rate": ["0.04"],
        },
    }
    if loans is not None:
        data["loans"] = loans
    return data


def _config(**kwargs: Any) -> StudyConfiguration:
    return StudyConfiguration.from_mapping(_data(**kwargs))


def _definition(config: StudyConfiguration) -> StudyDefinition:
    return StudyDefinition(config, Money(Decimal(1000000), Currency.EUR))


def test_yaml_parses_all_loan_fields() -> None:
    config = _config(
        loans=[
            _loan(
                amount="0.5",
                interest_rate="0.04",
                repayment="instalments",
                term_years=20,
                ltv_enforcement=True,
                ltv_is_failure=True,
                ltv_limit="0.6",
                interest_rate_is_real=True,
            ),
            _loan(amount="0.25"),
        ]
    )
    assert config.loans == (
        InvestmentLoan(
            amount=Decimal("0.5"),
            interest_rate=Decimal("0.04"),
            repayment=LoanRepayment.INSTALMENTS,
            ltv_enforcement=True,
            ltv_is_failure=True,
            term_years=20,
            ltv_limit=Decimal("0.6"),
            interest_rate_is_real=True,
        ),
        InvestmentLoan(
            amount=Decimal("0.25"),
            interest_rate=Decimal("0.03"),
            repayment=LoanRepayment.AT_END,
            ltv_enforcement=False,
            ltv_is_failure=False,
        ),
    )
    assert config.weight_total == Decimal("1.75")


def test_yaml_parses_variable_loan_fields() -> None:
    config = _config(
        loans=[
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "0.015"},
                repayment="instalments",
                term_years=10,
                review_months=24,
            ),
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "0"},
            ),
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "-0.02"},
            ),
        ]
    )
    assert config.uses_federal_funds_rate
    assert config.loans[0].variable_rate == VariableRate(
        reference=ReferenceRate.FEDERAL_FUNDS, spread=Decimal("0.015")
    )
    assert config.loans[0].review_months == 24
    assert config.loans[1].variable_rate == VariableRate(
        reference=ReferenceRate.FEDERAL_FUNDS, spread=Decimal(0)
    )
    assert config.loans[1].review_months is None
    assert config.loans[2].variable_rate == VariableRate(
        reference=ReferenceRate.FEDERAL_FUNDS, spread=Decimal("-0.02")
    )

    fixed = _config(loans=[_loan()])
    assert not fixed.uses_federal_funds_rate


@pytest.mark.parametrize(
    ("loan", "pattern"),
    [
        (
            _loan(interest_rate=None),
            r"loans\[0\]\.interest_rate or variable_rate is required, and not both",
        ),
        (
            _loan(variable_rate={"reference": "federal_funds", "spread": "0.01"}),
            r"loans\[0\]\.interest_rate or variable_rate is required, and not both",
        ),
        (
            _loan(interest_rate=None, variable_rate={"spread": "0.01"}),
            r"loans\[0\]\.variable_rate\.reference is required",
        ),
        (
            _loan(interest_rate=None, variable_rate={"reference": "federal_funds"}),
            r"loans\[0\]\.variable_rate\.spread is required",
        ),
        (
            _loan(interest_rate=None, variable_rate="federal_funds"),
            r"loans\[0\]\.variable_rate must be a mapping",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={"reference": "sofr", "spread": "0.01"},
            ),
            r"loans\[0\]\.variable_rate\.reference must be one of federal_funds",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={
                    "reference": "federal_funds",
                    "spread": "0.01",
                    "extra": 1,
                },
            ),
            r"loans\[0\]\.variable_rate has unknown keys: extra",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "-1"},
            ),
            r"spread must be finite and greater than -1, got -1",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "NaN"},
            ),
            r"spread must be finite and greater than -1, got NaN",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "0.01"},
                interest_rate_is_real=True,
            ),
            r"interest_rate_is_real cannot be true with variable_rate",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "0.01"},
                repayment="instalments",
                term_years=5,
            ),
            r"review_months is required",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "0.01"},
                repayment="instalments",
                term_years=5,
                review_months=61,
            ),
            r"review_months must be at most 60",
        ),
        (
            _loan(review_months=12),
            r"review_months must be omitted unless repayment is instalments",
        ),
        (
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "0.01"},
                review_months=12,
            ),
            r"review_months must be omitted unless repayment is instalments",
        ),
    ],
)
def test_invalid_variable_rate_loans_are_refused(
    loan: dict[str, Any], pattern: str
) -> None:
    with pytest.raises(ValueError, match=pattern):
        _config(loans=[loan])


@pytest.mark.parametrize(
    ("debt", "pattern"),
    [
        (
            {"ffr": {"spread": "0.01"}},
            r"debt\.ffr is no longer supported; use debt\.variable_rate",
        ),
        ({"variable_rate": "federal_funds"}, r"debt\.variable_rate must be a mapping"),
        (
            {"variable_rate": {"spread": "0.01"}},
            r"debt\.variable_rate\.reference is required",
        ),
        (
            {"variable_rate": {"reference": "federal_funds"}},
            r"debt\.variable_rate\.spread is required",
        ),
        (
            {"variable_rate": {"reference": "sofr", "spread": "0.01"}},
            r"debt\.variable_rate\.reference must be one of federal_funds",
        ),
        (
            {"variable_rate": {"reference": "federal_funds", "spread": "0.01", "x": 1}},
            r"debt\.variable_rate has unknown keys: x",
        ),
    ],
)
def test_debt_variable_rate_refuses_invalid_values(
    debt: dict[str, Any], pattern: str
) -> None:
    data = _data()
    data["debt"] = debt
    with pytest.raises(ValueError, match=pattern):
        StudyConfiguration.from_mapping(data)


def test_debt_variable_rate_parses_reference_and_inflation_adjustment() -> None:
    data = _data()
    data["withdrawal_policy"]["type"] = "Part52WithdrawalPolicy"
    data["debt"] = {
        "variable_rate": {
            "reference": "federal_funds",
            "spread": "0.005",
            "inflation_adjustment": "0.02",
        }
    }
    config = StudyConfiguration.from_mapping(data)
    assert config.uses_federal_funds_rate
    assert config.ffr_spread == Decimal("0.005")
    assert config.ffr_inflation_adjustment == Decimal("0.02")


def test_debt_variable_rate_accepts_negative_spread() -> None:
    data = _data()
    data["withdrawal_policy"]["type"] = "Part52WithdrawalPolicy"
    data["debt"] = {"variable_rate": {"reference": "federal_funds", "spread": "-0.01"}}
    config = StudyConfiguration.from_mapping(data)
    assert config.ffr_spread == Decimal("-0.01")


def test_absent_loans_and_flags_default_to_existing_behaviour() -> None:
    config = StudyConfiguration.from_mapping(load_yaml(Path("examples/studies/ern_part52.yaml")))
    assert config.loans == ()
    assert config.debt_ltv_is_failure is True


@pytest.mark.parametrize(
    ("missing", "pattern"),
    [
        ("amount", r"loans\[0\]\.amount is required"),
        ("repayment", r"loans\[0\]\.repayment is required"),
        ("ltv_enforcement", r"loans\[0\]\.ltv_enforcement.*study must decide"),
        ("ltv_is_failure", r"loans\[0\]\.ltv_is_failure.*study must decide"),
    ],
)
def test_each_required_loan_field_is_enforced(missing: str, pattern: str) -> None:
    loan = _loan()
    del loan[missing]
    with pytest.raises(ValueError, match=pattern):
        _config(loans=[loan])


@pytest.mark.parametrize(
    ("loan", "pattern"),
    [
        (_loan(amount="0"), r"amount must be positive"),
        (_loan(amount="-1"), r"amount must be positive"),
        (_loan(interest_rate="-0.01"), r"interest_rate"),
        (_loan(repayment="bullet"), r"repayment must be one of at_end, instalments"),
        (_loan(term_years=1), r"term_years must be omitted"),
        (
            _loan(repayment="instalments"),
            r"term_years is required when repayment is instalments",
        ),
        (
            _loan(repayment="instalments", term_years=0),
            r"term_years must be a positive integer",
        ),
        (_loan(repayment="instalments", term_years=101), r"term_years must be at most 100"),
        (_loan(ltv_is_failure=True), r"ltv_limit is required"),
        (
            _loan(ltv_enforcement=True, ltv_limit=None),
            r"ltv_limit is required",
        ),
        (_loan(ltv_limit="0.5"), r"ltv_limit must be omitted"),
        (
            _loan(
                ltv_enforcement=True,
                ltv_is_failure=True,
                ltv_limit="0",
            ),
            r"ltv_limit must be greater than 0",
        ),
        (_loan(extra=1), r"unknown keys: extra"),
    ],
)
def test_invalid_loan_values_are_refused(loan: dict[str, Any], pattern: str) -> None:
    with pytest.raises(ValueError, match=pattern):
        _config(loans=[loan])


def test_loan_list_must_be_non_empty_and_bounded() -> None:
    with pytest.raises(ValueError, match="non-empty list"):
        _config(loans=[])
    with pytest.raises(ValueError, match="at most 10"):
        _config(loans=[_loan() for _ in range(11)])


def test_weights_must_sum_to_own_money_plus_loans() -> None:
    with pytest.raises(ValueError, match=r"exactly 1\.5.*100% of own money"):
        _config(
            loans=[_loan()],
            allocation={
                "type": "ConstantAllocationPolicy",
                "allocations": {"equity": "1.0", "bond": "0.4"},
            },
        )
    with pytest.raises(ValueError, match=r"within \[0, 1\.5\]"):
        _config(
            loans=[_loan()],
            allocation={"type": "ConstantAllocationPolicy", "equity_allocation": ["1.6"]},
        )


def test_weights_above_one_without_loans_tell_how_to_declare_a_loan() -> None:
    with pytest.raises(ValueError, match=r"declare it under loans"):
        _config(
            allocation={
                "type": "ConstantAllocationPolicy",
                "allocations": {"equity": "1.2", "bond": "0.3"},
            }
        )
    with pytest.raises(ValueError, match=r"declare it under loans"):
        _config(
            allocation={"type": "ConstantAllocationPolicy", "equity_allocation": ["1.2"]}
        )


def test_loan_weights_are_normalised_to_portfolio_shares() -> None:
    config = _config(
        loans=[_loan()],
        allocation={
            "type": "ConstantAllocationPolicy",
            "allocations": {"equity": "1.2", "bond": "0.3"},
        },
    )
    param = _build_unified_parameter_configs(config)[0]
    allocation, _ = _make_policy_resolver(config)(param)
    assert isinstance(allocation, ConstantAllocationPolicy)
    assert allocation.allocations == (
        ("bond", Decimal("0.2")),
        ("equity", Decimal("0.8")),
    )

    scalar = _config(loans=[_loan()])
    param = _build_unified_parameter_configs(scalar)[0]
    allocation, _ = _make_policy_resolver(scalar)(param)
    assert isinstance(allocation, ConstantAllocationPolicy)
    assert allocation.equity_allocation == Decimal(1)


def _allocation(config: StudyConfiguration) -> ConstantAllocationPolicy:
    param = _build_unified_parameter_configs(config)[0]
    allocation, _ = _make_policy_resolver(config)(param)
    assert isinstance(allocation, ConstantAllocationPolicy)
    return allocation


@pytest.mark.parametrize("amount", ["0.1", "0.2", "0.3", "0.5", "0.7", "1.9"])
def test_every_split_of_the_weights_gives_shares_that_add_up_to_1(amount: str) -> None:
    total = 1 + Decimal(amount)
    for step in range(int(total * 100) + 1):
        bond = Decimal(step) / 100
        for gold in (Decimal(0), (total - bond) / 2):
            allocation = _allocation(
                _config(
                    loans=[_loan(amount=amount)],
                    allocation={
                        "type": "ConstantAllocationPolicy",
                        "allocations": {
                            "bond": str(bond),
                            "equity": str(total - bond - gold),
                            "gold": str(gold),
                        },
                    },
                )
            )
            assert allocation.allocations is not None
            shares = dict(allocation.allocations)
            assert sum(shares.values()) == 1
            assert min(shares.values()) >= 0
            assert float(shares["bond"]) == pytest.approx(float(bond / total), abs=1e-15)


def test_a_long_weight_equal_to_the_maximum_is_the_whole_portfolio() -> None:
    config = _config(
        loans=[_loan(amount="0.6666666666666666666")],
        allocation={
            "type": "ConstantAllocationPolicy",
            "equity_allocation": ["1.6666666666666666666"],
        },
    )
    assert _allocation(config).equity_allocation == 1


def test_a_configuration_read_from_text_has_the_same_limit_of_loans() -> None:
    config = _config(loans=[_loan()])
    with pytest.raises(ValueError, match="at most 10"):
        replace(config, loans=config.loans * 11)


def test_loans_cannot_be_combined_with_spending_debt_or_ffr() -> None:
    base = _data(loans=[_loan()])
    for section, field, value in (
        ("debt", "interest_rate", "0.04"),
        ("debt", "ltv_limit", "0.5"),
        ("debt", "loan_draw_rate", "0.01"),
        ("debt", "borrow_pct", "0.5"),
        ("debt", "repays", False),
        ("debt", "ltv_enforcement", False),
        ("debt", "ltv_is_failure", False),
        ("debt", "interest_rate_is_real", True),
        (
            "debt",
            "variable_rate",
            {"reference": "federal_funds", "spread": "0.01"},
        ),
        (
            "omy",
            None,
            None,
        ),
    ):
        data = copy.deepcopy(base)
        if section == "omy":
            data["omy"] = {
                "contribution_amount": "0.1",
                "equity_weight": "0.5",
                "bond_weight": "0.5",
                "original_initial_wealth": "1000000",
            }
        else:
            data[section] = {field: value}
        with pytest.raises(ValueError, match="loans cannot be combined"):
            StudyConfiguration.from_mapping(data)


def test_loans_cannot_be_combined_with_other_policy_families() -> None:
    data = _data(loans=[_loan()])
    data["allocation_policy"] = {
        "type": "BuyAndHoldAllocationPolicy",
        "equity_allocation": ["1.5"],
    }
    with pytest.raises(ValueError, match=r"allocation_policy.type"):
        StudyConfiguration.from_mapping(data)

    data = _data(loans=[_loan()])
    data["withdrawal_policy"] = {
        "type": "ConstantWithdrawalPolicy",
        "withdrawal_rate": ["0.04"],
    }
    with pytest.raises(ValueError, match=r"withdrawal_policy.type"):
        StudyConfiguration.from_mapping(data)

    data = _data(loans=[_loan()])
    data["social_security"] = {"monthly_amount": "1000", "start_year": 1}
    with pytest.raises(ValueError, match="social_security"):
        StudyConfiguration.from_mapping(data)


def test_spending_ltv_failure_flag_is_refused_by_social_security_and_omy() -> None:
    data = _data()
    data["social_security"] = {"monthly_amount": "1000", "start_year": 1}
    data["debt"] = {"ltv_is_failure": False}
    with pytest.raises(ValueError, match="social_security cannot be combined"):
        StudyConfiguration.from_mapping(data)

    data = _data()
    data["withdrawal_policy"]["type"] = "Part49WithdrawalPolicy"
    data["omy"] = {
        "contribution_amount": "0.1",
        "equity_weight": "0.5",
        "bond_weight": "0.5",
        "original_initial_wealth": "1000000",
    }
    data["debt"] = {"ltv_is_failure": False}
    config = StudyConfiguration.from_mapping(data)
    from fbf.core.study.builder import _validate_omy_settings

    with pytest.raises(ValueError, match=r"debt.ltv_is_failure"):
        _validate_omy_settings(config)


def test_definition_version_round_trips_loans_and_flag() -> None:
    plain = _definition(_config())
    assert json.loads(plain.to_text())["format_version"] == 1
    assert "loans" not in json.loads(plain.to_text())["config"]

    flag = _definition(
        replace(
            _config(),
            withdrawal_policy_type="Part52WithdrawalPolicy",
            debt_ltv_is_failure=False,
        )
    )
    flag_payload = json.loads(flag.to_text())
    assert flag_payload["format_version"] == 2
    assert flag_payload["config"]["debt_ltv_is_failure"] is False
    assert flag_payload["config"]["loans"] == []
    assert StudyDefinition.from_text(flag.to_text()) == flag

    with_loans = _definition(
        _config(
            loans=[
                _loan(
                    repayment="instalments",
                    term_years=5,
                    ltv_enforcement=True,
                    ltv_is_failure=True,
                    ltv_limit="0.5",
                )
            ]
        )
    )
    payload = json.loads(with_loans.to_text())
    assert payload["format_version"] == 2
    assert payload["config"]["loans"] == [
        {
            "amount": "0.5",
            "interest_rate": "0.03",
            "repayment": "instalments",
            "ltv_enforcement": True,
            "ltv_is_failure": True,
            "term_years": 5,
            "ltv_limit": "0.5",
            "interest_rate_is_real": False,
        }
    ]
    assert StudyDefinition.from_text(with_loans.to_text()) == with_loans


def test_definition_version_3_round_trips_variable_loans() -> None:
    config = _config(
        loans=[
            _loan(
                interest_rate=None,
                variable_rate={"reference": "federal_funds", "spread": "0.01"},
                repayment="instalments",
                term_years=5,
                review_months=12,
            ),
            _loan(),
        ]
    )
    definition = _definition(config)
    payload = json.loads(definition.to_text())
    assert payload["format_version"] == 3
    assert payload["config"]["loans"][0]["variable_rate"] == {
        "reference": "federal_funds",
        "spread": "0.01",
    }
    assert payload["config"]["loans"][0]["review_months"] == 12
    assert payload["config"]["loans"][1]["variable_rate"] is None
    assert payload["config"]["loans"][1]["review_months"] is None
    assert StudyDefinition.from_text(definition.to_text()) == definition


def test_version_1_and_2_refuse_variable_loan_fields_and_default_them() -> None:
    variable = _definition(
        _config(
            loans=[
                _loan(
                    interest_rate=None,
                    variable_rate={"reference": "federal_funds", "spread": "0.01"},
                )
            ]
        )
    )
    payload = json.loads(variable.to_text())
    payload["format_version"] = 1
    with pytest.raises(ValueError, match=r"\$\.config\.loans: unknown key"):
        StudyDefinition.from_text(json.dumps(payload))

    payload = json.loads(variable.to_text())
    payload["format_version"] = 2
    with pytest.raises(
        ValueError,
        match=r"\$\.config\.loans\[0\]\.variable_rate: unknown key",
    ):
        StudyDefinition.from_text(json.dumps(payload))

    payload = json.loads(variable.to_text())
    payload["format_version"] = 2
    del payload["config"]["loans"][0]["variable_rate"]
    with pytest.raises(
        ValueError,
        match=r"\$\.config\.loans\[0\]\.review_months: unknown key",
    ):
        StudyDefinition.from_text(json.dumps(payload))

    fixed = _definition(_config(loans=[_loan()]))
    fixed_payload = json.loads(fixed.to_text())
    assert fixed_payload["format_version"] == 2
    assert "variable_rate" not in fixed_payload["config"]["loans"][0]
    assert "review_months" not in fixed_payload["config"]["loans"][0]
    assert StudyDefinition.from_text(fixed.to_text()) == fixed


def test_version_1_rejects_loan_fields_and_version_2_requires_them() -> None:
    payload = json.loads(_definition(_config()).to_text())
    payload["config"]["loans"] = []
    with pytest.raises(ValueError, match=r"\$\.config\.loans: unknown key"):
        StudyDefinition.from_text(json.dumps(payload))

    payload = json.loads(_definition(_config()).to_text())
    payload["config"]["debt_ltv_is_failure"] = True
    with pytest.raises(
        ValueError, match=r"\$\.config\.debt_ltv_is_failure: unknown key"
    ):
        StudyDefinition.from_text(json.dumps(payload))

    payload = json.loads(_definition(_config()).to_text())
    payload["format_version"] = 2
    with pytest.raises(ValueError, match=r"\$\.config\.debt_ltv_is_failure: missing key"):
        StudyDefinition.from_text(json.dumps(payload))


def test_the_hash_of_a_study_with_fixed_loans_is_unchanged() -> None:
    data = load_yaml(Path("examples/studies/ern_part2.yaml"))
    data["allocation_policy"] = {
        "type": "ConstantAllocationPolicy",
        "equity_allocation": ["0.75", "1.5"],
    }
    data["loans"] = [
        _loan(amount="0.3", repayment="instalments", term_years=20),
        _loan(amount="0.2", interest_rate="0.04", ltv_enforcement=True, ltv_limit="0.35"),
    ]
    assert _definition(StudyConfiguration.from_mapping(data)).definition_hash == (
        "bf3270193c72673564ac86e397d002b2bdbaad9bb46b3c4153f8b75bd7d9a4cf"
    )


def test_existing_definition_hashes_are_unchanged() -> None:
    """A study without data files keeps its hash, also those that now name some."""
    expected = {
        "ern_grid.yaml": "4014e3cde3aae0e51612b9813903da8009d4808514dae8ca2acd9fa32d2b39f9",
        "ern_grid_2016.yaml": "21abc2f7ad969d446c888db7f7f7104ef588c4cd260c82bbf3279097bf9fbd1b",
        "ern_part19.yaml": "27d5950d977463d8368b10caaf5a11cb002acc44efda5ad13e644ca7d568d408",
        "ern_part19_2017.yaml": "15199f78ad59456323ca55c572d4e95d96d9b9180b5c37d2fc9392133da1c046",
        "ern_part2.yaml": "79ff3b274e707592c7ea9e3de07dceaa8d46966795633b8492836815f11fb55a",
        "ern_part20.yaml": "7291e4805977edaea63297222837810b8a898a0458dbcee6aa105a292fe5baa6",
        "ern_part20_2017.yaml": "3c6c77a724a86426d72f32ef5a916320068aa43592160dd0b23a1911d20d425e",
        "ern_part2_2016.yaml": "6060675ce3f57c0c7e8a53ca2dfba485d242d3502d9bbfa6f8af5286677ce331",
        "ern_part3_replication.yaml": (
            "64e1e41e89ae9a7eabcd83a87ed71b558e44f36758d995bd382f565b54439881"
        ),
        "ern_part42.yaml": "e959cc6c8e83264255448a2da6f7fd65a4370f0ceae267e14d2e96e4ffbba16f",
        "ern_part42_2020.yaml": "439dcde17770aaba47bbd7824e5282ff625dab51d99b76216bcfb6334e556966",
        "ern_part49.yaml": "f67a753586ae82cb6d4cd0850666a8c6ed8143de472b9c9176b20d2d5dfdbfa1",
        "ern_part52.yaml": "069d571a467bbe6174c7640122739f2aa2b313e81521823b5eb4153533b15230",
        "ern_success_grid_2016.yaml": (
            "5bd4b7c26c0dad3a1c7fa53919045260daa33fe24d2f7aa72c01efb46b6dc919"
        ),
    }
    for name, digest in expected.items():
        config = StudyConfiguration.from_mapping(load_yaml(Path("examples/studies") / name))
        definition = StudyDefinition(
            replace(config, data_files=None), Money(Decimal(1000000), Currency.EUR)
        )
        assert definition.definition_hash == digest, name
