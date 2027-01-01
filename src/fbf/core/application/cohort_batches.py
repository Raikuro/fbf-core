"""Open a study once and execute or combine whole-cohort batches.

No rate is searched here: the highest rate of a study comes from a grid of rates
(D048).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from itertools import product

from fbf.core.domain.model.money import Money
from fbf.core.execution import (
    _DEFAULT_SUMMARY_SLICE_UNITS,
    ExecutionOptions,
    MonthlyResult,
    UnsupportedConfigurationError,
    _select_numba_executor,
    execute_study_plan,
)
from fbf.core.execution._unit_context import translate_plan
from fbf.core.execution.pipeline.simulation import SimulationResult
from fbf.core.execution.strategies._numba_results import reaches_target
from fbf.core.study.builder import (
    StudyInputs,
    build_cohort_plan,
    load_study_inputs,
    require_full_horizon,
    select_study_cohorts,
    study_provenance,
)
from fbf.core.study.definition import StudyDefinition, StudyProvenance
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.parameter_grid import _build_unified_parameter_configs
from fbf.core.study.policy_resolution import _make_policy_resolver, _make_target_resolver

# Parameters that only judge the end of a path, or name it, and do not change it.
NOT_IN_PATH = frozenset({"final_value_target", "experiment_id"})


@dataclass(frozen=True)
class OpenStudy:
    """A study definition with its data loaded, ready to run any cohort range."""

    definition: StudyDefinition
    inputs: StudyInputs
    cohorts: tuple[CohortSpecification, ...]
    param_configs: tuple[ParameterConfiguration, ...]
    provenance: StudyProvenance


@dataclass(frozen=True, slots=True)
class CohortStartState:
    """State of the market in the first snapshot of the run of a cohort.

    ``cape`` is None when that month has none, as in the projected months.
    ``drawdown`` is the fall of the real equity index from its highest level so far:
    0 at the peak, and 0.1 for 10% below it.
    """

    cape: Decimal | None
    drawdown: Decimal


@dataclass(frozen=True, slots=True)
class UnitOutcome:
    """Result of one simulation, without its plan or its monthly values.

    The indexes are positions in ``OpenStudy.cohorts`` and ``OpenStudy.param_configs``.
    """

    cohort_index: int
    configuration_index: int
    success: bool
    failure_month: int | None
    failure_state: str | None
    final_wealth: Money
    max_drawdown: float | None
    months_simulated: int


@dataclass(frozen=True, slots=True)
class CohortBatchResult:
    """Outcomes of a range of cohorts, in plan order, with the identity of the whole study."""

    cohorts: range
    outcomes: tuple[UnitOutcome, ...]
    provenance: StudyProvenance


@dataclass(frozen=True, slots=True)
class CohortTrajectory:
    """Outcome of one simulation with its monthly values."""

    outcome: UnitOutcome
    months: tuple[MonthlyResult, ...]


def _require_supported_study(
    definition: StudyDefinition,
    inputs: StudyInputs,
    cohorts: tuple[CohortSpecification, ...],
    param_configs: tuple[ParameterConfiguration, ...],
) -> None:
    resolver = _make_policy_resolver(definition.config)
    try:
        for configuration in param_configs:
            resolver(configuration)
    except ValueError as exc:
        raise UnsupportedConfigurationError(
            f"The engine does not support this study yet: {exc}"
        ) from exc
    plan = build_cohort_plan(
        definition,
        inputs,
        cohorts[:1],
        param_configs=param_configs,
    )
    try:
        _select_numba_executor(translate_plan(plan.plan), ExecutionOptions())
    except UnsupportedConfigurationError as exc:
        raise UnsupportedConfigurationError(
            f"The engine does not support this study yet: {exc}"
        ) from exc


def open_study(
    definition: StudyDefinition,
    data_dir: str,
    *,
    files: Mapping[str, bytes] | None = None,
) -> OpenStudy:
    """Load the data of a study and choose its cohorts.

    A worker opens a study once and runs many batches. The files are read only here.
    Refuses, with ``UnsupportedConfigurationError``, a study that no executor
    supports yet.
    """
    config = definition.config
    inputs = load_study_inputs(config, data_dir, files=files)
    cohorts = select_study_cohorts(config, inputs.dataset)
    # Fail here, and not in one of the last batches of the study.
    require_full_horizon(config, inputs.dataset, cohorts)
    param_configs = _build_unified_parameter_configs(config)
    _require_supported_study(definition, inputs, cohorts, param_configs)
    assert inputs.metadata is not None
    return OpenStudy(
        definition=definition,
        inputs=inputs,
        cohorts=cohorts,
        param_configs=param_configs,
        provenance=study_provenance(definition, inputs.metadata),
    )


def cohort_start_states(study: OpenStudy) -> tuple[CohortStartState, ...]:
    """Return the start state of each cohort, in the order of ``study.cohorts``.

    A study with one more year of work takes the start of the work, not of the retirement.
    """
    snapshots = {snapshot.date: snapshot for snapshot in study.inputs.dataset}
    states = []
    for cohort in study.cohorts:
        snapshot = snapshots[cohort.start_date]
        equity = next(
            level for asset, level in snapshot.index_levels.items() if asset.id == "equity"
        )
        states.append(CohortStartState(snapshot.cape, 1 - equity / snapshot.running_ath))
    return tuple(states)


def split_cohorts(
    study: OpenStudy,
    *,
    max_units: int = _DEFAULT_SUMMARY_SLICE_UNITS,
) -> tuple[range, ...]:
    """Split the study into consecutive ranges of whole cohorts.

    Each range takes cohorts until it reaches ``max_units`` simulations (D045).
    """
    if max_units <= 0:
        raise ValueError(f"max_units must be positive, got {max_units}")
    cohorts_per_batch = max(
        1, (max_units + len(study.param_configs) - 1) // len(study.param_configs)
    )
    return tuple(
        range(start, min(start + cohorts_per_batch, len(study.cohorts)))
        for start in range(0, len(study.cohorts), cohorts_per_batch)
    )


def _require_batch_range(study: OpenStudy, cohorts: range) -> None:
    if len(cohorts) == 0:
        raise ValueError("cohorts range must not be empty")
    if cohorts.step != 1:
        raise ValueError(f"cohorts range must have step 1, got {cohorts.step}")
    if cohorts.start < 0 or cohorts.stop > len(study.cohorts):
        raise ValueError(
            f"cohorts range {cohorts} is outside 0..{len(study.cohorts)}"
        )


def _to_unit_outcome(
    result: SimulationResult,
    *,
    cohort_index: int,
    configuration_index: int,
) -> UnitOutcome:
    return UnitOutcome(
        cohort_index=cohort_index,
        configuration_index=configuration_index,
        success=result.statistics.success,
        failure_month=result.statistics.failure_month,
        failure_state=result.statistics.failure_state,
        final_wealth=result.statistics.final_wealth,
        max_drawdown=result.statistics.max_drawdown,
        months_simulated=result.statistics.months_simulated,
    )


def _distinct_paths(
    param_configs: tuple[ParameterConfiguration, ...],
) -> tuple[tuple[ParameterConfiguration, ...], tuple[int, ...]]:
    """Return one configuration for each distinct path, and the path of every configuration."""
    paths: dict[frozenset[tuple[str, object]], int] = {}
    chosen: list[ParameterConfiguration] = []
    path_of = []
    for configuration in param_configs:
        key = frozenset(item for item in configuration.items() if item[0] not in NOT_IN_PATH)
        if key not in paths:
            paths[key] = len(chosen)
            chosen.append(configuration)
        path_of.append(paths[key])
    return tuple(chosen), tuple(path_of)


def _judge(
    result: SimulationResult,
    threshold: Decimal | None,
    *,
    cohort_index: int,
    configuration_index: int,
) -> UnitOutcome:
    """Return the outcome of a path for one target, whatever the target it was run with."""
    statistics = result.statistics
    return UnitOutcome(
        cohort_index=cohort_index,
        configuration_index=configuration_index,
        success=statistics.failure_month is None
        and (
            threshold is None
            or reaches_target(statistics.final_wealth.amount, statistics.final_loan, threshold)
        ),
        failure_month=statistics.failure_month,
        failure_state=statistics.failure_state,
        final_wealth=statistics.final_wealth,
        max_drawdown=statistics.max_drawdown,
        months_simulated=statistics.months_simulated,
    )


def run_cohort_batch(study: OpenStudy, cohorts: range) -> CohortBatchResult:
    """Build and execute one cohort range, retaining only summary outcomes.

    Configurations that differ only in the final target share one simulation, and each target
    judges its end (D009).
    """
    _require_batch_range(study, cohorts)
    selected = study.cohorts[cohorts.start : cohorts.stop]
    path_configs, path_of = _distinct_paths(study.param_configs)
    plan = build_cohort_plan(
        study.definition, study.inputs, selected, param_configs=path_configs
    )
    executed = execute_study_plan(plan, ExecutionOptions(summary_only=True))
    # The wealth of the plan, because an OMY study uses its own.
    initial_wealth = plan.experiment_definition.initial_wealth.amount
    target_of = _make_target_resolver(study.definition.config)
    thresholds = [
        None if (target := target_of(configuration)) is None else target * initial_wealth
        for configuration in study.param_configs
    ]
    outcomes = tuple(
        _judge(
            executed.results[position * len(path_configs) + path],
            threshold,
            cohort_index=cohorts.start + position,
            configuration_index=index,
        )
        for position in range(len(cohorts))
        for index, (path, threshold) in enumerate(zip(path_of, thresholds, strict=True))
    )
    return CohortBatchResult(
        cohorts=cohorts,
        outcomes=outcomes,
        provenance=study.provenance,
    )


def run_trajectories(
    study: OpenStudy, cohorts: range, configuration_index: int
) -> tuple[CohortTrajectory, ...]:
    """Recalculate the monthly values of one configuration over a cohort range."""
    _require_batch_range(study, cohorts)
    if configuration_index < 0 or configuration_index >= len(study.param_configs):
        raise ValueError(
            f"configuration_index {configuration_index} is outside "
            f"0..{len(study.param_configs)}"
        )
    selected = study.cohorts[cohorts.start : cohorts.stop]
    configuration = study.param_configs[configuration_index]
    plan = build_cohort_plan(
        study.definition,
        study.inputs,
        selected,
        param_configs=(configuration,),
    )
    executed = execute_study_plan(
        plan, ExecutionOptions(materialize_timeline=True)
    )
    return tuple(
        CohortTrajectory(
            outcome=_to_unit_outcome(
                result,
                cohort_index=cohorts.start + offset,
                configuration_index=configuration_index,
            ),
            months=tuple(result.timeline.monthly_results),
        )
        for offset, result in enumerate(executed.results)
    )


def combine_cohort_batches(
    study: OpenStudy,
    batches: Iterable[CohortBatchResult],
) -> CohortBatchResult:
    """Combine batches given in any order into the result of the whole study.

    Raises ``ValueError`` when a cohort is missing or repeated, a batch lacks outcomes,
    or a batch comes from another study, other data, or another Core version.
    """
    ordered = sorted(batches, key=lambda batch: batch.cohorts.start)
    seen: Counter[int] = Counter()
    for batch in ordered:
        if batch.provenance != study.provenance:
            raise ValueError(f"Batch {batch.cohorts} has the provenance of another study")
        _require_batch_range(study, batch.cohorts)
        positions = [(item.cohort_index, item.configuration_index) for item in batch.outcomes]
        if positions != list(product(batch.cohorts, range(len(study.param_configs)))):
            raise ValueError(
                f"Batch {batch.cohorts} does not have all its outcomes in plan order"
            )
        seen.update(batch.cohorts)

    everything = range(len(study.cohorts))
    if repeated := sorted(index for index, count in seen.items() if count > 1):
        raise ValueError(f"Repeated or overlapping cohort positions: {repeated}")
    if missing := [index for index in everything if index not in seen]:
        raise ValueError(f"Missing cohort positions: {missing}")
    return CohortBatchResult(
        cohorts=everything,
        outcomes=tuple(outcome for batch in ordered for outcome in batch.outcomes),
        provenance=study.provenance,
    )


__all__ = [
    "CohortBatchResult",
    "CohortStartState",
    "CohortTrajectory",
    "OpenStudy",
    "UnitOutcome",
    "cohort_start_states",
    "combine_cohort_batches",
    "open_study",
    "run_cohort_batch",
    "run_trajectories",
    "split_cohorts",
]
