from __future__ import annotations

import json
from dataclasses import fields, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core.datasets.ern import DataFiles, ProjectionConfig
from fbf.core.domain.model.loan import InvestmentLoan, LoanRepayment
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.study.builder import (
    StudyConfiguration,
    StudyExperiment,
    _build_unified_parameter_configs,
    count_configurations,
)
from fbf.core.study.definition import StudyDefinition
from tests.support.yaml import load_yaml


def _config(name: str = "ern_part52.yaml") -> StudyConfiguration:
    return StudyConfiguration.from_mapping(
        load_yaml(Path("examples/studies") / name)
    )


def _definition(config: StudyConfiguration | None = None) -> StudyDefinition:
    return StudyDefinition(
        config=config or _config(),
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
    )


@pytest.mark.parametrize(
    "study",
    [
        "ern_part2.yaml",
        "ern_part19.yaml",
        "ern_part42.yaml",
        "ern_part42_2020.yaml",
        "ern_part52.yaml",
    ],
)
def test_study_definition_round_trips_all_configuration_fields(study: str) -> None:
    original = _definition(_config(study))

    assert StudyDefinition.from_text(original.to_text()) == original


@pytest.mark.parametrize("amount", ["0", "-0", "-0.01", "-5"])
def test_an_initial_wealth_that_is_not_above_0_is_refused(amount: str) -> None:
    with pytest.raises(ValueError, match="initial_wealth: must be above 0"):
        StudyDefinition(_config(), Money(Decimal(amount), Currency.EUR))

    payload = json.loads(_definition().to_text())
    payload["initial_wealth"]["amount"] = amount
    with pytest.raises(ValueError, match="initial_wealth: must be above 0"):
        StudyDefinition.from_text(json.dumps(payload))


def test_version_1_serialized_field_names_are_pinned() -> None:
    rich_config = replace(
        _config("ern_part2.yaml"),
        withdrawal_policy_type="Part52WithdrawalPolicy",
        projection_config=ProjectionConfig(),
        experiments=(StudyExperiment("case", Decimal("0.04"), Decimal("0.5")),),
        debt_on_track=OnTrackRule(),
    )
    payload = json.loads(_definition(rich_config).to_text())
    field_message = "Changing serialized fields requires a new format version."
    assert payload["format_version"] == 1
    assert set(payload) == {
        "format_version",
        "config",
        "initial_wealth",
    }, field_message
    assert set(payload["config"]) == {
        "name",
        "description",
        "version",
        "allocation_policy_type",
        "allocation_policy_values",
        "withdrawal_policy_type",
        "withdrawal_policy_values",
        "horizon_years",
        "allocation_weights",
        "cohort_horizon_years",
        "cohort_start_date",
        "cohort_end_date",
        "projection_config",
        "experiments",
        "final_value_target_values",
        "glidepath_start_values",
        "glidepath_end_values",
        "glidepath_slope_values",
        "glidepath_mode_values",
        "explicit_configurations",
        "omy_contribution_amount",
        "omy_equity_weight",
        "omy_bond_weight",
        "omy_original_initial_wealth",
        "omy_duration_months",
        "social_security_monthly_amount",
        "social_security_start_year",
        "debt_interest_rate",
        "debt_interest_rate_values",
        "debt_ltv_limit",
        "debt_ltv_enforcement",
        "debt_loan_draw_rate",
        "debt_interest_rate_is_real",
        "debt_borrow_pct",
        "debt_borrow_pct_values",
        "debt_drawdown_threshold",
        "debt_drawdown_threshold_values",
        "debt_repays",
        "debt_on_track",
        "ffr_spread",
        "ffr_inflation_adjustment",
        "expense_ratio",
        "withdrawal_frequency",
    }, field_message
    assert set(payload["config"]["projection_config"]) == {
        "historical_data_cutoff",
        "end_date",
        "phase_months",
        "equity_annual",
        "equity_annual_after",
        "bond_annual",
        "bond_annual_after",
        "inflation",
        "ffr",
    }, field_message
    assert set(payload["config"]["projection_config"]["inflation"]) == {
        "mode",
        "annual_rate",
    }, field_message
    assert set(payload["config"]["projection_config"]["ffr"]) == {
        "mode",
        "constant_rate",
    }, field_message
    assert set(payload["config"]["experiments"][0]) == {
        "id",
        "withdrawal_rate",
        "final_value_target",
    }, field_message
    assert set(payload["config"]["debt_on_track"]) == {
        "portfolio_return",
        "loan_rate",
        "final_value_target",
    }, field_message
    assert set(payload["initial_wealth"]) == {"amount", "currency"}, field_message


def test_round_trip_covers_optional_configuration_fields() -> None:
    base = _config("ern_part2.yaml")
    common: dict[str, Any] = {
        "allocation_weights": (("equity", Decimal("0.6")), ("bond", Decimal("0.4"))),
        "cohort_horizon_years": 20,
        "cohort_start_date": date(1920, 1, 1),
        "cohort_end_date": date(2020, 1, 1),
        "projection_config": ProjectionConfig(),
        "final_value_target_values": (Decimal("0.5"),),
        "glidepath_start_values": (Decimal("0.8"),),
        "glidepath_end_values": (Decimal("0.4"),),
        "glidepath_slope_values": (Decimal("0.5"),),
        "glidepath_mode_values": ("linear",),
        "expense_ratio": Decimal("0.001"),
    }
    configs = (
        replace(
            base,
            **common,
            experiments=(StudyExperiment("case", Decimal("0.04"), Decimal("0.5")),),
        ),
        replace(
            base,
            **common,
            explicit_configurations=({"equity_allocation": 0.6},),
        ),
        replace(
            base,
            **common,
            withdrawal_policy_type="Part52WithdrawalPolicy",
            debt_interest_rate=Decimal("0.01"),
            debt_interest_rate_values=(Decimal("0.01"),),
            debt_ltv_limit=Decimal("0.5"),
            debt_borrow_pct=Decimal("0.5"),
            debt_borrow_pct_values=(Decimal("0.5"),),
            debt_drawdown_threshold=Decimal("0.2"),
            debt_drawdown_threshold_values=(Decimal("0.2"),),
        ),
        replace(
            base,
            **common,
            withdrawal_policy_type="Part52WithdrawalPolicy",
            ffr_spread=Decimal("0.005"),
            ffr_inflation_adjustment=Decimal("0.02"),
        ),
        replace(
            base,
            **common,
            withdrawal_policy_type="Part49WithdrawalPolicy",
            debt_interest_rate=Decimal("0.01"),
            debt_interest_rate_values=(Decimal("0.01"),),
            debt_ltv_limit=Decimal("0.5"),
            debt_loan_draw_rate=Decimal("0.01"),
        ),
    )

    for config in configs:
        definition = _definition(config)
        assert StudyDefinition.from_text(definition.to_text()) == definition


def test_annual_frequency_survives_definition_round_trip() -> None:
    config = replace(
        _config("ern_part2.yaml"),
        withdrawal_frequency=WithdrawalFrequency.ANNUAL,
    )
    definition = _definition(config)

    restored = StudyDefinition.from_text(definition.to_text())

    assert restored.config.withdrawal_frequency is WithdrawalFrequency.ANNUAL


def test_on_track_rule_round_trips_without_drawdown_threshold() -> None:
    config = replace(
        _config("ern_part2.yaml"),
        withdrawal_policy_type="Part52WithdrawalPolicy",
        debt_on_track=OnTrackRule(),
    )
    definition = _definition(config)
    assert StudyDefinition.from_text(definition.to_text()) == definition


def test_decimal_text_is_canonical_without_context_rounding() -> None:
    base = _definition()
    first = replace(
        base,
        config=replace(
            base.config,
            withdrawal_policy_values=(Decimal("0.040"),),
            final_value_target_values=(Decimal("-0"),),
        ),
        initial_wealth=Money(Decimal("1E+6"), Currency.EUR),
    )
    second = replace(
        base,
        config=replace(
            base.config,
            withdrawal_policy_values=(Decimal("0.04"),),
            final_value_target_values=(Decimal(0),),
        ),
        initial_wealth=Money(Decimal("1000000.00"), Currency.EUR),
    )
    assert first.to_text() == second.to_text()
    assert first.definition_hash == second.definition_hash
    assert '"0.04"' in first.to_text()
    assert '"amount": "1000000"' in first.to_text()
    assert json.loads(first.to_text())["config"]["final_value_target_values"] == ["0"]
    exact = Decimal("123456789012345678901234567890.12345678901234567890")
    config = replace(base.config, withdrawal_policy_values=(exact,))
    assert _definition(config).config.withdrawal_policy_values == (exact,)
    assert StudyDefinition.from_text(_definition(config).to_text()).config == config

    exponent = replace(
        base.config,
        withdrawal_policy_values=(Decimal("1E+2"),),
    )
    plain = replace(base.config, withdrawal_policy_values=(Decimal(100),))
    assert _definition(exponent).to_text() == _definition(plain).to_text()


def test_decimal_with_a_huge_exponent_is_refused() -> None:
    payload = json.loads(_definition().to_text())
    payload["initial_wealth"]["amount"] = "1E+999999"
    with pytest.raises(ValueError, match="exponent is out of range"):
        StudyDefinition.from_text(json.dumps(payload))


def test_invalid_json_has_a_path() -> None:
    with pytest.raises(ValueError, match=r"\$: invalid JSON"):
        StudyDefinition.from_text("{")
    with pytest.raises(ValueError, match=r"\$: invalid JSON"):
        StudyDefinition.from_text('{"value": NaN}')

    payload = json.loads(_definition().to_text())
    del payload["config"]
    with pytest.raises(ValueError, match=r"\$\.config: missing key"):
        StudyDefinition.from_text(json.dumps(payload))


def test_unknown_version_and_keys_are_rejected() -> None:
    payload = json.loads(_definition().to_text())
    payload["format_version"] = 5
    with pytest.raises(ValueError, match=r"\$\.format_version: unsupported"):
        StudyDefinition.from_text(json.dumps(payload))

    payload = json.loads(_definition().to_text())
    payload["unexpected"] = True
    with pytest.raises(ValueError, match=r"\$\.unexpected: unknown key"):
        StudyDefinition.from_text(json.dumps(payload))

    del payload["unexpected"]
    payload["format_version"] = 1
    del payload["config"]["description"]
    with pytest.raises(ValueError, match=r"\$\.config\.description: missing key"):
        StudyDefinition.from_text(json.dumps(payload))


def test_wrong_json_value_types_are_rejected() -> None:
    payload = json.loads(_definition().to_text())
    payload["config"]["projection_config"] = {
        "historical_data_cutoff": None,
        "end_date": None,
        "phase_months": True,
        "equity_annual": "0.04",
        "equity_annual_after": "0.055",
        "bond_annual": "0.025",
        "bond_annual_after": "0.0225",
        "inflation": {"mode": "zero", "annual_rate": "0"},
        "ffr": {"mode": "last_observed_at_cutoff", "constant_rate": None},
    }
    with pytest.raises(
        ValueError, match=r"\$\.config\.projection_config\.phase_months: expected int"
    ):
        StudyDefinition.from_text(json.dumps(payload))

    payload["config"]["projection_config"]["phase_months"] = 120
    payload["config"]["projection_config"]["equity_annual"] = 0.04
    with pytest.raises(
        ValueError,
        match=r"\$\.config\.projection_config\.equity_annual: expected Decimal",
    ):
        StudyDefinition.from_text(json.dumps(payload))


def test_refuses_unrepresentable_values_at_construction() -> None:
    base = replace(
        _config("ern_part52.yaml"),
        debt_borrow_pct_values=None,
        debt_drawdown_threshold_values=None,
    )
    for invalid in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
        with pytest.raises(ValueError, match="finite"):
            StudyDefinition(
                replace(base, explicit_configurations=({"borrow_pct": invalid},)),
                Money(Decimal(1), Currency.EUR),
            )

    with pytest.raises(ValueError, match="datetime is not supported"):
        StudyDefinition(
            replace(base, cohort_start_date=datetime(2020, 1, 1)),
            Money(Decimal(1), Currency.EUR),
        )
    with pytest.raises(ValueError, match="unsupported explicit configuration value"):
        StudyDefinition(
            replace(base, explicit_configurations=({"borrow_pct": object()},)),
            Money(Decimal(1), Currency.EUR),
        )
    with pytest.raises(ValueError, match="represented exactly as a float"):
        StudyDefinition(
            replace(
                base,
                explicit_configurations=(
                    {"borrow_pct": Decimal("0.1234567890123456789")},
                ),
            ),
            Money(Decimal(1), Currency.EUR),
        )
    for invalid_float in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="float must be finite"):
            StudyDefinition(
                replace(base, explicit_configurations=({"borrow_pct": invalid_float},)),
                Money(Decimal(1), Currency.EUR),
            )

    exact_decimal = StudyDefinition(
        replace(base, explicit_configurations=({"borrow_pct": Decimal("0.6")},)),
        Money(Decimal(1), Currency.EUR),
    )
    explicit_value = json.loads(exact_decimal.to_text())["config"][
        "explicit_configurations"
    ][0]["borrow_pct"]
    assert type(explicit_value) is float
    assert explicit_value == 0.6


def test_data_files_use_format_version_4_and_round_trip() -> None:
    config = replace(
        _config("ern_part52.yaml"),
        data_files=DataFiles(
            equity="a" * 64,
            cpi="b" * 64,
        ),
    )
    definition = _definition(config)
    payload = json.loads(definition.to_text())

    assert payload["format_version"] == 4
    assert payload["config"]["data_files"]["equity"] == "a" * 64
    assert payload["config"]["data_files"]["cpi"] == "b" * 64
    assert StudyDefinition.from_text(definition.to_text()) == definition


def test_old_versions_reject_data_files_and_v4_requires_them() -> None:
    definition = _definition()
    for version in (1, 2, 3):
        payload = json.loads(definition.to_text())
        payload["format_version"] = version
        payload["config"]["data_files"] = None
        with pytest.raises(ValueError, match=r"\$\.config\.data_files: unknown key"):
            StudyDefinition.from_text(json.dumps(payload))

    with_files = _definition(
        replace(_config("ern_part2.yaml"), data_files=DataFiles(equity="a" * 64))
    )
    payload = json.loads(with_files.to_text())
    payload["config"]["data_files"] = None
    with pytest.raises(ValueError, match=r"\$\.config\.data_files"):
        StudyDefinition.from_text(json.dumps(payload))


def test_studies_without_files_keep_old_format_versions() -> None:
    part52 = _config("ern_part52.yaml")
    assert json.loads(_definition(part52).to_text())["format_version"] in (1, 2, 3)
    assert "data_files" not in json.loads(_definition(part52).to_text())["config"]


def _changed_decimal_axis(values: tuple[Decimal, ...] | None) -> tuple[Decimal, ...]:
    if not values:
        return (Decimal("0.001"),)
    return (values[0] + Decimal("0.001"), *values[1:])


def _changed_weights(
    values: tuple[tuple[str, Decimal], ...] | None,
) -> tuple[tuple[str, Decimal], ...]:
    if not values:
        return (("equity", Decimal("0.6")), ("bond", Decimal("0.4")))
    if len(values) == 1:
        return ((values[0][0], values[0][1] + Decimal("0.01")),)
    return (
        (values[0][0], values[0][1] + Decimal("0.01")),
        (values[-1][0], values[-1][1] - Decimal("0.01")),
        *values[1:-1],
    )


def test_hash_changes_when_any_configuration_field_changes() -> None:
    omy_config = _config("ern_part42_2020.yaml")
    plain = _config("ern_part2.yaml")
    part49 = replace(
        plain,
        withdrawal_policy_type="Part49WithdrawalPolicy",
        debt_interest_rate=Decimal("0.01"),
    )
    part52 = replace(
        plain,
        withdrawal_policy_type="Part52WithdrawalPolicy",
    )
    part52_variable = replace(part52, ffr_spread=Decimal("0.005"))
    changes: dict[str, Any] = {
        "name": lambda value: value + "-changed",
        "description": lambda value: value + "-changed",
        "version": lambda value: value + "-changed",
        "allocation_policy_type": lambda value: value + "-changed",
        "allocation_policy_values": _changed_decimal_axis,
        "withdrawal_policy_type": lambda value: value + "-changed",
        "withdrawal_policy_values": _changed_decimal_axis,
        "horizon_years": lambda value: (value[0] + 1,),
        "allocation_weights": _changed_weights,
        "cohort_horizon_years": lambda value: 2 if value is None else value + 1,
        "cohort_start_date": lambda value: (
            date(1871, 1, 1) if value is None else value + timedelta(days=1)
        ),
        "cohort_end_date": lambda value: (
            date(1871, 2, 1) if value is None else value + timedelta(days=1)
        ),
        "projection_config": lambda value: (
            ProjectionConfig()
            if value is None
            else replace(value, phase_months=value.phase_months + 1)
        ),
        "data_files": lambda value: (
            DataFiles(equity="a" * 64)
            if value is None
            else DataFiles(cpi="b" * 64)
        ),
        "experiments": lambda value: (
            (StudyExperiment("changed", Decimal("0.04"), Decimal("0.5")),)
            if value is None
            else (replace(value[0], id=value[0].id + "-changed"), *value[1:])
        ),
        "final_value_target_values": _changed_decimal_axis,
        "glidepath_start_values": _changed_decimal_axis,
        "glidepath_end_values": _changed_decimal_axis,
        "glidepath_slope_values": _changed_decimal_axis,
        "glidepath_mode_values": lambda value: (
            ("linear",) if value is None else (value[0] + "-changed", *value[1:])
        ),
        "explicit_configurations": lambda value: (
            ({"equity_allocation": 0.6},)
            if value is None
            else ({"equity_allocation": 0.6}, *value[1:])
        ),
        "omy_contribution_amount": lambda value: (
            Decimal(1) if value is None else value + Decimal(1)
        ),
        "omy_equity_weight": lambda value: (
            Decimal("0.6") if value is None else value + Decimal("0.01")
        ),
        "omy_bond_weight": lambda value: (
            Decimal("0.4") if value is None else value + Decimal("0.01")
        ),
        "omy_original_initial_wealth": lambda value: (
            Decimal(100) if value is None else value + Decimal(1)
        ),
        "omy_duration_months": lambda value: value + 12,
        "social_security_monthly_amount": lambda value: value + Decimal(1),
        "social_security_start_year": lambda value: value + 1,
        "debt_interest_rate": lambda value: (
            Decimal("0.01") if value is None else value + Decimal("0.001")
        ),
        "debt_interest_rate_values": _changed_decimal_axis,
        "debt_ltv_limit": lambda value: (
            Decimal("0.5") if value is None else value - Decimal("0.01")
        ),
        "debt_ltv_enforcement": lambda value: not value,
        "debt_loan_draw_rate": lambda value: (
            Decimal("0.01") if value is None else value + Decimal("0.001")
        ),
        "debt_interest_rate_is_real": lambda value: not value,
        "debt_borrow_pct": lambda value: (
            Decimal("0.5") if value is None else value - Decimal("0.01")
        ),
        "debt_borrow_pct_values": _changed_decimal_axis,
        "debt_drawdown_threshold": lambda value: (
            Decimal("0.5") if value is None else value - Decimal("0.01")
        ),
        "debt_drawdown_threshold_values": _changed_decimal_axis,
        "debt_repays": lambda value: not value,
        "debt_on_track": lambda value: (
            OnTrackRule()
            if value is None
            else replace(value, loan_rate=value.loan_rate + Decimal("0.01"))
        ),
        "ffr_spread": lambda value: (
            Decimal("0.01") if value is None else value + Decimal("0.001")
        ),
        "ffr_inflation_adjustment": lambda value: (
            Decimal("0.01") if value is None else value + Decimal("0.001")
        ),
        "expense_ratio": lambda value: (
            Decimal("0.01") if value is None else value + Decimal("0.001")
        ),
        "withdrawal_frequency": lambda value: (
            WithdrawalFrequency.ANNUAL
            if value is WithdrawalFrequency.MONTHLY
            else WithdrawalFrequency.MONTHLY
        ),
        "loans": lambda value: (
            InvestmentLoan(
                amount=Decimal("0.5"),
                interest_rate=Decimal("0.03"),
                repayment=LoanRepayment.AT_END,
                ltv_enforcement=False,
                ltv_is_failure=False,
            ),
        ),
        "debt_ltv_is_failure": lambda value: not value,
    }
    field_names = {field.name for field in fields(StudyConfiguration)}
    assert set(changes) == field_names, (
        "Add a hash-change case for every configuration field."
    )
    with_income = replace(
        omy_config,
        social_security_monthly_amount=Decimal(3000),
        social_security_start_year=31,
    )
    with_loans = plain
    debt_bases = {
        "debt_interest_rate": part52,
        "debt_interest_rate_values": part52,
        "debt_ltv_limit": part52,
        "debt_ltv_enforcement": part52,
        "debt_loan_draw_rate": part49,
        "debt_interest_rate_is_real": part49,
        "debt_borrow_pct": part52,
        "debt_borrow_pct_values": part52,
        "debt_drawdown_threshold": part52,
        "debt_drawdown_threshold_values": part52,
        "debt_repays": part52,
        "debt_on_track": part52,
        "ffr_spread": part52,
        "ffr_inflation_adjustment": part52_variable,
        "debt_ltv_is_failure": part52,
    }
    for field_name, change in changes.items():
        if field_name.startswith("social_security_"):
            base = with_income
        elif field_name == "loans":
            base = with_loans
        elif field_name in debt_bases:
            base = debt_bases[field_name]
        else:
            base = omy_config
        changed = replace(base, **{field_name: change(getattr(base, field_name))})
        assert (
            _definition(changed).definition_hash != _definition(base).definition_hash
        ), field_name


def test_hash_changes_for_initial_wealth() -> None:
    original = _definition()
    assert replace(
        original,
        initial_wealth=Money(Decimal(1000001), Currency.EUR),
    ).definition_hash != original.definition_hash
    assert json.loads(original.to_text())["initial_wealth"]["currency"] == "EUR"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("horizon_years", []),
        ("horizon_years", [0]),
        ("horizon_years", [30, -1]),
        ("cohort_horizon_years", 0),
        ("cohort_horizon_years", -1),
    ],
)
def test_invalid_horizons_are_rejected_in_text_and_yaml(field: str, value: Any) -> None:
    message = rf"cohorts\.{field} must"

    payload = json.loads(_definition().to_text())
    payload["config"][field] = value
    with pytest.raises(ValueError, match=message):
        StudyDefinition.from_text(json.dumps(payload))

    data = load_yaml(Path("examples/studies/ern_part52.yaml"))
    data["cohorts"][field] = value
    with pytest.raises(ValueError, match=message):
        StudyConfiguration.from_mapping(data)


@pytest.mark.parametrize(
    "study", sorted(path.name for path in Path("examples/studies").glob("*.yaml"))
)
def test_configurations_are_counted_as_they_are_built(study: str) -> None:
    config = _config(study)
    assert count_configurations(config) == len(_build_unified_parameter_configs(config))


def test_a_huge_study_is_counted_without_building_it() -> None:
    rates = tuple(Decimal(index) / 1_000_000 for index in range(100_000))
    config = replace(
        _config("ern_grid.yaml"), withdrawal_policy_values=rates, final_value_target_values=rates
    )
    others = len(config.allocation_policy_values) * len(config.horizon_years)
    assert count_configurations(config) == others * 10**10


@pytest.mark.parametrize(
    "entry",
    [
        {"equity_allocation": 0.5} | {f"k{index}": 0 for index in range(20)},
        {"equity_allocation": 0.5, "note": "x" * 101},
        {"equity_allocation": 0.5, "x" * 101: 0},
        {"equity_allocation": 0.5, "note": 10**100},
    ],
)
def test_an_explicit_configuration_cannot_be_large(entry: dict[str, Any]) -> None:
    payload = json.loads(_definition(_config("ern_part20.yaml")).to_text())
    payload["config"]["explicit_configurations"][0] = entry
    with pytest.raises(ValueError, match="more than"):
        StudyDefinition.from_text(json.dumps(payload))


def test_an_experiment_id_cannot_be_long() -> None:
    config = _config("ern_part3_replication.yaml")
    assert config.experiments is not None
    long = replace(config.experiments[0], id="x" * 101)
    with pytest.raises(ValueError, match="more than 100 characters"):
        replace(config, experiments=(long, *config.experiments[1:]))
