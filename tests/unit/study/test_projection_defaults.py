"""A ``dataset`` section takes its defaults from ``ProjectionConfig``, like a study without one."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.datasets.ern import FfrFuturePolicy, InflationProjectionPolicy, ProjectionConfig
from fbf.core.study import StudyConfiguration, configuration


def _study(dataset: dict[str, Any]) -> dict[str, Any]:
    return {
        "dataset": dataset,
        "cohorts": {"horizon_years": [30]},
        "allocation_policy": {"type": "ConstantAllocationPolicy", "equity_allocation": [0.6]},
        "withdrawal_policy": {"type": "FixedRealWithdrawalPolicy", "withdrawal_rate": [0.04]},
    }


@dataclass(frozen=True)
class _OtherDefaults(ProjectionConfig):
    phase_months: int = 7
    equity_annual: Decimal = Decimal("0.11")
    equity_annual_after: Decimal = Decimal("0.12")
    bond_annual: Decimal = Decimal("0.13")
    bond_annual_after: Decimal = Decimal("0.14")
    inflation: InflationProjectionPolicy = field(
        default_factory=lambda: InflationProjectionPolicy("constant", Decimal("0.15"))
    )
    ffr: FfrFuturePolicy = field(default_factory=lambda: FfrFuturePolicy("fail"))


@pytest.mark.parametrize("dataset", [{}, {"projection": {"equity": {}, "inflation": {}}}])
def test_defaults_come_from_projection_config(
    dataset: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(configuration, "ProjectionConfig", _OtherDefaults)

    parsed = StudyConfiguration.from_mapping(_study(dataset)).projection_config

    for item in fields(ProjectionConfig):
        assert getattr(parsed, item.name) == getattr(_OtherDefaults(), item.name), item.name


def test_an_empty_dataset_section_equals_no_section() -> None:
    parsed = StudyConfiguration.from_mapping(_study({})).projection_config

    assert parsed == ProjectionConfig()
