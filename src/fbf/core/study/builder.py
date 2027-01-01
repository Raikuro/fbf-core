"""Build research plans from study configurations.

Loads the market data, selects the cohorts, and materializes the plan of every kind of study.
``__all__`` also exports names that other modules of ``fbf.core.study`` define.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from fbf.core.datasets import prepare_ern_dataset
from fbf.core.datasets._monthly import add_months
from fbf.core.datasets.ern import FFR_FILE, FfrFuturePolicy, PreparedDatasetMetadata
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.study.configuration import (
    OmyStudyConfiguration,
    StudyConfiguration,
    StudyExperiment,
    given_debt_settings,
)
from fbf.core.study.interest_rates import (
    _prepare_ffr_rates,
    build_interest_rate_schedule,
    load_ffr_rates,
)
from fbf.core.study.internal.cohort.generator import CohortGenerator
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.internal.omy_timeline import OmyTimeline, resolve_omy_timeline
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.internal.social_security import build_social_security_schedule
from fbf.core.study.parameter_grid import _build_unified_parameter_configs, count_configurations
from fbf.core.study.plan import ResearchPlan, materialize_research_plan
from fbf.core.study.policy_resolution import (
    _make_horizon_resolver,
    _make_interest_rate_resolver,
    _make_policy_resolver,
    _make_target_resolver,
)

if TYPE_CHECKING:
    from fbf.core.study.definition import StudyDefinition, StudyProvenance

__all__ = [
    "BuiltStudy",
    "OmyStudyConfiguration",
    "StudyConfiguration",
    "StudyExperiment",
    "StudyInputs",
    "_build_unified_parameter_configs",
    "_make_policy_resolver",
    "_prepare_ffr_rates",
    "build_cohort_plan",
    "build_cohort_specs",
    "build_initial_portfolio",
    "build_interest_rate_schedule",
    "build_omy_study_plan",
    "build_study_plan",
    "count_configurations",
    "load_ffr_rates",
    "load_study_inputs",
    "require_full_horizon",
    "select_study_cohorts",
    "study_provenance",
]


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
    cohorts of the articles.  So it starts at the first snapshot and ends one snapshot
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
    weight = Decimal(1) / Decimal(str(n_assets))

    holdings = []
    for asset_class in asset_classes:
        price = initial_snapshot.index_levels[asset_class]
        units = (initial_wealth.amount * weight) / price
        holdings.append(AssetHolding(asset_class=asset_class, units=units))

    return Portfolio(holdings=tuple(holdings))


def _longest_horizon_years(config: StudyConfiguration) -> int:
    """The longest declared horizon — makes every cohort feasible for every unit."""
    return max(config.horizon_years)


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
    """Return the identity of a study definition, the source files that it reads, and Core.

    Every study reads the returns, the CPI, and the CAPE, which groups its results.
    """
    source_hashes = sorted(
        pair
        for pair in metadata.source_sha256
        if pair[0] != FFR_FILE or definition.config.uses_federal_funds_rate
    )
    data_json = json.dumps(source_hashes, separators=(",", ":"), allow_nan=False)
    from fbf.core import __version__
    from fbf.core.study.definition import StudyProvenance

    return StudyProvenance(
        definition_hash=definition.definition_hash,
        data_hash=hashlib.sha256(data_json.encode("utf-8")).hexdigest(),
        core_version=__version__,
    )


# The messages of OMY studies name these two settings by their fields.
_OMY_SETTING_NAMES = {
    "debt.variable_rate": "ffr_spread",
    "debt.variable_rate.inflation_adjustment": "ffr_inflation_adjustment",
}


def _validate_omy_settings(config: StudyConfiguration) -> None:
    """Reject settings that OMY studies do not support."""
    if len(config.horizon_years) != 1:
        raise ValueError("OMY studies require exactly one horizon_years value")
    if config.cohort_horizon_years is not None:
        raise ValueError("OMY studies do not support cohort_horizon_years")
    unsupported = [
        _OMY_SETTING_NAMES.get(setting, setting) for setting in given_debt_settings(config)
    ]
    if unsupported:
        raise ValueError(
            "OMY studies do not support: " + ", ".join(sorted(unsupported))
        )


def _coverage_months(config: StudyConfiguration) -> int:
    """Months of data that the study needs after the start of its last cohort."""
    if config.omy_contribution_amount is not None:
        return config.horizon_years[0] * 12 + (config.omy_duration_months or 12)
    return max(_longest_horizon_years(config), config.cohort_horizon_years or 0) * 12


def _resolve_study_files(
    config: StudyConfiguration,
    files: Mapping[str, bytes] | None,
) -> dict[str, bytes]:
    if config.data_files is None:
        return {}
    provided = files or {}
    resolved: dict[str, bytes] = {}
    for name, expected_hash in config.data_files.as_dict().items():
        try:
            content = provided[expected_hash]
        except KeyError:
            raise ValueError(
                f"dataset.files.{name}: the file {expected_hash} is not available"
            ) from None
        if hashlib.sha256(content).hexdigest() != expected_hash:
            raise ValueError(
                f"dataset.files.{name}: the file {expected_hash} does not have "
                "its SHA-256"
            )
        resolved[name] = content
    return resolved


def _load_study_inputs(
    config: StudyConfiguration,
    data_dir: str,
    dataset: Dataset | None,
    coverage_months: int,
    *,
    files: Mapping[str, bytes] | None = None,
) -> StudyInputs:
    """Load the dataset, unless the caller gives one, and the FFR series."""
    if dataset is not None and config.data_files is not None:
        raise ValueError(
            "dataset.files cannot be combined with a dataset passed by the caller"
        )
    resolved_files = _resolve_study_files(config, files)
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
            files=resolved_files or None,
        )
        dataset = prepared.dataset
        metadata = prepared.metadata
    if not config.uses_federal_funds_rate:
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
        load_ffr_rates(data_dir, resolved_files.get("ffr")),
        cutoff=cutoff,
        policy=projection.ffr if projection is not None else FfrFuturePolicy(),
    )
    return StudyInputs(dataset=dataset, metadata=metadata, ffr=ffr)


def load_study_inputs(
    config: StudyConfiguration,
    data_dir: str,
    *,
    files: Mapping[str, bytes] | None = None,
) -> StudyInputs:
    """Load everything that a study reads from its data directory."""
    if config.omy_contribution_amount is not None:
        _validate_omy_settings(config)
    return _load_study_inputs(
        config, data_dir, None, _coverage_months(config), files=files
    )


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

    external_cash_flow_schedule_resolver = None
    if (
        config.social_security_monthly_amount is not None
        and config.social_security_start_year is not None
    ):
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
        ltv_is_failure=config.debt_ltv_is_failure,
        loans=config.loans,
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
            else Decimal(0)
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
    files: Mapping[str, bytes] | None = None,
) -> BuiltStudy:
    """Build the single unified ResearchPlan for a normalized study.

    Every unit is sliced from the single canonical ``dataset``; per-unit
    horizons and policies come from the study's declared value arrays.  This
    is the only plan construction path for every consumer.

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
        config, data_dir, dataset, _coverage_months(config), files=files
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
def build_omy_study_plan(
    config: OmyStudyConfiguration,
    data_dir: str,
    *,
    dataset: Dataset | None = None,
    cohort_filter: Callable[[CohortSpecification], bool] | None = None,
    files: Mapping[str, bytes] | None = None,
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
        files=files,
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
                else Decimal(0)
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

    experiment_def = ExperimentDefinition(
        name=config.base_config.name,
        description=config.base_config.description or config.base_config.name,
        dataset=dataset,
        horizon_months=retirement_horizon_months,
        initial_wealth=config.original_initial_wealth,
        cohorts=cohorts,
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
