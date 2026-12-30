"""Production streaming and whole-plan aggregate conformance.

This is a routine regression test, not a full-grid E2E. It executes a
production subset (four representative cells across all 1,739 cohorts),
streams it in multiple slices, and compares every per-cell aggregate against
the independent oracle with exact Decimal equality.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import (
    ExecutionOptions,
    execute_study_plan,
    iter_execute_study_plan,
)
from fbf.core.study import BuiltStudy, StudyConfiguration, build_study_plan
from tests.support.ern.constants import (
    CANONICAL_DATA_DIR,
    COHORTS_PER_CELL,
    SWR_GRID_ORACLE_CSV,
    OracleTable,
    load_oracle_table,
)

INITIAL_WEALTH = Money(Decimal("1000000"), Currency.EUR)

_WEIGHTS = (Decimal("0.5"), Decimal("0.75"))
_RATES = (Decimal("0.03"), Decimal("0.04"))
_HORIZON = 30
_FV_TARGET = Decimal("0.0")
_EXPECTED_UNITS = len(_WEIGHTS) * len(_RATES) * COHORTS_PER_CELL
_SLICE_UNITS = 500
_ROUNDING = ROUND_HALF_EVEN

_AggregateKey = tuple[float, float, int, float]
_Aggregate = tuple[int, int, Decimal]


def _build_subset_plan() -> BuiltStudy:
    config = StudyConfiguration(
        name="D2 Streaming Aggregate",
        description="Production streaming aggregate regression",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=_WEIGHTS,
        withdrawal_policy_type="FixedRealWithdrawalPolicy",
        withdrawal_policy_values=_RATES,
        horizon_years=(_HORIZON,),
        cohort_horizon_years=60,
        final_value_target_values=(_FV_TARGET,),
        expense_ratio=Decimal("0.0005"),
    )
    return build_study_plan(config, str(CANONICAL_DATA_DIR), INITIAL_WEALTH)


def _cell_key(unit: Any) -> _AggregateKey:
    return (
        float(unit.parameter_config.values["equity_allocation"]),
        float(unit.parameter_config.values["withdrawal_rate"]),
        int(unit.parameter_config.values["horizon_years"]),
        float(unit.parameter_config.values.get("final_value_target", 0)),
    )


def _aggregate(units: Sequence[Any], results: Sequence[Any]) -> dict[_AggregateKey, _Aggregate]:
    counts: dict[_AggregateKey, tuple[int, int]] = {}
    for unit, result in zip(units, results, strict=True):
        key = _cell_key(unit)
        total, successes = counts.get(key, (0, 0))
        success = result.statistics is not None and result.statistics.success
        counts[key] = (total + 1, successes + int(success))

    return {
        key: (
            total,
            successes,
            (Decimal(successes) / Decimal(total) * Decimal(100)).quantize(
                Decimal("1"), rounding=_ROUNDING
            ),
        )
        for key, (total, successes) in counts.items()
    }


def _expected_cell_keys() -> set[_AggregateKey]:
    return {
        (float(weight), float(rate), _HORIZON, float(_FV_TARGET))
        for weight in _WEIGHTS
        for rate in _RATES
    }


def _assert_matches_oracle(
    aggregates: dict[_AggregateKey, _Aggregate], oracle: OracleTable
) -> None:
    assert set(aggregates) == _expected_cell_keys()
    for key, (total, _successes, success_pct) in aggregates.items():
        weight, rate, horizon, _fv = key
        assert total == COHORTS_PER_CELL
        assert success_pct == Decimal(oracle[(weight, horizon)][rate])


def test_streaming_aggregate_matches_independent_oracle() -> None:
    pytest.importorskip("numba")

    built = _build_subset_plan()
    oracle = load_oracle_table(SWR_GRID_ORACLE_CSV)
    options = ExecutionOptions(
        summary_only=True,
    )

    assert len(built.plan.units) == _EXPECTED_UNITS
    assert len(built.cohorts) == COHORTS_PER_CELL

    units: list[Any] = []
    results: list[Any] = []
    slice_starts: list[int] = []
    for chunk in iter_execute_study_plan(built, options, max_units_per_slice=_SLICE_UNITS):
        slice_starts.append(chunk.start_index)
        units.extend(chunk.result.plan.units)
        results.extend(chunk.result.results)

    assert len(slice_starts) > 1
    assert slice_starts[0] == 0
    assert slice_starts == sorted(set(slice_starts))
    assert len(units) == _EXPECTED_UNITS
    assert len(results) == _EXPECTED_UNITS

    streaming = _aggregate(units, results)
    _assert_matches_oracle(streaming, oracle)

    whole_plan = execute_study_plan(built, options)
    assert len(whole_plan.plan.units) == _EXPECTED_UNITS
    assert len(whole_plan.results) == _EXPECTED_UNITS
    whole_plan_aggregates = _aggregate(whole_plan.plan.units, whole_plan.results)
    _assert_matches_oracle(whole_plan_aggregates, oracle)
    assert whole_plan_aggregates == streaming
