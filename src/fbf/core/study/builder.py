"""Reusable CLI builders — translate YAML input into domain objects.

Every CLI command that constructs an ExperimentDefinition or ResearchPlan
from a YAML file uses these functions.  They form the adapter between the
CLI presentation layer and the frozen domain layer.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fbf.core.datasets import prepare_ern_dataset
from fbf.core.datasets._monthly import add_months, normalize_dd_mm_yyyy
from fbf.core.datasets.ern import (
    FfrFuturePolicy,
    InflationProjectionPolicy,
    PreparedDatasetMetadata,
    ProjectionConfig,
)
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies import (
    AllocationPolicyType,
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
    GlidepathAllocationPolicy,
    WithdrawalFrequency,
    WithdrawalPolicyType,
)
from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule, validate_borrow_pct
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_non_negative_decimal_sequence,
    validate_unit_interval_decimal,
    validate_unit_interval_decimal_sequence,
)
from fbf.core.study.internal.cohort.generator import CohortGenerator
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.internal.omy_timeline import OmyTimeline, resolve_omy_timeline
from fbf.core.study.internal.parameter.axis import ParameterAxis
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.internal.parameter.engine import ParameterSweepEngine
from fbf.core.study.plan import (
    ResearchPlan,
    materialize_research_plan,
)

if TYPE_CHECKING:
    from fbf.core.study.definition import StudyDefinition, StudyProvenance


def load_yaml(path: Path) -> dict[str, Any]:
    """Load and parse a YAML file.  Raises FileNotFoundError, yaml.YAMLError, or ValueError."""
    try:
        import yaml
    except ImportError as err:
        raise RuntimeError(
            "PyYAML is not installed. YAML loading is an optional capability "
            "that requires PyYAML. Install it with: pip install fbf-core[dev]. "
            "Alternatively, pass a dict directly to StudyConfiguration.from_yaml()."
        ) from err
    raw = path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if not isinstance(data, dict):
        msg = f"Expected YAML mapping at root of {path}, got {type(data).__name__}"
        raise yaml.YAMLError(msg)
    return data


def load_ffr_rates(
    data_dir: str,
) -> tuple[tuple[date, Decimal], ...]:
    """Load an FFR (Federal Funds Rate) dataset from a canonical CSV file.

    The FFR dataset is a rate-only time series (not a ``MarketSnapshot``).
    It is loaded directly from the data directory, bypassing the standard
    ``Dataset`` loader.

    Parameters
    ----------
    data_dir:
        Directory containing the FFR CSV file.

    Returns
    -------
    tuple[tuple[date, Decimal], ...]
        Ordered (date, annual_rate) pairs from the FFR dataset.

    Raises
    ------
    FileNotFoundError
        If the FFR dataset file does not exist.
    ValueError
        If the file format is invalid.
    """
    ffr_path = Path(data_dir) / "ffr.csv"
    if not ffr_path.exists():
        raise FileNotFoundError(
            f"FFR dataset not found: {ffr_path}"
        )

    import csv

    rates: list[tuple[date, Decimal]] = []
    with open(ffr_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw_date = row["date"] if "date" in row else row["DD-MM-YYYY"]
            raw_date = normalize_dd_mm_yyyy(raw_date)
            d = date.fromisoformat(raw_date)
            r = Decimal(row["value"])
            rates.append((d, r))

    if not rates:
        raise ValueError(f"FFR dataset {ffr_path} contains no rates")
    return tuple(rates)


def build_interest_rate_schedule(
    ffr_rates: tuple[tuple[date, Decimal], ...],
    spread: Decimal,
    start_date: date,
    horizon_months: int,
    *,
    lag_months: int = 0,
    inflation_adjustment: Decimal | None = None,
    forward_fill: bool = True,
    forward_rate: Decimal | None = None,
) -> tuple[Decimal, ...]:
    """Build an interest rate schedule from FFR data + spread.

    Maps FFR rates to simulation periods by date alignment. When lag_months=1
    (ERN Part 52 convention), month T's interest uses the FFR observed at
    month T-1.

    For real-terms datasets (CPI=0), the CPI adjustment
    (CPI_prev/CPI_curr) collapses to 1. The nominal FFR must therefore be
    converted to real terms by subtracting expected inflation. When
    inflation_adjustment is provided, the schedule rate is
    max(0, FFR - inflation_adjustment + spread). When None, no adjustment
    is applied (nominal FFR + spread).

    Parameters
    ----------
    ffr_rates:
        Ordered (date, annual_rate) pairs from the FFR dataset.
    spread:
        Spread to add to each FFR rate (e.g. 0.0050 for FFR + 0.50%).
    start_date:
        Start date of the simulation cohort.
    horizon_months:
        Number of months in the simulation horizon.
    lag_months:
        Number of months to lag the FFR observation (default 0).
        ERN Part 52 uses lag_months=1: month T uses FFR from month T-1.
        At T=0, the rate at the cohort's start date is a filler because the
        path accrues no interest at T=0, so that rate is never consumed.
        The FFR dataset is dated on day 1 of each month.
    inflation_adjustment:
        Expected annual inflation to subtract from nominal FFR to obtain
        the real rate. Required for real-terms datasets where CPI=0.
        E.g., Decimal("0.02") for 2% expected inflation.

    Returns
    -------
    tuple[Decimal, ...]
        Per-period annual interest rates (FFR + spread) for the simulation.

    Raises
    ------
    ValueError
        If the FFR dataset does not cover the required period (except at
        T=0 when lag_months>0, where the start-date rate is used as filler).
    """
    # Build date -> rate lookup
    rate_map: dict[date, Decimal] = dict(ffr_rates)
    available_dates = sorted(rate_map.keys())
    earliest = available_dates[0] if available_dates else None
    latest = available_dates[-1] if available_dates else None

    schedule: list[Decimal] = []
    import calendar

    for month_idx in range(horizon_months):
        total_months = start_date.year * 12 + start_date.month - 1 + month_idx
        year, month_index = divmod(total_months, 12)
        month = month_index + 1
        day = min(start_date.day, calendar.monthrange(year, month)[1])
        period_date = date(year, month, day)
        observation_month = add_months(start_date, month_idx - lag_months)
        observation_day = min(
            start_date.day,
            calendar.monthrange(
                observation_month.year, observation_month.month
            )[1],
        )
        observation_date = date(
            observation_month.year, observation_month.month, observation_day
        )
        rate = rate_map.get(observation_month)
        if rate is None:
            if latest is not None and observation_date > latest:
                if forward_rate is not None:
                    rate = forward_rate
                elif forward_fill:
                    rate = rate_map[latest]
                elif lag_months > 0:
                    raise ValueError(
                        "No FFR observation beyond "
                        f"{latest.isoformat()} and forward filling is disabled"
                    )
                else:
                    raise ValueError(
                        "No FFR observation for "
                        f"{period_date.isoformat()} and forward filling is disabled"
                    )
            elif lag_months > 0 and month_idx == 0 and earliest is not None:
                rate = rate_map.get(period_date, rate_map[earliest])
            elif lag_months > 0:
                raise ValueError(
                    f"No FFR rate available for lagged date {observation_date} "
                    f"(period {month_idx}, start={start_date}, lag={lag_months}). "
                    f"Available range: {earliest} to {latest}."
                )
            else:
                raise ValueError(
                    f"No FFR rate available for {period_date}. "
                    f"Available range: {earliest} to {latest}. "
                    f"Requested start_date={start_date}, horizon_months={horizon_months}, "
                    f"period_date={period_date}. "
                    f"Provide FFR data covering the full simulation period, or restrict "
                    f"cohorts to dates within the available rate dataset."
                )

        # Convert nominal FFR to real rate if inflation_adjustment provided
        if inflation_adjustment is not None:
            real_rate = rate - inflation_adjustment
            if real_rate < Decimal("0"):
                real_rate = Decimal("0")
            schedule.append(real_rate + spread)
        else:
            schedule.append(rate + spread)

    return tuple(schedule)


def _prepare_ffr_rates(
    ffr_rates: tuple[tuple[date, Decimal], ...],
    *,
    cutoff: date | None,
    policy: FfrFuturePolicy,
) -> tuple[tuple[tuple[date, Decimal], ...], bool, Decimal | None]:
    """Apply cutoff and explicit future policy to FFR observations."""
    if cutoff is None:
        raise ValueError(
            "FFR historical cutoff is required when FFR rates are enabled; "
            "provide prepared dataset metadata or dataset.historical_data_cutoff"
        )

    filtered = tuple((when, rate) for when, rate in ffr_rates if when <= cutoff)
    if not filtered:
        raise ValueError(
            f"No FFR observation at or before historical cutoff {cutoff.isoformat()}"
        )
    if policy.mode == "fail":
        return filtered, False, None
    if policy.mode == "constant_rate":
        assert policy.constant_rate is not None
        return filtered, False, policy.constant_rate
    return filtered, True, None


def _parse_optional_date(
    mapping: Mapping[str, Any], key: str, *, prefix: str = "cohorts"
) -> date | None:
    """Parse an optional monthly ISO date (``YYYY-MM`` or ``YYYY-MM-DD``)."""
    raw = mapping.get(key)
    if raw is None:
        return None
    if isinstance(raw, datetime):
        raise ValueError(
            f"{prefix}.{key} must be a date without a time component"
        )
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str):
        raise ValueError(
            f"{prefix}.{key} must be an ISO date (YYYY-MM or YYYY-MM-DD)"
        )

    parts = raw.split("-")
    valid_shape = (
        len(parts) in (2, 3)
        and len(parts[0]) == 4
        and len(parts[1]) == 2
        and (len(parts) == 2 or len(parts[2]) == 2)
    )
    if not valid_shape:
        raise ValueError(
            f"{prefix}.{key} must be an ISO date (YYYY-MM or YYYY-MM-DD), "
            f"got {raw!r}"
        )

    normalised = raw if len(parts) == 3 else f"{raw}-01"
    try:
        return date.fromisoformat(normalised)
    except ValueError as exc:
        raise ValueError(
            f"{prefix}.{key} is not a valid calendar date: {raw!r}"
        ) from exc


def _to_decimal(raw: object, message: str) -> Decimal:
    """Convert a raw value to Decimal with the caller's validation message."""
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(message) from None


def _parse_experiments(data: Mapping[str, Any]) -> tuple[StudyExperiment, ...] | None:
    raw = data.get("experiments")
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError("experiments must be a non-empty list of mappings")
    experiments: list[StudyExperiment] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        if not isinstance(entry, Mapping):
            raise ValueError(f"experiments[{index}] must be a mapping")
        experiment_id = entry.get("id")
        if not isinstance(experiment_id, str) or not experiment_id:
            raise ValueError(f"experiments[{index}].id must be a non-empty string")
        if experiment_id in seen:
            raise ValueError(f"Duplicate experiment id {experiment_id!r}")
        seen.add(experiment_id)
        raw_rate = entry.get("withdrawal_rate")
        raw_target = entry.get("final_value_target")
        withdrawal_rate = _to_decimal(
            raw_rate, f"experiments[{index}].withdrawal_rate must be a decimal number"
        )
        final_value_target = _to_decimal(
            raw_target, f"experiments[{index}].final_value_target must be a decimal number"
        )
        validate_non_negative_decimal(
            withdrawal_rate,
            field=f"experiments[{index}].withdrawal_rate",
        )
        experiments.append(
            StudyExperiment(
                id=experiment_id,
                withdrawal_rate=withdrawal_rate,
                final_value_target=final_value_target,
            )
        )
    return tuple(experiments)


def _parse_dataset_configuration(
    data: Mapping[str, Any],
) -> ProjectionConfig | None:
    raw_dataset = data.get("dataset")
    if raw_dataset is None:
        return None
    if not isinstance(raw_dataset, Mapping):
        raise ValueError("dataset must be a mapping")

    identifier = raw_dataset.get("identifier")
    if identifier is not None and not isinstance(identifier, str):
        raise ValueError("dataset.identifier must be a string when provided")

    cutoff = _parse_optional_date(
        raw_dataset, "historical_data_cutoff", prefix="dataset"
    )
    raw_projection = raw_dataset.get("projection")
    if raw_projection is None:
        raw_projection = {}
    if not isinstance(raw_projection, Mapping):
        raise ValueError("dataset.projection must be a mapping")

    end_date = _parse_optional_date(
        raw_projection, "end_date", prefix="dataset.projection"
    )
    phase_months = raw_projection.get("phase_months", 120)
    if not isinstance(phase_months, int) or isinstance(phase_months, bool):
        raise ValueError("dataset.projection.phase_months must be an integer")
    if phase_months < 0:
        raise ValueError("dataset.projection.phase_months must be non-negative")

    def _rate(
        mapping: Mapping[str, Any], key: str, default: Decimal, *, field: str
    ) -> Decimal:
        raw = mapping.get(key, default)
        return _to_decimal(raw, f"{field} must be a decimal number")

    raw_equity = raw_projection.get("equity", {})
    raw_bonds = raw_projection.get("bonds", {})
    if not isinstance(raw_equity, Mapping):
        raise ValueError("dataset.projection.equity must be a mapping")
    if not isinstance(raw_bonds, Mapping):
        raise ValueError("dataset.projection.bonds must be a mapping")

    raw_inflation = raw_projection.get("inflation", {})
    if not isinstance(raw_inflation, Mapping):
        raise ValueError("dataset.projection.inflation must be a mapping")
    inflation_mode = raw_inflation.get("mode", "zero")
    if inflation_mode not in ("zero", "constant"):
        raise ValueError("dataset.projection.inflation.mode must be 'zero' or 'constant'")
    inflation_rate = _rate(
        raw_inflation,
        "annual_rate",
        Decimal("0"),
        field="dataset.projection.inflation.annual_rate",
    )
    inflation = InflationProjectionPolicy(
        mode=inflation_mode, annual_rate=inflation_rate
    )

    raw_ffr = raw_projection.get("ffr", {})
    if not isinstance(raw_ffr, Mapping):
        raise ValueError("dataset.projection.ffr must be a mapping")
    ffr_mode = raw_ffr.get("policy", raw_ffr.get("mode", "last_observed_at_cutoff"))
    if ffr_mode not in ("fail", "constant_rate", "last_observed_at_cutoff"):
        raise ValueError(
            "dataset.projection.ffr.policy must be 'fail', 'constant_rate', or "
            "'last_observed_at_cutoff'"
        )
    raw_ffr_rate = raw_ffr.get("constant_rate", raw_ffr.get("rate"))
    ffr_rate: Decimal | None = None
    if raw_ffr_rate is not None:
        ffr_field = (
            "dataset.projection.ffr.constant_rate"
            if "constant_rate" in raw_ffr
            else "dataset.projection.ffr.rate"
        )
        ffr_rate = _to_decimal(raw_ffr_rate, f"{ffr_field} must be a decimal number")
    ffr = FfrFuturePolicy(mode=ffr_mode, constant_rate=ffr_rate)

    return ProjectionConfig(
        historical_data_cutoff=cutoff,
        end_date=end_date,
        phase_months=phase_months,
        equity_annual=_rate(
            raw_equity,
            "annual_real_return",
            Decimal("0.04"),
            field="dataset.projection.equity.annual_real_return",
        ),
        equity_annual_after=_rate(
            raw_equity,
            "annual_real_return_after",
            Decimal("0.055"),
            field="dataset.projection.equity.annual_real_return_after",
        ),
        bond_annual=_rate(
            raw_bonds,
            "annual_real_return",
            Decimal("0.025"),
            field="dataset.projection.bonds.annual_real_return",
        ),
        bond_annual_after=_rate(
            raw_bonds,
            "annual_real_return_after",
            Decimal("0.0225"),
            field="dataset.projection.bonds.annual_real_return_after",
        ),
        inflation=inflation,
        ffr=ffr,
    )


def build_cohort_specs(
    dataset: Dataset,
    horizon_months: int,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[CohortSpecification, ...]:
    """Generate horizon-feasible cohorts, optionally within an inclusive range.

    A retirement in month ``W`` starts at the snapshot of month ``W-1``.  The
    default range covers every ``W`` for which the dataset holds
    ``horizon_months`` snapshots counted from ``W`` itself, the rule of the
    Part 3 manifest.  So it starts at the first snapshot and ends one snapshot
    before the last feasible window.  An omitted bound takes its default; an
    explicit one may select any feasible window.

    Returns an empty tuple when ``end_date`` is omitted and the dataset is too
    short for one default cohort.
    """
    if end_date is None:
        last_index = len(dataset) - horizon_months - 1
        if last_index < 0:
            return ()
        end_date = dataset.snapshots[last_index].date
    return CohortGenerator.generate_range(
        dataset,
        horizon_months,
        start_date if start_date is not None else dataset.start_date,
        end_date,
    )


def build_initial_portfolio(initial_wealth: Money, dataset: Dataset) -> Portfolio:
    """Build an ``Portfolio`` representing the initial wealth.

    Derives asset classes from the dataset's initial snapshot and constructs
    holdings so that the portfolio value at that snapshot is intended to equal
    ``initial_wealth``:

    ``units_i = (initial_wealth × weight_i) / price_i[0]``

    where ``weight_i = 1 / n_assets`` for each asset class.

    Decimal division may round for arbitrary price pairs, so the invariant is
    not guaranteed to hold to the last Decimal digit.  The Numba admission
    check compares the float64 representations of the portfolio value and
    ``initial_wealth``, which is the precision used by the kernels.

    The month-0 allocation policy rebalances to its target split afterward.
    """
    initial_snapshot = dataset[0]
    asset_classes = list(initial_snapshot.index_levels.keys())

    n_assets = len(asset_classes)
    weight = Decimal("1") / Decimal(str(n_assets))

    holdings = []
    for asset_class in asset_classes:
        price = initial_snapshot.index_levels[asset_class]
        units = (initial_wealth.amount * weight) / price
        holdings.append(AssetHolding(asset_class=asset_class, units=units))

    return Portfolio(holdings=tuple(holdings))


# ---------------------------------------------------------------------------
# v0.6 — study configuration model
#
# One normalized interpretation of study YAML, consumed by run, validate,
# compare and optimize.  There is a single materialization flow:
#
#     YAML -> StudyConfiguration -> parameter configurations ->
#       per-cohort/per-configuration units -> ResearchPlan
#
# The study YAML is the sole source of study-definition parameters.  The three
# value-bearing fields (``allocation_policy.equity_allocation``,
# ``withdrawal_policy.withdrawal_rate``, ``cohorts.horizon_years``) are all
# arrays; their Cartesian product is the study configuration space.  There is
# no base/fallback/override layer and no implicit default.
# ---------------------------------------------------------------------------


def _parse_decimal_values(
    policy: dict[str, Any], key: str, *, field: str | None = None
) -> tuple[Decimal, ...]:
    """Parse a required non-empty decimal value array from a policy mapping."""
    path = field or key
    raw_values = policy.get(key)
    if not isinstance(raw_values, list) or not raw_values:
        raise ValueError(f"{path} must be a non-empty list of decimal numbers")
    values: list[Decimal] = []
    for index, raw in enumerate(raw_values):
        values.append(_to_decimal(raw, f"{path}[{index}] must be a decimal number"))
    return tuple(values)


def _parse_optional_decimal_array(
    data: dict[str, Any], key: str, *, field: str | None = None
) -> tuple[Decimal, ...] | None:
    """Parse an optional decimal value array from the study YAML root mapping.

    Returns ``None`` when the key is absent or explicitly set to ``null``.
    Raises ``ValueError`` when the key is present but structurally invalid.
    """
    path = field or key
    raw = data.get(key)
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError(
            f"{path} must be a non-empty list of decimal numbers when provided"
        )
    values: list[Decimal] = []
    for index, item in enumerate(raw):
        values.append(_to_decimal(item, f"{path}[{index}] must be a decimal number"))
    return tuple(values)


def _parse_allocation_weights(
    raw: Any,
) -> tuple[tuple[str, Decimal], ...]:
    """Parse and validate an explicit ``allocation_policy.allocations`` mapping.

    Weights are validated (asset-class coverage is checked later against the
    dataset portfolio) and returned in canonical, id-sorted order.
    """
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError(
            "allocation_policy.allocations must be a non-empty mapping of "
            "asset-class id to decimal weight"
        )
    parsed: dict[str, Decimal] = {}
    for asset_id, raw_weight in raw.items():
        if not isinstance(asset_id, str) or not asset_id:
            raise ValueError(
                "allocation_policy.allocations keys must be non-empty asset-class "
                "id strings"
            )
        parsed[asset_id] = _to_decimal(
            raw_weight,
            f"allocation_policy.allocations[{asset_id!r}] must be a decimal number",
        )
    policy = ConstantAllocationPolicy(allocations=parsed)
    assert policy.allocations is not None
    return policy.allocations


def _parse_optional_decimal_scalar(
    data: dict[str, Any], key: str, *, field: str | None = None
) -> Decimal | None:
    """Parse an optional decimal scalar from a mapping.

    Returns ``None`` when the key is absent or explicitly set to ``null``.
    Raises ``ValueError`` when the key is present but not a valid number.
    """
    path = field or key
    raw = data.get(key)
    if raw is None:
        return None
    return _to_decimal(raw, f"{path} must be a valid decimal number")


def _parse_debt_scalar_or_values(
    data: dict[str, Any],
    key: str,
    *,
    list_validator: Callable[..., Decimal] | None = None,
    scalar_validator: Callable[..., Decimal] | None = None,
) -> tuple[Decimal | None, tuple[Decimal, ...] | None]:
    """Parse a debt field in scalar or list form and validate requested values."""
    raw = data.get(key)
    if isinstance(raw, list):
        values: list[Decimal] = []
        for index, item in enumerate(raw):
            field = f"debt.{key}[{index}]"
            value = _to_decimal(item, f"{field} must be a valid decimal number")
            if list_validator is not None:
                value = list_validator(value, field=field)
            values.append(value)
        return None, tuple(values)
    if raw is None:
        return None, None
    scalar = _to_decimal(raw, f"debt.{key} must be a valid decimal number")
    if scalar_validator is not None:
        scalar = scalar_validator(scalar, field=f"debt.{key}")
    return scalar, None


def _parse_optional_string_array(
    data: dict[str, Any], key: str
) -> tuple[str, ...] | None:
    """Parse an optional string value array from a mapping.

    Returns ``None`` when the key is absent or explicitly set to ``null``.
    Raises ``ValueError`` when the key is present but structurally invalid.
    """
    raw = data.get(key)
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{key} must be a non-empty list of strings when provided")
    for item in raw:
        if not isinstance(item, str):
            raise ValueError(f"{key} must contain only strings") from None
    return tuple(raw)


def _parse_withdrawal_frequency(raw: object) -> WithdrawalFrequency:
    """Parse a withdrawal frequency from YAML."""
    if not isinstance(raw, str):
        raise ValueError("withdrawal_policy.frequency must be a string")
    try:
        return WithdrawalFrequency(raw)
    except ValueError:
        valid = ", ".join(f.value for f in WithdrawalFrequency)
        raise ValueError(
            f"withdrawal_policy.frequency must be one of {valid}, "
            f"got {raw!r}"
        ) from None


def build_allocation_policy(
    policy_type: str,
    scalar: Decimal | None = None,
    *,
    allocations: Mapping[str, Decimal] | None = None,
) -> AllocationPolicy:
    """Build the concrete allocation policy for the declared YAML ``type``.

    ``scalar`` is the legacy ``equity_allocation`` value; ``allocations`` is the
    explicit multi-asset mapping. The two forms are mutually exclusive on
    ``ConstantAllocationPolicy``.
    """
    policy_enum = AllocationPolicyType.from_yaml_name(policy_type)
    if policy_enum is AllocationPolicyType.CONSTANT:
        return ConstantAllocationPolicy(
            equity_allocation=scalar, allocations=allocations
        )
    if policy_enum is AllocationPolicyType.BUY_AND_HOLD:
        if allocations is not None:
            raise ValueError(
                "BuyAndHoldAllocationPolicy does not support explicit allocations"
            )
        assert scalar is not None
        return BuyAndHoldAllocationPolicy(equity_allocation=scalar)
    raise ValueError(f"Unsupported allocation policy type: {policy_type!r}")


def build_glidepath_allocation_policy(
    start_equity: Decimal,
    end_equity: Decimal,
    slope: Decimal,
    mode: str,
) -> GlidepathAllocationPolicy:
    """Build a GlidepathAllocationPolicy from its four parameters."""
    return GlidepathAllocationPolicy(
        start_equity=start_equity,
        end_equity=end_equity,
        slope=slope,
        mode=mode,
    )


def build_withdrawal_policy(
    policy_type: str,
    scalar: Decimal,
    *,
    borrow_pct: Decimal | None = None,
    drawdown_threshold: Decimal | None = None,
    repays: bool = True,
    on_track: OnTrackRule | None = None,
    frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
) -> WithdrawalPolicy:
    """Build a WithdrawalPolicy from its YAML type name and scalar value."""
    policy_enum = WithdrawalPolicyType.from_yaml_name(policy_type)
    if policy_enum is WithdrawalPolicyType.FIXED_REAL:
        return FixedRealWithdrawalPolicy(withdrawal_rate=scalar, frequency=frequency)
    if policy_enum is WithdrawalPolicyType.CONSTANT:
        return ConstantWithdrawalPolicy(withdrawal_rate=scalar, frequency=frequency)
    if policy_enum is WithdrawalPolicyType.PART49:
        from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
        return Part49WithdrawalPolicy(withdrawal_rate=scalar, frequency=frequency)
    if policy_enum is WithdrawalPolicyType.PART52:
        return build_part52_withdrawal_policy(
            withdrawal_rate=scalar,
            borrow_pct=borrow_pct or Decimal("0"),
            drawdown_threshold=(
                drawdown_threshold
                if drawdown_threshold is not None
                else Decimal("0")
            ),
            frequency=frequency,
            repays=repays,
            on_track=on_track,
        )
    raise ValueError(f"Unsupported withdrawal policy type: {policy_type!r}")


def build_part52_withdrawal_policy(
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
    drawdown_threshold: Decimal,
    *,
    frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
    repays: bool = True,
    on_track: OnTrackRule | None = None,
) -> WithdrawalPolicy:
    """Build a Part52WithdrawalPolicy from its three parameters."""
    from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
    return Part52WithdrawalPolicy(
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
        drawdown_threshold=drawdown_threshold,
        frequency=frequency,
        repays=repays,
        on_track=on_track,
    )


@dataclass(frozen=True)
class StudyExperiment:
    """One explicit study experiment (for example a canonical Part 3 pair)."""

    id: str
    withdrawal_rate: Decimal
    final_value_target: Decimal

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("experiment id must be a non-empty string")
        validate_non_negative_decimal(
            self.withdrawal_rate, field="experiment withdrawal_rate"
        )
        validate_non_negative_decimal(
            self.final_value_target, field="experiment final_value_target"
        )


# Every configuration repeats these texts, and a study may have thousands.
_MAX_EXPLICIT_PARAMETERS = 20
_MAX_PARAMETER_TEXT = 100


def _validate_parameter_sizes(config: StudyConfiguration) -> None:
    """Refuse names and texts that would make each configuration large."""
    texts: list[str] = [item.id for item in config.experiments or ()]
    texts.extend(config.glidepath_mode_values or ())
    for index, entry in enumerate(config.explicit_configurations or ()):
        if len(entry) > _MAX_EXPLICIT_PARAMETERS:
            raise ValueError(
                f"explicit_configurations[{index}] has {len(entry)} parameters, "
                f"more than {_MAX_EXPLICIT_PARAMETERS}"
            )
        for name, value in entry.items():
            texts.extend((name, str(value)))
    if any(len(text) > _MAX_PARAMETER_TEXT for text in texts):
        raise ValueError(
            "a parameter name, a parameter value, or an experiment id has more than "
            f"{_MAX_PARAMETER_TEXT} characters"
        )


def _is_positive_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


@dataclass(frozen=True)
class StudyConfiguration:
    """The normalized study configuration — the single YAML interpretation layer.

    All four CLI consumers (``run``, ``validate``, ``compare``, ``optimize``)
    build their plans from this object; no command parses study YAML directly.

    The study YAML is the sole source of study-definition parameters.  Two
    parameterization modes are supported:

    **Mode A — Independent axis arrays (Cartesian product):**
    Each value-bearing field is an array; the Cartesian product of the arrays
    is the study configuration space.

    **Mode B — Explicit parameter combinations:**
    ``allocation_policy.configurations`` lists individual parameter dicts.
    Each dict may declare its own ``type`` and otherwise inherits
    ``allocation_policy.type``.  The ``withdrawal_rate`` and
    ``horizon_years`` axes are still Cartesian-producted with the explicit
    configurations.

    ``configurations`` and axis-based policy parameters are mutually exclusive.

    Fields
    ------
    name / description / version:
        Study metadata.
    allocation_policy_type / allocation_policy_values:
        The declared allocation policy and its ``equity_allocation`` array
        (Mode A only; empty tuple in Mode B).
    withdrawal_policy_type / withdrawal_policy_values:
        The declared withdrawal policy and its ``withdrawal_rate`` array.
    withdrawal_frequency:
        The declared withdrawal frequency.
    horizon_years:
        The declared ``cohorts.horizon_years`` array.
    cohort_horizon_years:
        Optional separate horizon used only to determine the cohort universe.
    cohort_start_date / cohort_end_date:
        Optional inclusive bounds for retirement-cohort start dates
        (``cohorts.start_date`` / ``cohorts.end_date``).  They constrain
        cohort selection only; they do not alter the dataset or its
        historical/projection boundary.
    explicit_configurations:
        Explicit policy parameter dicts (Mode B only; ``None`` in Mode A).
        Each dict maps parameter names to scalar values appropriate for its
        own ``type`` or, when omitted, the declared
        ``allocation_policy_type``.
    """

    name: str
    description: str
    version: str
    allocation_policy_type: str
    allocation_policy_values: tuple[Decimal, ...]
    withdrawal_policy_type: str
    withdrawal_policy_values: tuple[Decimal, ...]
    horizon_years: tuple[int, ...]
    # Explicit multi-asset weights (asset-class id -> weight), one fixed
    # configuration rather than a grid axis. ``None`` for the legacy scalar form.
    allocation_weights: tuple[tuple[str, Decimal], ...] | None = None
    # Optional: specify a different horizon for cohort generation.
    # ERN uses a fixed cohort set determined by the longest horizon (60y)
    # across ALL studies for comparability. When set, cohorts are generated
    # for this horizon even if the actual simulation horizons are shorter.
    cohort_horizon_years: int | None = None
    # Optional inclusive bounds for the retirement-cohort start dates.
    # These constrain cohort generation only; they do not alter the dataset,
    # its historical/projection boundary, or the simulation horizon.
    cohort_start_date: date | None = None
    cohort_end_date: date | None = None
    projection_config: ProjectionConfig | None = None
    experiments: tuple[StudyExperiment, ...] | None = None
    final_value_target_values: tuple[Decimal, ...] | None = None
    glidepath_start_values: tuple[Decimal, ...] | None = None
    glidepath_end_values: tuple[Decimal, ...] | None = None
    glidepath_slope_values: tuple[Decimal, ...] | None = None
    glidepath_mode_values: tuple[str, ...] | None = None
    explicit_configurations: tuple[dict[str, Any], ...] | None = None
    # Part 42 OMY parameters (None when OMY is not configured)
    omy_contribution_amount: Decimal | None = None
    omy_equity_weight: Decimal | None = None
    omy_bond_weight: Decimal | None = None
    omy_original_initial_wealth: Decimal | None = None
    omy_duration_months: int | None = None
    # Social Security external income (None when not configured)
    social_security_monthly_amount: Decimal | None = None
    social_security_start_year: int | None = None
    # Part 49 debt parameters (None when leverage is not configured)
    # debt_interest_rate is the legacy scalar; debt_interest_rate_values is the
    # new array form for grid-axis support. When values is set, it takes precedence.
    debt_interest_rate: Decimal | None = None
    debt_interest_rate_values: tuple[Decimal, ...] | None = None
    debt_ltv_limit: Decimal | None = None
    debt_ltv_enforcement: bool = True
    debt_loan_draw_rate: Decimal | None = None
    debt_interest_rate_is_real: bool = False
    # Part 52 timing-leverage parameters
    debt_borrow_pct: Decimal | None = None
    debt_borrow_pct_values: tuple[Decimal, ...] | None = None
    debt_drawdown_threshold: Decimal | None = None
    debt_drawdown_threshold_values: tuple[Decimal, ...] | None = None
    debt_repays: bool = True
    debt_on_track: OnTrackRule | None = None
    # S6.2 FFR integration parameters
    ffr_spread: Decimal | None = None
    ffr_inflation_adjustment: Decimal | None = None
    # ERN Part 52 expense ratio (annual). None means no expense deduction.
    expense_ratio: Decimal | None = None
    withdrawal_frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY

    def __post_init__(self) -> None:
        """Validate normalized leverage and expense values at construction."""
        if not isinstance(self.withdrawal_frequency, WithdrawalFrequency):
            raise ValueError(
                "withdrawal_frequency: expected WithdrawalFrequency"
            )
        if not self.horizon_years:
            raise ValueError(
                "cohorts.horizon_years must be a non-empty list of positive integers"
            )
        if not all(_is_positive_integer(years) for years in self.horizon_years):
            raise ValueError("cohorts.horizon_years must contain only positive integers")
        if self.cohort_horizon_years is not None and not _is_positive_integer(
            self.cohort_horizon_years
        ):
            raise ValueError("cohorts.cohort_horizon_years must be a positive integer")
        _validate_parameter_sizes(self)
        omy_fields = {
            "omy_contribution_amount": self.omy_contribution_amount,
            "omy_equity_weight": self.omy_equity_weight,
            "omy_bond_weight": self.omy_bond_weight,
            "omy_original_initial_wealth": self.omy_original_initial_wealth,
        }
        missing_omy = [name for name, value in omy_fields.items() if value is None]
        if missing_omy and len(missing_omy) != len(omy_fields):
            raise ValueError(
                "Incomplete omy section; missing " + ", ".join(missing_omy)
            )
        if self.omy_duration_months is not None:
            if isinstance(self.omy_duration_months, bool) or not isinstance(
                self.omy_duration_months, int
            ):
                raise ValueError("omy.duration_months must be a positive integer")
            if self.omy_duration_months <= 0:
                raise ValueError("omy.duration_months must be a positive integer")
            if missing_omy:
                raise ValueError("omy.duration_months requires the other omy fields")
        elif not missing_omy:
            object.__setattr__(self, "omy_duration_months", 12)

        ss_fields = (
            self.social_security_monthly_amount,
            self.social_security_start_year,
        )
        if (ss_fields[0] is None) != (ss_fields[1] is None):
            raise ValueError(
                "social_security.monthly_amount and social_security.start_year "
                "must both be set"
            )
        if ss_fields[0] is not None:
            if not isinstance(ss_fields[0], Decimal):
                raise ValueError("social_security.monthly_amount must be a decimal")
            if ss_fields[0] <= 0:
                raise ValueError("social_security.monthly_amount must be positive")
            if (
                isinstance(ss_fields[1], bool)
                or not isinstance(ss_fields[1], int)
                or ss_fields[1] < 1
            ):
                raise ValueError(
                    "social_security.start_year must be an integer at least 1"
                )
            debt_or_ffr_set = (
                self.debt_interest_rate is not None
                or self.debt_interest_rate_values is not None
                or self.debt_ltv_limit is not None
                or self.debt_loan_draw_rate is not None
                or self.debt_borrow_pct is not None
                or self.debt_borrow_pct_values is not None
                or self.debt_drawdown_threshold is not None
                or self.debt_drawdown_threshold_values is not None
                or self.debt_on_track is not None
                or self.ffr_spread is not None
                or self.ffr_inflation_adjustment is not None
                or self.debt_interest_rate_is_real
                or not self.debt_repays
                or not self.debt_ltv_enforcement
            )
            if debt_or_ffr_set:
                raise ValueError(
                    "social_security cannot be combined with debt or FFR settings"
                )
        for index, value in enumerate(self.withdrawal_policy_values):
            validate_non_negative_decimal(
                value, field=f"withdrawal_policy_values[{index}]"
            )
        if self.final_value_target_values is not None:
            validate_non_negative_decimal_sequence(
                self.final_value_target_values, field="final_value_target"
            )
        if self.debt_interest_rate is not None:
            validate_non_negative_decimal(
                self.debt_interest_rate, field="debt.interest_rate"
            )
        if self.debt_interest_rate_values is not None:
            validate_non_negative_decimal_sequence(
                self.debt_interest_rate_values, field="debt.interest_rate"
            )
        if self.debt_ltv_limit is not None:
            validate_unit_interval_decimal(
                self.debt_ltv_limit,
                field="debt.ltv_limit",
            )
        if self.debt_loan_draw_rate is not None:
            validate_non_negative_decimal(
                self.debt_loan_draw_rate, field="debt.loan_draw_rate"
            )
        if self.debt_borrow_pct is not None:
            validate_borrow_pct(self.debt_borrow_pct, field="debt.borrow_pct")
        if self.debt_borrow_pct_values is not None:
            for index, value in enumerate(self.debt_borrow_pct_values):
                validate_borrow_pct(
                    value, field=f"debt.borrow_pct[{index}]"
                )
        if self.debt_drawdown_threshold is not None:
            validate_unit_interval_decimal(
                self.debt_drawdown_threshold, field="debt.drawdown_threshold"
            )
        if self.debt_drawdown_threshold_values is not None:
            validate_unit_interval_decimal_sequence(
                self.debt_drawdown_threshold_values,
                field="debt.drawdown_threshold",
            )
        if not isinstance(self.debt_repays, bool):
            raise ValueError("debt.repays must be a boolean")
        if self.debt_on_track is not None:
            if self.debt_drawdown_threshold is not None or (
                self.debt_drawdown_threshold_values is not None
            ):
                raise ValueError("debt.on_track cannot be combined with debt.drawdown_threshold")
            if not isinstance(self.debt_on_track, OnTrackRule):
                raise ValueError("debt.on_track must be an OnTrackRule")
        if self.expense_ratio is not None:
            validate_non_negative_decimal(
                self.expense_ratio, field="expense_ratio"
            )
        if (
            self.debt_loan_draw_rate is not None
            and self.debt_interest_rate is None
            and self.debt_interest_rate_values is None
        ):
            raise ValueError(
                "debt.interest_rate is required when debt.loan_draw_rate "
                "is set; the loan draw step requires a non-zero interest "
                "rate to activate"
            )

    @classmethod
    def from_yaml(cls, data: dict[str, Any]) -> StudyConfiguration:
        """Parse a validated ``StudyConfiguration`` from raw study YAML.

        Raises
        ------
        ValueError
            For any structurally invalid or unsupported study declaration,
            including any leftover v0.5 ``parameters`` / ``window_years`` /
            ``cohorts.type`` keys, removed ``legacy_mode`` / ``compatibility``
            keys, or ambiguous simultaneous use of ``configurations`` and
            axis-based policy parameters.
        """
        metadata = data.get("metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError("metadata must be a mapping")

        removed_keys = tuple(
            key for key in ("legacy_mode", "compatibility") if key in data
        )
        if removed_keys:
            raise ValueError(
                f"{', '.join(removed_keys)} is no longer supported; configure "
                "FFR behaviour with dataset.projection.ffr.policy"
            )

        projection_config = _parse_dataset_configuration(data)

        if "parameters" in data:
            raise ValueError(
                "parameters is no longer supported; declare values under "
                "allocation_policy.equity_allocation, withdrawal_policy.withdrawal_rate, "
                "and cohorts.horizon_years"
            )

        # Section order fixes which error is reported when several apply.
        cohorts = _parse_cohorts_section(data)
        allocation = _parse_allocation_section(data)
        withdrawal = _parse_withdrawal_section(data)
        expense_ratio = _parse_optional_decimal_scalar(data, "expense_ratio")
        omy = _parse_omy_section(data)
        social_security = _parse_social_security_section(data)
        debt = _parse_debt_section(data)

        return cls(
            name=str(metadata.get("name", "Unnamed Study")),
            description=str(metadata.get("description", "")),
            version=str(metadata.get("version", "")),
            projection_config=projection_config,
            expense_ratio=expense_ratio,
            **vars(cohorts),
            **vars(allocation),
            **vars(withdrawal),
            **vars(omy),
            **vars(social_security),
            **vars(debt),
        )


@dataclass(frozen=True)
class _CohortsSection:
    """Cohort horizons and start-date bounds."""

    horizon_years: tuple[int, ...]
    cohort_horizon_years: int | None
    cohort_start_date: date | None
    cohort_end_date: date | None


def _parse_cohorts_section(data: dict[str, Any]) -> _CohortsSection:
    """Parse and validate the cohorts part of the study YAML."""
    cohorts = data.get("cohorts")
    if not isinstance(cohorts, dict):
        raise ValueError("cohorts must be a mapping")
    if "type" in cohorts:
        raise ValueError(
            "cohorts.type is no longer supported; cohorts are generated as "
            "rolling monthly windows from cohorts.horizon_years"
        )
    if "window_years" in cohorts:
        raise ValueError(
            "cohorts.window_years is no longer supported; declare cohorts.horizon_years"
        )
    horizon_years = _parse_horizon_years(cohorts)

    # Parse optional cohort_horizon_years (for studies like Part 49 that use
    # a fixed cohort set determined by a longer horizon than the simulation)
    cohort_horizon_years = cohorts.get("cohort_horizon_years")

    cohort_start_date = _parse_optional_date(cohorts, "start_date")
    cohort_end_date = _parse_optional_date(cohorts, "end_date")
    if (
        cohort_start_date is not None
        and cohort_end_date is not None
        and cohort_start_date > cohort_end_date
    ):
        raise ValueError(
            "cohorts.start_date must not be after cohorts.end_date "
            f"({cohort_start_date} > {cohort_end_date})"
        )

    return _CohortsSection(
        horizon_years=horizon_years,
        cohort_horizon_years=cohort_horizon_years,
        cohort_start_date=cohort_start_date,
        cohort_end_date=cohort_end_date,
    )


@dataclass(frozen=True)
class _AllocationSection:
    """Allocation policy type and its values."""

    allocation_policy_type: str
    allocation_policy_values: tuple[Decimal, ...]
    allocation_weights: tuple[tuple[str, Decimal], ...] | None
    glidepath_start_values: tuple[Decimal, ...] | None
    glidepath_end_values: tuple[Decimal, ...] | None
    glidepath_slope_values: tuple[Decimal, ...] | None
    glidepath_mode_values: tuple[str, ...] | None
    explicit_configurations: tuple[dict[str, Any], ...] | None


def _validate_explicit_allocation_entry(
    entry: dict[str, Any],
    index: int,
    default_type: str,
) -> None:
    """Validate one explicit policy configuration entry."""
    path = f"allocation_policy.configurations[{index}]"
    raw_type = entry.get("type", default_type)
    if not isinstance(raw_type, str):
        raise ValueError(f"{path}.type must be a string")
    try:
        policy_type = AllocationPolicyType.from_yaml_name(raw_type)
    except ValueError as exc:
        raise ValueError(
            f"{path} has unsupported allocation policy type {raw_type!r}"
        ) from exc
    required = (
        ("start_equity", "end_equity", "slope", "mode")
        if policy_type is AllocationPolicyType.GLIDEPATH
        else ("equity_allocation",)
    )
    missing = [name for name in required if entry.get(name) is None]
    if missing:
        raise ValueError(
            f"{path} is missing required parameter(s) for {raw_type}: "
            + ", ".join(missing)
        )


def _parse_allocation_section(data: dict[str, Any]) -> _AllocationSection:
    """Parse and validate the allocation part of the study YAML."""
    allocation_policy = data.get("allocation_policy")
    if not isinstance(allocation_policy, dict):
        raise ValueError("allocation_policy must be a mapping")
    allocation_policy_type = allocation_policy.get("type")
    if not isinstance(allocation_policy_type, str):
        raise ValueError("allocation_policy.type must be a string")
    allocation_policy_enum = AllocationPolicyType.from_yaml_name(allocation_policy_type)

    allocation_policy_values: tuple[Decimal, ...] = ()
    allocation_weights: tuple[tuple[str, Decimal], ...] | None = None
    glidepath_start_values: tuple[Decimal, ...] | None = None
    glidepath_end_values: tuple[Decimal, ...] | None = None
    glidepath_slope_values: tuple[Decimal, ...] | None = None
    glidepath_mode_values: tuple[str, ...] | None = None
    explicit_configurations: tuple[dict[str, Any], ...] | None = None

    raw_configurations = allocation_policy.get("configurations")
    has_axis_arrays = False

    if allocation_policy_enum is AllocationPolicyType.GLIDEPATH:
        if "allocations" in allocation_policy:
            raise ValueError(
                "allocation_policy.allocations is only supported for "
                "ConstantAllocationPolicy"
            )
        glidepath_start_values = _parse_optional_decimal_array(
            allocation_policy,
            "start_equity",
            field="allocation_policy.start_equity",
        )
        glidepath_end_values = _parse_optional_decimal_array(
            allocation_policy,
            "end_equity",
            field="allocation_policy.end_equity",
        )
        glidepath_slope_values = _parse_optional_decimal_array(
            allocation_policy,
            "slope",
            field="allocation_policy.slope",
        )
        glidepath_mode_values = _parse_optional_string_array(
            allocation_policy, "mode"
        )
        has_axis_arrays = any(
            v is not None
            for v in (
                glidepath_start_values,
                glidepath_end_values,
                glidepath_slope_values,
                glidepath_mode_values,
            )
        )
    else:
        if "allocations" in allocation_policy:
            allocation_weights = _parse_allocation_weights(
                allocation_policy["allocations"]
            )
        allocation_policy_values = _parse_optional_decimal_array(
            allocation_policy,
            "equity_allocation",
            field="allocation_policy.equity_allocation",
        ) or ()
        if allocation_weights is not None and allocation_policy_values:
            raise ValueError(
                "allocation_policy.allocations and allocation_policy."
                "equity_allocation are mutually exclusive"
            )
        has_axis_arrays = (
            bool(allocation_policy.get("equity_allocation"))
            or allocation_weights is not None
        )

    if raw_configurations is not None:
        if has_axis_arrays:
            raise ValueError(
                "allocation_policy.configurations and axis-based policy "
                "parameters are mutually exclusive; use one or the other, "
                "not both"
            )
        if not isinstance(raw_configurations, list) or not raw_configurations:
            raise ValueError(
                "allocation_policy.configurations must be a non-empty list "
                "of parameter dictionaries"
            )
        parsed_configs: list[dict[str, Any]] = []
        for i, entry in enumerate(raw_configurations):
            if not isinstance(entry, dict):
                raise ValueError(
                    f"allocation_policy.configurations[{i}] must be a mapping"
                )
            _validate_explicit_allocation_entry(
                entry, i, allocation_policy_type
            )
            parsed_configs.append(entry)
        explicit_configurations = tuple(parsed_configs)
    elif allocation_policy_enum is AllocationPolicyType.GLIDEPATH:
        if glidepath_start_values is None:
            raise ValueError(
                "allocation_policy.start_equity is required for "
                "GlidepathAllocationPolicy"
            )
        if glidepath_end_values is None:
            raise ValueError(
                "allocation_policy.end_equity is required for "
                "GlidepathAllocationPolicy"
            )
        if glidepath_slope_values is None:
            raise ValueError(
                "allocation_policy.slope is required for "
                "GlidepathAllocationPolicy"
            )
        if glidepath_mode_values is None:
            raise ValueError(
                "allocation_policy.mode is required for "
                "GlidepathAllocationPolicy"
            )

    return _AllocationSection(
        allocation_policy_type=allocation_policy_type,
        allocation_policy_values=allocation_policy_values,
        allocation_weights=allocation_weights,
        glidepath_start_values=glidepath_start_values,
        glidepath_end_values=glidepath_end_values,
        glidepath_slope_values=glidepath_slope_values,
        glidepath_mode_values=glidepath_mode_values,
        explicit_configurations=explicit_configurations,
    )


@dataclass(frozen=True)
class _WithdrawalSection:
    """Withdrawal policy, explicit experiments, and final-value targets."""

    withdrawal_policy_type: str
    withdrawal_policy_values: tuple[Decimal, ...]
    withdrawal_frequency: WithdrawalFrequency
    experiments: tuple[StudyExperiment, ...] | None
    final_value_target_values: tuple[Decimal, ...] | None


def _parse_withdrawal_section(data: dict[str, Any]) -> _WithdrawalSection:
    """Parse and validate the withdrawal part of the study YAML."""
    withdrawal_policy = data.get("withdrawal_policy")
    if not isinstance(withdrawal_policy, dict):
        raise ValueError("withdrawal_policy must be a mapping")
    withdrawal_policy_type = withdrawal_policy.get("type")
    if not isinstance(withdrawal_policy_type, str):
        raise ValueError("withdrawal_policy.type must be a string")
    WithdrawalPolicyType.from_yaml_name(withdrawal_policy_type)
    experiments = _parse_experiments(data)
    if experiments is None:
        withdrawal_policy_values = _parse_decimal_values(
            withdrawal_policy,
            "withdrawal_rate",
            field="withdrawal_policy.withdrawal_rate",
        )
        for index, value in enumerate(withdrawal_policy_values):
            validate_non_negative_decimal(
                value,
                field=f"withdrawal_policy.withdrawal_rate[{index}]",
            )
        final_value_target_values = _parse_optional_decimal_array(
            data, "final_value_target"
        )
    else:
        if "withdrawal_rate" in withdrawal_policy:
            raise ValueError(
                "withdrawal_policy.withdrawal_rate must not be combined with "
                "explicit experiments; declare each rate in experiments"
            )
        if "final_value_target" in data:
            raise ValueError(
                "final_value_target must not be combined with explicit "
                "experiments; declare each target in experiments"
            )
        withdrawal_policy_values = tuple(
            dict.fromkeys(experiment.withdrawal_rate for experiment in experiments)
        )
        final_value_target_values = None
    withdrawal_frequency = _parse_withdrawal_frequency(
        withdrawal_policy.get("frequency", "monthly")
    )

    return _WithdrawalSection(
        withdrawal_policy_type=withdrawal_policy_type,
        withdrawal_policy_values=withdrawal_policy_values,
        withdrawal_frequency=withdrawal_frequency,
        experiments=experiments,
        final_value_target_values=final_value_target_values,
    )


@dataclass(frozen=True)
class _OmySection:
    """One-more-year contribution settings."""

    omy_contribution_amount: Decimal | None
    omy_equity_weight: Decimal | None
    omy_bond_weight: Decimal | None
    omy_original_initial_wealth: Decimal | None
    omy_duration_months: int | None


def _parse_omy_section(data: dict[str, Any]) -> _OmySection:
    """Parse and validate the omy part of the study YAML."""
    omy_data = data.get("omy")
    omy_contribution_amount: Decimal | None = None
    omy_equity_weight: Decimal | None = None
    omy_bond_weight: Decimal | None = None
    omy_original_initial_wealth: Decimal | None = None
    omy_duration_months: int | None = None
    if omy_data is not None:
        if not isinstance(omy_data, dict):
            raise ValueError("omy must be a mapping")
        unknown = set(omy_data) - {
            "contribution_amount",
            "equity_weight",
            "bond_weight",
            "original_initial_wealth",
            "duration_months",
        }
        if unknown:
            raise ValueError(
                "omy has unknown keys: " + ", ".join(sorted(unknown))
            )
        if "duration_months" in omy_data:
            raw_duration = omy_data["duration_months"]
            if (
                isinstance(raw_duration, bool)
                or not isinstance(raw_duration, int)
                or raw_duration <= 0
            ):
                raise ValueError("omy.duration_months must be a positive integer")
            omy_duration_months = raw_duration
        omy_contribution_amount = _parse_optional_decimal_scalar(
            omy_data,
            "contribution_amount",
            field="omy.contribution_amount",
        )
        omy_equity_weight = _parse_optional_decimal_scalar(
            omy_data,
            "equity_weight",
            field="omy.equity_weight",
        )
        omy_bond_weight = _parse_optional_decimal_scalar(
            omy_data,
            "bond_weight",
            field="omy.bond_weight",
        )
        omy_original_initial_wealth = _parse_optional_decimal_scalar(
            omy_data,
            "original_initial_wealth",
            field="omy.original_initial_wealth",
        )
        if all(
            value is None
            for value in (
                omy_contribution_amount,
                omy_equity_weight,
                omy_bond_weight,
                omy_original_initial_wealth,
            )
        ):
            raise ValueError(
                "omy must declare contribution_amount, equity_weight, "
                "bond_weight, and original_initial_wealth"
            )
        if omy_duration_months is None:
            omy_duration_months = 12

    return _OmySection(
        omy_contribution_amount=omy_contribution_amount,
        omy_equity_weight=omy_equity_weight,
        omy_bond_weight=omy_bond_weight,
        omy_original_initial_wealth=omy_original_initial_wealth,
        omy_duration_months=omy_duration_months,
    )


@dataclass(frozen=True)
class _SocialSecuritySection:
    """Social Security external-income settings."""

    social_security_monthly_amount: Decimal | None
    social_security_start_year: int | None


def _parse_social_security_section(
    data: dict[str, Any],
) -> _SocialSecuritySection:
    """Parse and validate the social_security section."""
    raw = data.get("social_security")
    if raw is None:
        return _SocialSecuritySection(
            social_security_monthly_amount=None,
            social_security_start_year=None,
        )
    if not isinstance(raw, dict):
        raise ValueError("social_security must be a mapping")
    unknown = set(raw) - {"monthly_amount", "start_year"}
    if unknown:
        raise ValueError(
            "social_security has unknown keys: " + ", ".join(sorted(unknown))
        )
    if "monthly_amount" not in raw or "start_year" not in raw:
        raise ValueError(
            "social_security.monthly_amount and social_security.start_year "
            "are both required"
        )

    amount = _to_decimal(
        raw["monthly_amount"],
        "social_security.monthly_amount must be a valid decimal number",
    )
    if amount <= 0:
        raise ValueError("social_security.monthly_amount must be positive")

    start_year = raw["start_year"]
    if (
        isinstance(start_year, bool)
        or not isinstance(start_year, int)
        or start_year < 1
    ):
        raise ValueError(
            "social_security.start_year must be an integer at least 1"
        )

    return _SocialSecuritySection(
        social_security_monthly_amount=amount,
        social_security_start_year=start_year,
    )


@dataclass(frozen=True)
class _DebtSection:
    """Leverage (Part 49), timing-leverage (Part 52), and FFR settings."""

    debt_interest_rate: Decimal | None
    debt_interest_rate_values: tuple[Decimal, ...] | None
    debt_interest_rate_is_real: bool
    debt_ltv_limit: Decimal | None
    debt_ltv_enforcement: bool
    debt_loan_draw_rate: Decimal | None
    debt_borrow_pct: Decimal | None
    debt_borrow_pct_values: tuple[Decimal, ...] | None
    debt_drawdown_threshold: Decimal | None
    debt_drawdown_threshold_values: tuple[Decimal, ...] | None
    debt_repays: bool
    debt_on_track: OnTrackRule | None
    ffr_spread: Decimal | None
    ffr_inflation_adjustment: Decimal | None


def _parse_debt_section(data: dict[str, Any]) -> _DebtSection:
    """Parse and validate the debt part of the study YAML."""
    debt_data = data.get("debt")
    debt_interest_rate: Decimal | None = None
    debt_interest_rate_values: tuple[Decimal, ...] | None = None
    debt_interest_rate_is_real: bool = False
    debt_ltv_limit: Decimal | None = None
    debt_ltv_enforcement: bool = True
    debt_loan_draw_rate: Decimal | None = None
    # Part 52 timing-leverage parameters
    debt_borrow_pct: Decimal | None = None
    debt_borrow_pct_values: tuple[Decimal, ...] | None = None
    debt_drawdown_threshold: Decimal | None = None
    debt_drawdown_threshold_values: tuple[Decimal, ...] | None = None
    debt_repays = True
    debt_on_track: OnTrackRule | None = None
    # S6.2 FFR integration parameters
    ffr_spread: Decimal | None = None
    ffr_inflation_adjustment: Decimal | None = None
    if debt_data is not None:
        if not isinstance(debt_data, dict):
            raise ValueError("debt must be a mapping")
        (
            debt_interest_rate,
            debt_interest_rate_values,
        ) = _parse_debt_scalar_or_values(
            debt_data,
            "interest_rate",
            list_validator=validate_non_negative_decimal,
        )
        debt_ltv_limit = _parse_optional_decimal_scalar(
            debt_data,
            "ltv_limit",
            field="debt.ltv_limit",
        )
        debt_ltv_enforcement = debt_data.get("ltv_enforcement", True)
        if not isinstance(debt_ltv_enforcement, bool):
            raise ValueError("debt.ltv_enforcement must be a boolean")
        debt_loan_draw_rate = _parse_optional_decimal_scalar(
            debt_data,
            "loan_draw_rate",
            field="debt.loan_draw_rate",
        )
        debt_interest_rate_is_real = debt_data.get("interest_rate_is_real", False)
        if not isinstance(debt_interest_rate_is_real, bool):
            raise ValueError("debt.interest_rate_is_real must be a boolean")
        (
            debt_borrow_pct,
            debt_borrow_pct_values,
        ) = _parse_debt_scalar_or_values(
            debt_data,
            "borrow_pct",
            list_validator=validate_borrow_pct,
            scalar_validator=validate_borrow_pct,
        )
        (
            debt_drawdown_threshold,
            debt_drawdown_threshold_values,
        ) = _parse_debt_scalar_or_values(
            debt_data,
            "drawdown_threshold",
            list_validator=validate_unit_interval_decimal,
        )
        debt_repays = debt_data.get("repays", True)
        if not isinstance(debt_repays, bool):
            raise ValueError("debt.repays must be a boolean")
        raw_on_track = debt_data.get("on_track")
        if raw_on_track is not None:
            if not isinstance(raw_on_track, dict):
                raise ValueError("debt.on_track must be a mapping")
            unknown = set(raw_on_track) - {"portfolio_return", "loan_rate", "final_value_target"}
            if unknown:
                raise ValueError("Unknown debt.on_track keys: " + ", ".join(sorted(unknown)))
            values = {
                key: _to_decimal(value, f"debt.on_track.{key} must be a valid decimal number")
                for key, value in raw_on_track.items()
            }
            debt_on_track = OnTrackRule(**values)
            if debt_drawdown_threshold is not None or debt_drawdown_threshold_values is not None:
                raise ValueError("debt.on_track cannot be combined with debt.drawdown_threshold")

        # Parse S6.2 FFR integration parameters
        raw_ffr = debt_data.get("ffr")
        if isinstance(raw_ffr, dict):
            raw_spread = raw_ffr.get("spread")
            if raw_spread is not None:
                ffr_spread = _to_decimal(
                    raw_spread, "debt.ffr.spread must be a valid decimal number"
                )
            raw_inflation = raw_ffr.get("inflation_adjustment")
            if raw_inflation is not None:
                ffr_inflation_adjustment = _to_decimal(
                    raw_inflation,
                    "debt.ffr.inflation_adjustment must be a valid decimal number",
                )

    return _DebtSection(
        debt_interest_rate=debt_interest_rate,
        debt_interest_rate_values=debt_interest_rate_values,
        debt_interest_rate_is_real=debt_interest_rate_is_real,
        debt_ltv_limit=debt_ltv_limit,
        debt_ltv_enforcement=debt_ltv_enforcement,
        debt_loan_draw_rate=debt_loan_draw_rate,
        debt_borrow_pct=debt_borrow_pct,
        debt_borrow_pct_values=debt_borrow_pct_values,
        debt_drawdown_threshold=debt_drawdown_threshold,
        debt_drawdown_threshold_values=debt_drawdown_threshold_values,
        debt_repays=debt_repays,
        debt_on_track=debt_on_track,
        ffr_spread=ffr_spread,
        ffr_inflation_adjustment=ffr_inflation_adjustment,
    )


def _parse_horizon_years(cohorts: dict[str, Any]) -> tuple[int, ...]:
    """Read the horizon array. ``StudyConfiguration`` checks its values."""
    raw_values = cohorts.get("horizon_years")
    if not isinstance(raw_values, list):
        raise ValueError(
            "cohorts.horizon_years must be a non-empty list of positive integers"
        )
    return tuple(raw_values)


def _build_unified_parameter_configs(
    config: StudyConfiguration,
) -> tuple[ParameterConfiguration, ...]:
    """Build the study's parameter configurations.

    Two modes are supported:

    **Mode A — Cartesian product (default):**
    For CONSTANT allocation: Cartesian product of
    ``equity_allocation`` x ``withdrawal_rate`` x ``horizon_years``.
    For GLIDEPATH allocation: Cartesian product of
    ``glidepath_start`` x ``glidepath_end`` x ``glidepath_slope`` x
    ``glidepath_mode`` x ``withdrawal_rate`` x ``horizon_years``.

    **Mode B — Explicit configurations:**
    When ``config.explicit_configurations`` is set, each dict is converted
    to a base ``ParameterConfiguration`` and crossed with the
    ``withdrawal_rate`` and ``horizon_years`` axes.  The ``final_value_target``
    axis is also crossed when present.
    """
    if config.experiments is not None:
        return _build_configs_from_experiments(config)
    if config.explicit_configurations is not None:
        return _build_configs_from_explicit(config)

    # Keep one-element axes: the sweep engine uses them to retain the
    # parameter in each configuration even when it has one value.
    return ParameterSweepEngine.cartesian_product(
        [
            ParameterAxis(name=name, values=tuple(convert(value) for value in values))
            for name, values, convert in _declared_axes(config)
        ]
    )


def count_configurations(config: StudyConfiguration) -> int:
    """Count the parameter configurations of a study without building any of them.

    It only multiplies the lengths of the declared arrays, so it is safe for a study of any size.
    An empty array gives 0, although such a study cannot be opened.
    """
    if config.experiments is not None:
        allocations = (
            len(config.allocation_policy_values) if config.allocation_weights is None else 1
        )
        return len(config.experiments) * allocations * len(config.horizon_years)
    if config.explicit_configurations is not None:
        targets = config.final_value_target_values
        return (
            len(config.explicit_configurations)
            * len(config.withdrawal_policy_values)
            * len(config.horizon_years)
            * (1 if targets is None else len(targets))
        )
    return math.prod(len(values) for _, values, _ in _declared_axes(config))


def _declared_axes(
    config: StudyConfiguration,
) -> list[tuple[str, tuple[Any, ...], Callable[[Any], Any]]]:
    """Return the name, the declared values, and the conversion of each axis of Mode A."""
    axes: list[tuple[str, tuple[Any, ...], Callable[[Any], Any]]] = []

    def add_axis(name: str, values: tuple[Any, ...] | None, convert: Callable[[Any], Any]) -> None:
        if values is not None:
            axes.append((name, values, convert))

    if config.allocation_policy_type == "GlidepathAllocationPolicy":
        add_axis("glidepath_start", config.glidepath_start_values or (), float)
        add_axis("glidepath_end", config.glidepath_end_values or (), float)
        add_axis("glidepath_slope", config.glidepath_slope_values or (), float)
        add_axis("glidepath_mode", config.glidepath_mode_values or (), str)
    elif config.allocation_weights is None:
        add_axis("equity_allocation", config.allocation_policy_values, float)
    # Explicit allocations are fixed policy data, not a scalar sweep axis.
    add_axis("withdrawal_rate", config.withdrawal_policy_values, float)
    add_axis("horizon_years", config.horizon_years, int)
    add_axis("final_value_target", config.final_value_target_values, float)

    interest_values = config.debt_interest_rate_values
    if interest_values is None and config.debt_interest_rate is not None:
        interest_values = (config.debt_interest_rate,)
    add_axis("interest_rate", interest_values, float)

    borrow_values = config.debt_borrow_pct_values
    if borrow_values is None and config.debt_borrow_pct is not None:
        borrow_values = (config.debt_borrow_pct,)
    add_axis("borrow_pct", borrow_values, float)

    threshold_values = config.debt_drawdown_threshold_values
    if threshold_values is None and config.debt_drawdown_threshold is not None:
        threshold_values = (config.debt_drawdown_threshold,)
    add_axis("drawdown_threshold", threshold_values, float)

    add_axis(
        "debt_interest_rate_is_real",
        (config.debt_interest_rate_is_real,),
        bool,
    )
    if config.debt_ltv_limit is not None:
        add_axis("ltv_limit", (config.debt_ltv_limit,), float)
    add_axis("ltv_enforcement", (config.debt_ltv_enforcement,), bool)
    if config.debt_loan_draw_rate is not None:
        add_axis("loan_draw_rate", (config.debt_loan_draw_rate,), float)

    return axes


def _build_configs_from_explicit(
    config: StudyConfiguration,
) -> tuple[ParameterConfiguration, ...]:
    """Build parameter configurations from explicit policy configuration dicts.

    Each dict in ``config.explicit_configurations`` becomes the policy-specific
    portion of a base ``ParameterConfiguration``.  The base is then crossed
    with the ``withdrawal_rate``, ``horizon_years``, and optional
    ``final_value_target`` axes.
    """
    assert config.explicit_configurations is not None

    withdrawal_axis = ParameterAxis(
        name="withdrawal_rate",
        values=tuple(float(v) for v in config.withdrawal_policy_values),
    )
    horizon_axis = ParameterAxis(
        name="horizon_years",
        values=tuple(int(v) for v in config.horizon_years),
    )
    shared_axes = [withdrawal_axis, horizon_axis]
    if config.final_value_target_values is not None:
        shared_axes.append(
            ParameterAxis(
                name="final_value_target",
                values=tuple(float(v) for v in config.final_value_target_values),
            )
        )

    base_configs = []
    _SCALAR_TYPES = (bool, int, float, str)
    for i, entry in enumerate(config.explicit_configurations):
        values: dict[str, Any] = {}
        for key, raw_value in entry.items():
            if isinstance(raw_value, _SCALAR_TYPES):
                values[key] = raw_value
            elif isinstance(raw_value, Decimal):
                values[key] = float(raw_value)
            else:
                raise ValueError(
                    f"explicit_configurations[{i}].{key}: unsupported type "
                    f"{type(raw_value).__name__}"
                )
        if not values:
            raise ValueError(
                f"explicit_configurations[{i}] must contain at least one parameter"
            )
        base_configs.append(ParameterConfiguration(values))

    result: list[ParameterConfiguration] = []
    for base in base_configs:
        for combination in ParameterSweepEngine.cartesian_product(shared_axes):
            merged = dict(base.values)
            merged.update(combination.values)
            result.append(ParameterConfiguration(merged))
    return tuple(result)


def _build_configs_from_experiments(
    config: StudyConfiguration,
) -> tuple[ParameterConfiguration, ...]:
    """Build parameter configurations from explicit experiment pairs.

    Each experiment contributes one withdrawal-rate/final-value-target pair.
    Only the allocation and horizon axes are expanded within an experiment;
    rates and targets are never crossed with one another.
    """
    assert config.experiments is not None
    equity_values: tuple[Decimal | None, ...]
    if config.allocation_weights is None:
        equity_values = tuple(config.allocation_policy_values)
    else:
        equity_values = (None,)

    configs: list[ParameterConfiguration] = []
    for experiment in config.experiments:
        for equity in equity_values:
            for horizon_years in config.horizon_years:
                values: dict[str, Any] = {
                    "experiment_id": experiment.id,
                    "withdrawal_rate": float(experiment.withdrawal_rate),
                    "final_value_target": float(experiment.final_value_target),
                    "horizon_years": horizon_years,
                }
                if equity is not None:
                    values["equity_allocation"] = float(equity)
                configs.append(ParameterConfiguration(values))
    return tuple(configs)


def _longest_horizon_years(config: StudyConfiguration) -> int:
    """The longest declared horizon — makes every cohort feasible for every unit."""
    return max(config.horizon_years)


def _make_horizon_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], int]:
    """Per-configuration horizon: the ``horizon_years`` value in observations.

    The ERN cash-flow timeline needs one observation for the pre-retirement
    month-end (``d_{c-1}``, where the initial withdrawal is priced) plus one
    per retirement month, i.e. ``horizon_years * 12 + 1`` observations for a
    ``horizon_years``-year retirement.
    """

    def resolve(param_config: ParameterConfiguration) -> int:
        return int(param_config.get("horizon_years")) * 12 + 1

    return resolve


def _resolve_allocation_policy(
    config: StudyConfiguration,
    values: Mapping[str, Any],
    *,
    cache: dict[tuple[Any, ...], AllocationPolicy] | None = None,
) -> AllocationPolicy:
    """Resolve one allocation policy from parameter values and its type."""
    policy_type = str(values.get("type", config.allocation_policy_type))
    policy_enum = AllocationPolicyType.from_yaml_name(policy_type)
    policy: AllocationPolicy
    cache_key: tuple[Any, ...]
    if policy_enum is AllocationPolicyType.GLIDEPATH:
        raw_start = values.get("start_equity", values.get("glidepath_start"))
        raw_end = values.get("end_equity", values.get("glidepath_end"))
        raw_slope = values.get("slope", values.get("glidepath_slope"))
        raw_mode = values.get("mode", values.get("glidepath_mode"))
        missing = [
            name
            for name, raw in (
                ("start_equity", raw_start),
                ("end_equity", raw_end),
                ("slope", raw_slope),
                ("mode", raw_mode),
            )
            if raw is None
        ]
        if missing:
            raise ValueError(
                f"Missing required parameter(s) for {policy_type}: "
                + ", ".join(missing)
            )
        start = Decimal(str(raw_start))
        end = Decimal(str(raw_end))
        slope = Decimal(str(raw_slope))
        mode = str(raw_mode)
        cache_key = (policy_type, start, end, slope, mode)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        policy = build_glidepath_allocation_policy(start, end, slope, mode)
    elif (
        config.explicit_configurations is None
        and config.allocation_weights is not None
    ):
        weights = config.allocation_weights
        cache_key = (policy_type, weights)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        policy = build_allocation_policy(
            policy_type, allocations=dict(weights)
        )
    else:
        raw_weight = values.get("equity_allocation")
        if raw_weight is None:
            raise ValueError(
                f"Missing required parameter(s) for {policy_type}: "
                "equity_allocation"
            )
        weight = Decimal(str(raw_weight))
        cache_key = (policy_type, weight)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        policy = build_allocation_policy(policy_type, weight)
    if cache is not None:
        cache[cache_key] = policy
    return policy


def _make_policy_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], tuple[AllocationPolicy, WithdrawalPolicy]]:
    """Per-configuration policies from the study's declared value arrays.

    Policies are pure functions of their parameters, so one instance is
    shared per distinct parameter set (nothing mutates a policy after
    construction), keeping plan building memory-bounded.
    """
    _alloc_cache: dict[tuple[Any, ...], AllocationPolicy] = {}
    _withdraw_by_params: dict[tuple[Any, ...], WithdrawalPolicy] = {}

    def resolve(
        param_config: ParameterConfiguration,
    ) -> tuple[AllocationPolicy, WithdrawalPolicy]:
        resolved_alloc = _resolve_allocation_policy(
            config, param_config.values, cache=_alloc_cache
        )
        rate = Decimal(str(param_config.get("withdrawal_rate")))
        # Read leverage parameters from the parameter configuration (axis values)
        # with fallback to the scalar study-level configuration.  The cache key
        # includes all three to prevent distinct leverage configurations from
        # sharing a policy instance.
        borrow_pct_raw = param_config.values.get("borrow_pct")
        borrow_pct = (
            Decimal(str(borrow_pct_raw))
            if borrow_pct_raw is not None
            else config.debt_borrow_pct
        )
        threshold_raw = param_config.values.get("drawdown_threshold")
        drawdown_threshold = (
            Decimal(str(threshold_raw))
            if threshold_raw is not None
            else config.debt_drawdown_threshold
        )
        cache_key = (
            rate,
            borrow_pct or Decimal("0"),
            drawdown_threshold or Decimal("0"),
            config.debt_repays,
            config.debt_on_track,
        )
        resolved_withd = _withdraw_by_params.get(cache_key)
        if resolved_withd is None:
            resolved_withd = build_withdrawal_policy(
                config.withdrawal_policy_type,
                rate,
                borrow_pct=borrow_pct,
                drawdown_threshold=drawdown_threshold,
                frequency=config.withdrawal_frequency,
                repays=config.debt_repays,
                on_track=config.debt_on_track,
            )
            _withdraw_by_params[cache_key] = resolved_withd
        return resolved_alloc, resolved_withd

    return resolve


def _make_target_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], Decimal | None]:
    """Per-configuration final-value target from the study's declared value array.

    Returns ``None`` when no ``final_value_target`` axis is declared.
    """
    if config.final_value_target_values is None and config.experiments is None:
        return lambda param_config: None

    def resolve(param_config: ParameterConfiguration) -> Decimal | None:
        raw = param_config.get("final_value_target")
        if raw is None:
            return None
        return Decimal(str(raw))

    return resolve


def _make_interest_rate_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], Decimal | None]:
    """Per-configuration interest rate resolver.

    Returns ``None`` when leverage is not configured, making debt steps no-ops.
    When the ``interest_rate`` axis exists in the parameter configuration, the
    value is extracted from it.  Otherwise falls back to the scalar
    ``debt_interest_rate``.
    """

    def resolve(param_config: ParameterConfiguration) -> Decimal | None:
        try:
            raw = param_config.get("interest_rate")
        except KeyError:
            raw = None
        if raw is not None:
            return Decimal(str(raw))
        return config.debt_interest_rate

    return resolve


def _representative_policies(
    config: StudyConfiguration,
) -> tuple[AllocationPolicy, WithdrawalPolicy]:
    """Policies built from the first declared value of each array.

    These are the experiment-definition policy snapshot used for persistence;
    per-unit policies always come from each unit's parameter configuration.
    """
    alloc_values: Mapping[str, Any]
    if config.explicit_configurations is not None:
        alloc_values = config.explicit_configurations[0]
    elif config.allocation_policy_type == "GlidepathAllocationPolicy":
        assert config.glidepath_start_values is not None
        assert config.glidepath_end_values is not None
        assert config.glidepath_slope_values is not None
        assert config.glidepath_mode_values is not None
        alloc_values = {
            "start_equity": config.glidepath_start_values[0],
            "end_equity": config.glidepath_end_values[0],
            "slope": config.glidepath_slope_values[0],
            "mode": config.glidepath_mode_values[0],
        }
    elif config.allocation_weights is not None:
        alloc_values = {}
    else:
        alloc_values = {"equity_allocation": config.allocation_policy_values[0]}
    return (
        _resolve_allocation_policy(config, alloc_values),
        build_withdrawal_policy(
            config.withdrawal_policy_type,
            config.withdrawal_policy_values[0],
            borrow_pct=config.debt_borrow_pct,
            drawdown_threshold=config.debt_drawdown_threshold,
            frequency=config.withdrawal_frequency,
            repays=config.debt_repays,
            on_track=config.debt_on_track,
        ),
    )


@dataclass(frozen=True)
class BuiltStudy:
    """A fully built study: its plan plus the components behind it."""

    plan: ResearchPlan
    experiment_definition: ExperimentDefinition
    cohorts: tuple[CohortSpecification, ...]
    param_configs: tuple[ParameterConfiguration, ...]
    dataset_metadata: PreparedDatasetMetadata | None = None
    definition: StudyDefinition | None = None

    @property
    def provenance(self) -> StudyProvenance | None:
        """Return reproducibility identity when definition and source metadata exist."""
        if self.definition is None or self.dataset_metadata is None:
            return None
        return study_provenance(self.definition, self.dataset_metadata)


@dataclass(frozen=True)
class StudyInputs:
    """Data loaded for a study, before choosing or materializing cohorts.

    ``ffr`` holds what :func:`_prepare_ffr_rates` returns, or ``None`` when the
    study does not use the federal funds rate.
    """

    dataset: Dataset
    metadata: PreparedDatasetMetadata | None
    ffr: tuple[tuple[tuple[date, Decimal], ...], bool, Decimal | None] | None


def study_provenance(
    definition: StudyDefinition,
    metadata: PreparedDatasetMetadata,
) -> StudyProvenance:
    """Return the identity of a study definition, its source files, and Core."""
    source_hashes = sorted(metadata.source_sha256, key=lambda pair: pair[0])
    data_json = json.dumps(source_hashes, separators=(",", ":"), allow_nan=False)
    from fbf.core import __version__
    from fbf.core.study.definition import StudyProvenance

    return StudyProvenance(
        definition_hash=definition.definition_hash,
        data_hash=hashlib.sha256(data_json.encode("utf-8")).hexdigest(),
        core_version=__version__,
    )


def _validate_omy_settings(config: StudyConfiguration) -> None:
    """Reject settings that OMY studies do not support."""
    if len(config.horizon_years) != 1:
        raise ValueError("OMY studies require exactly one horizon_years value")
    if config.cohort_horizon_years is not None:
        raise ValueError("OMY studies do not support cohort_horizon_years")
    debt_and_ffr_fields = (
        ("debt_interest_rate", "debt.interest_rate"),
        ("debt_interest_rate_values", "debt.interest_rate"),
        ("debt_ltv_limit", "debt.ltv_limit"),
        ("debt_loan_draw_rate", "debt.loan_draw_rate"),
        ("debt_borrow_pct", "debt.borrow_pct"),
        ("debt_borrow_pct_values", "debt.borrow_pct"),
        ("debt_drawdown_threshold", "debt.drawdown_threshold"),
        ("debt_drawdown_threshold_values", "debt.drawdown_threshold"),
        ("debt_on_track", "debt.on_track"),
        ("ffr_spread", "ffr_spread"),
        ("ffr_inflation_adjustment", "ffr_inflation_adjustment"),
    )
    unsupported = [
        label
        for name, label in debt_and_ffr_fields
        if getattr(config, name) is not None
    ]
    if config.debt_interest_rate_is_real:
        unsupported.append("debt.interest_rate_is_real")
    if not config.debt_repays:
        unsupported.append("debt.repays")
    if config.debt_ltv_enforcement is not True:
        unsupported.append("debt.ltv_enforcement")
    if unsupported:
        raise ValueError(
            "OMY studies do not support: " + ", ".join(sorted(set(unsupported)))
        )


def _coverage_months(config: StudyConfiguration) -> int:
    """Months of data that the study needs after the start of its last cohort."""
    if config.omy_contribution_amount is not None:
        return config.horizon_years[0] * 12 + (config.omy_duration_months or 12)
    return max(_longest_horizon_years(config), config.cohort_horizon_years or 0) * 12


def _load_study_inputs(
    config: StudyConfiguration,
    data_dir: str,
    dataset: Dataset | None,
    coverage_months: int,
) -> StudyInputs:
    """Load the dataset, unless the caller gives one, and the FFR series."""
    metadata: PreparedDatasetMetadata | None = None
    if dataset is None:
        prepared = prepare_ern_dataset(
            Path(data_dir),
            config=config.projection_config,
            required_through=(
                add_months(config.cohort_end_date, coverage_months)
                if config.cohort_end_date is not None
                else None
            ),
        )
        dataset = prepared.dataset
        metadata = prepared.metadata
    if config.ffr_spread is None:
        return StudyInputs(dataset=dataset, metadata=metadata, ffr=None)

    projection = config.projection_config
    if metadata is not None:
        cutoff: date | None = metadata.historical_data_cutoff
    else:
        cutoff = projection.historical_data_cutoff if projection is not None else None
    if cutoff is None:
        raise ValueError(
            "FFR historical cutoff is required when using an injected "
            "dataset without prepared metadata; set "
            "dataset.historical_data_cutoff"
        )
    # ERN lag convention (S6.2): month T uses the rate of month T-1.  ERN's splice
    # never rejects a cohort for lack of rates; the forward fill in
    # build_interest_rate_schedule handles periods after the end of the FFR data.
    ffr = _prepare_ffr_rates(
        load_ffr_rates(data_dir),
        cutoff=cutoff,
        policy=projection.ffr if projection is not None else FfrFuturePolicy(),
    )
    return StudyInputs(dataset=dataset, metadata=metadata, ffr=ffr)


def load_study_inputs(config: StudyConfiguration, data_dir: str) -> StudyInputs:
    """Load everything that a study reads from its data directory."""
    if config.omy_contribution_amount is not None:
        _validate_omy_settings(config)
    return _load_study_inputs(config, data_dir, None, _coverage_months(config))


def _cohort_horizon_months(config: StudyConfiguration) -> int:
    """Horizon that decides the cohorts: ``cohort_horizon_years``, or the longest one.

    ERN uses one fixed set of cohorts, that of the longest horizon (60 years), in
    every study for comparability, even when the simulated horizons are shorter.
    """
    years = config.cohort_horizon_years
    return (years if years is not None else _longest_horizon_years(config)) * 12 + 1


def select_study_cohorts(
    config: StudyConfiguration,
    dataset: Dataset,
) -> tuple[CohortSpecification, ...]:
    """Return every cohort of the study, in chronological order."""
    if config.omy_contribution_amount is not None:
        return _select_omy_cohorts(config, dataset, config.omy_duration_months or 12)

    horizon_months = _cohort_horizon_months(config)
    cohorts = build_cohort_specs(
        dataset,
        horizon_months,
        start_date=config.cohort_start_date,
        end_date=config.cohort_end_date,
    )
    if not cohorts:
        raise ValueError(
            f"Dataset is too small for a "
            f"{config.cohort_horizon_years or _longest_horizon_years(config)}-year "
            f"({horizon_months}-observation) horizon"
        )
    return cohorts


def _select_omy_cohorts(
    config: StudyConfiguration,
    dataset: Dataset,
    omy_duration_months: int,
) -> tuple[CohortSpecification, ...]:
    timeline = resolve_omy_timeline(
        horizon_years=config.horizon_years[0],
        omy_months=omy_duration_months,
    )
    cohorts = build_cohort_specs(
        dataset,
        timeline.total_snapshots,
        start_date=config.cohort_start_date,
        end_date=config.cohort_end_date,
    )
    if not cohorts:
        raise ValueError(
            f"Dataset is too small for {config.horizon_years[0]}-year OMY horizon"
        )
    return cohorts


def require_full_horizon(
    config: StudyConfiguration,
    dataset: Dataset,
    cohorts: tuple[CohortSpecification, ...],
) -> None:
    """Require data for the longest horizon of the last cohort.

    The cohorts of an OMY study always have it, because it has a single horizon.
    """
    if config.omy_contribution_amount is not None:
        return
    horizon_months = _longest_horizon_years(config) * 12
    required_last_date = add_months(cohorts[-1].start_date, horizon_months)
    if required_last_date > dataset.end_date:
        raise ValueError(
            "Prepared dataset does not cover the full requested horizon: "
            f"last cohort={cohorts[-1].start_date.isoformat()}, "
            f"horizon={horizon_months} months, "
            f"required_through={required_last_date.isoformat()}, "
            f"dataset_end={dataset.end_date.isoformat()}"
        )


def _build_standard_cohort_plan(
    config: StudyConfiguration,
    initial_wealth: Money,
    inputs: StudyInputs,
    cohorts: tuple[CohortSpecification, ...],
    *,
    param_configs: tuple[ParameterConfiguration, ...] | None = None,
) -> BuiltStudy:
    dataset = inputs.dataset
    ffr_rates, ffr_forward_fill, ffr_forward_rate = inputs.ffr or (None, True, None)
    if param_configs is None:
        param_configs = _build_unified_parameter_configs(config)
    representative_allocation, representative_withdrawal = _representative_policies(config)

    external_cash_flow_schedule_resolver = None
    if (
        config.social_security_monthly_amount is not None
        and config.social_security_start_year is not None
    ):
        from fbf.core.study.internal.social_security import (
            build_social_security_schedule,
        )

        schedule_amount = Money(
            config.social_security_monthly_amount, initial_wealth.currency
        )
        social_security_start_year = config.social_security_start_year

        def external_cash_flow_schedule_resolver(
            horizon_months: int,
        ) -> ExternalCashFlowSchedule:
            return build_social_security_schedule(
                total_horizon_months=horizon_months - 1,
                omy_months=0,
                start_year=social_security_start_year,
                monthly_amount=schedule_amount,
            )

    experiment_def = ExperimentDefinition(
        name=config.name,
        description=config.description or config.name,
        dataset=dataset,
        horizon_months=_cohort_horizon_months(config),
        initial_wealth=initial_wealth,
        cohorts=cohorts,
        allocation_policies=(representative_allocation,),
        withdrawal_policies=(representative_withdrawal,),
    )
    plan = materialize_research_plan(
        experiment_def=experiment_def,
        canonical_trajectory=dataset,
        cohorts=cohorts,
        param_configs=param_configs,
        horizon_resolver=_make_horizon_resolver(config),
        policy_resolver=_make_policy_resolver(config),
        target_resolver=_make_target_resolver(config),
        interest_rate_resolver=_make_interest_rate_resolver(config),
        ffr_rates=ffr_rates,
        ffr_spread=config.ffr_spread,
        ffr_inflation_adjustment=config.ffr_inflation_adjustment,
        ffr_forward_fill=ffr_forward_fill,
        ffr_forward_rate=ffr_forward_rate,
        ltv_limit=config.debt_ltv_limit,
        ltv_enforcement=config.debt_ltv_enforcement,
        loan_draw_rate=config.debt_loan_draw_rate,
        expense_ratio=config.expense_ratio,
        debt_interest_rate_is_real=config.debt_interest_rate_is_real,
        external_cash_flow_schedule_resolver=external_cash_flow_schedule_resolver,
    )
    return BuiltStudy(
        plan=plan,
        experiment_definition=experiment_def,
        cohorts=cohorts,
        param_configs=param_configs,
        dataset_metadata=inputs.metadata,
    )


def _materialize_cohort_plan(
    config: StudyConfiguration,
    initial_wealth: Money,
    inputs: StudyInputs,
    cohorts: tuple[CohortSpecification, ...],
    *,
    param_configs: tuple[ParameterConfiguration, ...] | None = None,
) -> BuiltStudy:
    if config.omy_contribution_amount is None:
        return _build_standard_cohort_plan(
            config, initial_wealth, inputs, cohorts, param_configs=param_configs
        )
    assert config.omy_equity_weight is not None
    assert config.omy_bond_weight is not None
    assert config.omy_original_initial_wealth is not None
    currency = initial_wealth.currency
    original_wealth = Money(config.omy_original_initial_wealth, currency)
    omy_config = OmyStudyConfiguration(
        base_config=config,
        contribution_amount=Money(config.omy_contribution_amount, currency),
        equity_weight=config.omy_equity_weight,
        bond_weight=config.omy_bond_weight,
        original_initial_wealth=original_wealth,
        fv_target_fraction=(
            config.final_value_target_values[0]
            if config.final_value_target_values
            else Decimal("0")
        ),
        withdrawal_base=original_wealth,
        omy_duration_months=config.omy_duration_months or 12,
    )
    return _build_omy_cohort_plan(
        omy_config, inputs, cohorts, param_configs=param_configs
    )


def build_cohort_plan(
    definition: StudyDefinition,
    inputs: StudyInputs,
    cohorts: tuple[CohortSpecification, ...],
    *,
    param_configs: tuple[ParameterConfiguration, ...] | None = None,
) -> BuiltStudy:
    """Materialize only the given cohorts of a study, without reading any file.

    ``param_configs`` restricts the plan to the given parameter configurations
    instead of building all of the study's configurations. The default keeps
    every configuration. The result has no ``definition``, because part of a
    study is not the study.
    """
    return _materialize_cohort_plan(
        definition.config,
        definition.initial_wealth,
        inputs,
        cohorts,
        param_configs=param_configs,
    )


def build_study_plan(
    config: StudyConfiguration,
    data_dir: str,
    initial_wealth: Money,
    *,
    dataset: Dataset | None = None,
    cohort_filter: Callable[[CohortSpecification], bool] | None = None,
) -> BuiltStudy:
    """Build the single unified ResearchPlan for a normalized study.

    Every unit is sliced from the single canonical ``dataset``; per-unit
    horizons and policies come from the study's declared value arrays.  This
    is the only plan construction path for every CLI consumer.

    When ``dataset`` is supplied, it is used directly instead of loading CSV
    data from ``data_dir``.  ``data_dir`` is still required for auxiliary
    series (for example FFR) when the configuration requests them.

    ``cohort_filter`` optionally narrows the horizon-feasible cohort universe
    before the experiment and plan are materialized.  It is applied by the
    caller; the default ``None`` preserves the full generated universe.

    A study with an ``omy`` section is an OMY study and delegates to
    :func:`build_omy_study_plan`.  Its contribution and original
    wealth use the currency of ``initial_wealth``, and the study's
    ``omy.original_initial_wealth`` replaces ``initial_wealth`` as the
    original wealth.
    """
    definition = None
    if dataset is None and cohort_filter is None:
        from fbf.core.study.definition import StudyDefinition

        definition = StudyDefinition(
            config=config,
            initial_wealth=initial_wealth,
        )
    if config.omy_contribution_amount is not None:
        _validate_omy_settings(config)
    inputs = _load_study_inputs(
        config, data_dir, dataset, _coverage_months(config)
    )
    cohorts = select_study_cohorts(config, inputs.dataset)
    if cohort_filter is not None:
        cohorts = tuple(cohort for cohort in cohorts if cohort_filter(cohort))
        if not cohorts:
            raise ValueError("cohort_filter excluded all horizon-feasible cohorts")
    require_full_horizon(config, inputs.dataset, cohorts)
    built = _materialize_cohort_plan(config, initial_wealth, inputs, cohorts)
    return replace(built, definition=definition)

# ---------------------------------------------------------------------------
# Part 42 OMY study-plan builder
#
# Builds a research plan with accumulation pre-processing. For N cohorts
# × M SWR rates: N accumulation executions (once per cohort), N×M retirement
# executions.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OmyStudyConfiguration:
    """Configuration for a Part 42 OMY study.

    Parameters
    ----------
    base_config :
        The base study configuration (dataset, withdrawal, horizon, etc.).
    contribution_amount :
        Monthly contribution amount (constant real).
    equity_weight :
        Target equity allocation weight for accumulation.
    bond_weight :
        Target bond allocation weight for accumulation.
    original_initial_wealth :
        The pre-accumulation initial wealth ($2M for Part 42).
    fv_target_fraction :
        Final-value target as a fraction of original_initial_wealth.
    omy_duration_months :
        Number of accumulation months consumed from the fixed total horizon.
    withdrawal_base :
        Optional explicit fixed-real withdrawal base. When None, each execution
        family preserves its existing default; generic OMY studies are not
        implicitly changed.
    """

    base_config: StudyConfiguration
    contribution_amount: Money
    equity_weight: Decimal
    bond_weight: Decimal
    original_initial_wealth: Money
    fv_target_fraction: Decimal
    omy_duration_months: int = 12
    withdrawal_base: Money | None = None

    def __post_init__(self) -> None:
        if self.omy_duration_months < 1:
            raise ValueError("OmyStudyConfiguration.omy_duration_months must be positive")
        if self.withdrawal_base is not None:
            if not isinstance(self.withdrawal_base, Money):
                raise TypeError(
                    "OmyStudyConfiguration.withdrawal_base must be a Money instance or None"
                )
            if self.withdrawal_base.amount <= 0:
                raise ValueError(
                    "OmyStudyConfiguration.withdrawal_base must be positive"
                )
            if self.withdrawal_base.currency != self.original_initial_wealth.currency:
                raise ValueError(
                    "OmyStudyConfiguration.withdrawal_base currency must match "
                    "original_initial_wealth"
                )


def build_omy_study_plan(
    config: OmyStudyConfiguration,
    data_dir: str,
    *,
    dataset: Dataset | None = None,
    cohort_filter: Callable[[CohortSpecification], bool] | None = None,
) -> BuiltStudy:
    """Build a research plan with accumulation pre-processing.

    For each cohort:
      1. Run the OMY accumulation phase once, cached per cohort.
      2. Generate retirement units with the accumulated portfolio.

    The total horizon is fixed: accumulation consumes the first
    ``omy_duration_months`` months and retirement contains the remaining
    months. The accumulation result is cached by cohort start date.

    ``dataset`` and ``cohort_filter`` have the same meaning as in
    :func:`build_study_plan`. The expense ratio is charged
    in the accumulation and in retirement.  OMY studies support one horizon, no
    separate cohort horizon, and no debt or FFR settings; those raise
    ``ValueError``.
    """
    base_config = config.base_config
    _validate_omy_settings(base_config)
    inputs = _load_study_inputs(
        base_config,
        data_dir,
        dataset,
        base_config.horizon_years[0] * 12 + config.omy_duration_months,
    )
    cohorts = _select_omy_cohorts(
        base_config, inputs.dataset, config.omy_duration_months
    )
    if cohort_filter is not None:
        cohorts = tuple(cohort for cohort in cohorts if cohort_filter(cohort))
        if not cohorts:
            raise ValueError("cohort_filter excluded all horizon-feasible cohorts")
    return _build_omy_cohort_plan(config, inputs, cohorts)


def _build_omy_cohort_plan(
    config: OmyStudyConfiguration,
    inputs: StudyInputs,
    cohorts: tuple[CohortSpecification, ...],
    *,
    param_configs: tuple[ParameterConfiguration, ...] | None = None,
) -> BuiltStudy:
    from fbf.core.study.internal.accumulation import run_accumulation_phase

    base_config = config.base_config
    dataset = inputs.dataset
    equity_asset = AssetClass(id="equity", name="", description="")
    bond_asset = AssetClass(id="bond", name="", description="")
    timeline = resolve_omy_timeline(
        horizon_years=base_config.horizon_years[0],
        omy_months=config.omy_duration_months,
    )
    if param_configs is None:
        param_configs = _build_unified_parameter_configs(base_config)

    # Accumulation runs once per cohort; every parameter configuration shares it.
    accumulation_cache: dict[date, Portfolio] = {}
    retirement_start_by_cohort: dict[date, date] = {}
    target_weights = {equity_asset: config.equity_weight, bond_asset: config.bond_weight}
    for cohort in cohorts:
        start = cohort.start_date
        acc_dataset = dataset.slice(start, timeline.accumulation_snapshots)
        if len(acc_dataset) != timeline.accumulation_snapshots:
            raise ValueError(
                "Dataset is too small for OMY accumulation: "
                f"cohort={start.isoformat()}, "
                f"required={timeline.accumulation_snapshots}, "
                f"got={len(acc_dataset)}"
            )
        cohort_initial_portfolio = build_initial_portfolio(
            config.original_initial_wealth, acc_dataset
        )
        result = run_accumulation_phase(
            initial_portfolio=cohort_initial_portfolio,
            contribution=config.contribution_amount,
            target_weights=target_weights,
            dataset=acc_dataset,
            equity_asset=equity_asset,
            bond_asset=bond_asset,
            months=timeline.accumulation_transitions,
            expense_ratio=(
                base_config.expense_ratio
                if base_config.expense_ratio is not None
                else Decimal("0")
            ),
        )
        accumulation_cache[start] = result.final_portfolio
        retirement_start_by_cohort[start] = acc_dataset.snapshots[-1].date

    return _build_omy_retirement_plan(
        config=config,
        dataset=dataset,
        cohorts=cohorts,
        param_configs=param_configs,
        accumulation_cache=accumulation_cache,
        retirement_start_by_cohort=retirement_start_by_cohort,
        timeline=timeline,
        dataset_metadata=inputs.metadata,
    )


def _build_omy_retirement_plan(
    *,
    config: OmyStudyConfiguration,
    dataset: Dataset,
    cohorts: tuple[CohortSpecification, ...],
    param_configs: tuple[ParameterConfiguration, ...],
    accumulation_cache: dict[date, Portfolio],
    retirement_start_by_cohort: dict[date, date],
    timeline: OmyTimeline,
    dataset_metadata: PreparedDatasetMetadata | None,
) -> BuiltStudy:
    """Build the retirement phase plan using accumulated portfolios."""
    from fbf.core.study.plan import PlannedSimulationUnit, ResearchPlan

    retirement_horizon_months = timeline.retirement_snapshots

    representative_allocation, representative_withdrawal = _representative_policies(
        config.base_config
    )

    experiment_def = ExperimentDefinition(
        name=config.base_config.name,
        description=config.base_config.description or config.base_config.name,
        dataset=dataset,
        horizon_months=retirement_horizon_months,
        initial_wealth=config.original_initial_wealth,
        cohorts=cohorts,
        allocation_policies=(representative_allocation,),
        withdrawal_policies=(representative_withdrawal,),
    )

    # Build units: for each (cohort, param_config), the initial_portfolio
    # is the accumulated result for that cohort.
    dataset_cache: dict[tuple[date, int], Dataset] = {}
    units: list[PlannedSimulationUnit] = []
    social_security_schedule: ExternalCashFlowSchedule | None = None
    if (
        config.base_config.social_security_monthly_amount is not None
        and config.base_config.social_security_start_year is not None
    ):
        from fbf.core.study.internal.social_security import (
            build_social_security_schedule,
        )

        start_year = config.base_config.social_security_start_year
        social_security_schedule = build_social_security_schedule(
            total_horizon_months=config.base_config.horizon_years[0] * 12,
            omy_months=config.omy_duration_months,
            start_year=start_year,
            monthly_amount=Money(
                config.base_config.social_security_monthly_amount,
                config.original_initial_wealth.currency,
            ),
        )

    policy_resolver = _make_policy_resolver(config.base_config)
    target_resolver = _make_target_resolver(config.base_config)
    for cohort in cohorts:
        acc_portfolio = accumulation_cache[cohort.start_date]
        retirement_start = retirement_start_by_cohort[cohort.start_date]
        for param_config in param_configs:
            horizon_months = retirement_horizon_months
            alloc_policy, withdrawal_policy = policy_resolver(param_config)
            final_value_target = target_resolver(param_config)
            cache_key = (retirement_start, horizon_months)
            if cache_key not in dataset_cache:
                retirement_dataset = dataset.slice(
                    retirement_start, horizon_months
                )
                if len(retirement_dataset) != horizon_months:
                    raise ValueError(
                        "Dataset is too small for OMY retirement: "
                        f"cohort={cohort.start_date.isoformat()}, "
                        f"required={horizon_months}, got={len(retirement_dataset)}"
                    )
                dataset_cache[cache_key] = retirement_dataset
            units.append(
                PlannedSimulationUnit(
                    cohort=cohort,
                    parameter_config=param_config,
                    allocation_policy=alloc_policy,
                    withdrawal_policy=withdrawal_policy,
                    initial_portfolio=acc_portfolio,
                    dataset=dataset_cache[cache_key],
                    horizon_months=horizon_months,
                    final_value_target=final_value_target,
                    withdrawal_base=config.withdrawal_base,
                    expense_ratio=config.base_config.expense_ratio,
                    external_cash_flow_schedule=social_security_schedule,
                )
            )

    plan = ResearchPlan(experiment_definition=experiment_def, units=tuple(units))
    return BuiltStudy(
        plan=plan,
        experiment_definition=experiment_def,
        cohorts=cohorts,
        param_configs=param_configs,
        dataset_metadata=dataset_metadata,
    )
