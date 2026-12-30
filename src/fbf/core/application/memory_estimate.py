"""Estimate the memory of a study before running it, and fit workers in a limit.

The costs were fitted to measured peaks (D046). ``tools/measure_memory.py`` compares them
with new measurements.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from math import ceil, floor

from fbf.core.application.cohort_batches import OpenStudy, split_cohorts
from fbf.core.domain.policies.types import AllocationPolicyType, WithdrawalPolicyType
from fbf.core.execution import (
    _DEFAULT_MATERIALIZED_SLICE_UNITS,
    _DEFAULT_SUMMARY_SLICE_UNITS,
)

# Interpreter, libraries, loaded dataset, and compiling one kernel. Some systems keep 40 MiB
# more of the libraries resident than others (D046).
_BASE_BYTES = 200 * 2**20
# Compiling the glidepath kernel, which only the first run of an installation does.
_GLIDEPATH_COMPILE_BYTES = 60 * 2**20
_SAFETY_FACTOR = Fraction(11, 10)  # allocator and measurement headroom
_GENERAL_UNIT_BYTES = 1600  # summary results
_GENERAL_PATH_BYTES = 410  # path state
_MONTH_BYTES = 31  # per-horizon monthly state
_HORIZON_MONTH_BYTES = 11  # all-horizon state
_GROWTH_MONTH_BYTES = Fraction(21, 2)  # growth-series monthly state
_DEBT_BASE_BYTES = 1822  # debt executor state
_DEBT_UNIT_BYTES = 2243  # debt summary results
_DEBT_GROWTH_MONTH_BYTES = Fraction(25, 2)  # debt growth-series state
_SCHEDULE_MONTH_BYTES = 144  # federal funds schedule of one horizon
_RATE_MONTH_BYTES = 9  # monthly rates of one interest rate and horizon, as floats
_MONTHLY_GENERAL_PATH_BYTES = 2310  # materialized general path
_MONTHLY_PART49_PATH_BYTES = 3150  # materialized Part 49 path
_MONTHLY_PART52_PATH_BYTES = 2340  # materialized Part 52 path

# Parameters that do not change the path, and those that do not change its growth factors.
_NOT_IN_PATH = frozenset({"final_value_target", "experiment_id"})
_NOT_IN_GROWTH = _NOT_IN_PATH | {
    "withdrawal_rate",
    "horizon_years",
    "interest_rate",
    "borrow_pct",
    "drawdown_threshold",
    "debt_interest_rate_is_real",
    "ltv_limit",
    "ltv_enforcement",
    "loan_draw_rate",
}


class OutputMode(Enum):
    """Choose whether only summary results or full monthly paths are retained."""

    SUMMARY = "summary"
    MONTHLY = "monthly"


@dataclass(frozen=True, slots=True)
class MemoryEstimate:
    """Peak memory in bytes for the whole study and its largest batch."""

    units: int
    run_bytes: int
    batch_units: int
    batch_bytes: int


@dataclass(frozen=True, slots=True)
class WorkerPlan:
    """Batch size and concurrent workers that fit within a memory limit."""

    max_units: int
    workers: int
    worker_bytes: int


def _months(study: OpenStudy, horizon_years: int) -> int:
    """Months of one path. In an OMY study the extra work is part of the horizon."""
    return horizon_years * 12 + 1 - (study.definition.config.omy_duration_months or 0)


def _horizon_years(values: Mapping[str, object]) -> int:
    horizon = values["horizon_years"]
    if isinstance(horizon, bool) or not isinstance(horizon, int):
        raise ValueError("parameter configurations require integer horizon_years")
    return horizon


def _fixed_bytes(study: OpenStudy) -> Fraction:
    """Peak of a process before it runs any cohort, with the margin."""
    default = study.definition.config.allocation_policy_type
    glidepath = any(
        AllocationPolicyType.from_yaml_name(str(config.values.get("type", default)))
        is AllocationPolicyType.GLIDEPATH
        for config in study.param_configs
    )
    return _SAFETY_FACTOR * _BASE_BYTES + (_GLIDEPATH_COMPILE_BYTES if glidepath else 0)


def _cohort_bytes(study: OpenStudy, mode: OutputMode) -> Fraction:
    """Memory that each cohort of a batch adds, with the margin."""
    configurations = tuple(dict(config.items()) for config in study.param_configs)
    units = len(configurations)
    horizons = {_horizon_years(values) for values in configurations}
    months_by_horizon = {
        horizon: _months(study, horizon) for horizon in horizons
    }
    longest = max(months_by_horizon.values())
    horizon_months = sum(months_by_horizon.values())

    growth_series = {
        tuple((name, value) for name, value in values.items() if name not in _NOT_IN_GROWTH)
        for values in configurations
    }
    paths: dict[tuple[tuple[str, object], ...], int] = {}
    for values in configurations:
        path = tuple(
            (name, value) for name, value in values.items() if name not in _NOT_IN_PATH
        )
        paths[path] = months_by_horizon[_horizon_years(values)]
    interest_rates = {values.get("interest_rate") for values in configurations}

    config = study.definition.config
    policy = WithdrawalPolicyType.from_yaml_name(config.withdrawal_policy_type)
    # With the on-track rule, a horizon cannot use the market series of a longer one.
    market_months = horizon_months if config.debt_on_track is not None else longest
    if config.loans or policy in (
        WithdrawalPolicyType.PART49,
        WithdrawalPolicyType.PART52,
    ):
        per_cohort = Fraction(_DEBT_BASE_BYTES + _DEBT_UNIT_BYTES * units)
        per_cohort += _MONTH_BYTES * market_months
        per_cohort += _DEBT_GROWTH_MONTH_BYTES * len(growth_series) * market_months
        per_cohort += _RATE_MONTH_BYTES * len(interest_rates) * horizon_months
    else:
        per_cohort = Fraction(
            _GENERAL_UNIT_BYTES * units + _GENERAL_PATH_BYTES * len(paths)
            + _MONTH_BYTES * longest + _HORIZON_MONTH_BYTES * horizon_months
        )
        per_cohort += _GROWTH_MONTH_BYTES * len(growth_series) * longest
    if config.uses_federal_funds_rate:
        # The plan holds the schedule even when no debt uses it.
        per_cohort += _SCHEDULE_MONTH_BYTES * horizon_months

    if mode is OutputMode.MONTHLY:
        if config.loans or policy is WithdrawalPolicyType.PART49:
            bytes_per_path_month = _MONTHLY_PART49_PATH_BYTES
        elif policy is WithdrawalPolicyType.PART52:
            bytes_per_path_month = _MONTHLY_PART52_PATH_BYTES
        else:
            bytes_per_path_month = _MONTHLY_GENERAL_PATH_BYTES
        per_cohort += bytes_per_path_month * sum(paths.values())
    return _SAFETY_FACTOR * per_cohort


def estimate_memory(
    study: OpenStudy,
    mode: OutputMode = OutputMode.SUMMARY,
    *,
    max_units: int | None = None,
) -> MemoryEstimate:
    """Estimate the peak memory of a study, without building its plan.

    ``max_units`` is the target size of a batch, as in ``split_cohorts``. The default is
    20,000 simulations, or 500 with monthly values.
    """
    if max_units is None:
        max_units = (
            _DEFAULT_SUMMARY_SLICE_UNITS
            if mode is OutputMode.SUMMARY
            else _DEFAULT_MATERIALIZED_SLICE_UNITS
        )
    batches = split_cohorts(study, max_units=max_units)
    if not batches:
        raise ValueError("cannot estimate a study with no cohorts")
    units = len(study.param_configs)
    batch_cohorts = len(batches[0])
    fixed, per_cohort = _fixed_bytes(study), _cohort_bytes(study, mode)
    return MemoryEstimate(
        units=len(study.cohorts) * units,
        run_bytes=ceil(fixed + per_cohort * len(study.cohorts)),
        batch_units=batch_cohorts * units,
        batch_bytes=ceil(fixed + per_cohort * batch_cohorts),
    )


def plan_workers(
    study: OpenStudy,
    mode: OutputMode = OutputMode.SUMMARY,
    *,
    memory_limit_bytes: int,
) -> WorkerPlan:
    """Return the batch size and the number of workers that fit in ``memory_limit_bytes``.

    The batch is the default one, or the largest that fits when the default does not.
    Raises ``ValueError`` when a single cohort does not fit. The number of workers depends
    only on memory, so the caller also limits it to its processors.
    """
    units = len(study.param_configs)
    estimate = estimate_memory(study, mode)
    batch_cohorts = estimate.batch_units // units
    worker_bytes = estimate.batch_bytes
    if worker_bytes > memory_limit_bytes:
        fixed, per_cohort = _fixed_bytes(study), _cohort_bytes(study, mode)
        batch_cohorts = floor((memory_limit_bytes - fixed) / per_cohort)
        if batch_cohorts < 1:
            raise ValueError(
                f"One cohort needs {ceil(fixed + per_cohort)} bytes, but the memory limit "
                f"is {memory_limit_bytes} bytes"
            )
        worker_bytes = ceil(fixed + per_cohort * batch_cohorts)
    batches = ceil(Fraction(len(study.cohorts), batch_cohorts))
    return WorkerPlan(
        max_units=batch_cohorts * units,
        workers=min(memory_limit_bytes // worker_bytes, batches),
        worker_bytes=worker_bytes,
    )


__all__ = [
    "OutputMode",
    "MemoryEstimate",
    "WorkerPlan",
    "estimate_memory",
    "plan_workers",
]
