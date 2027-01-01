"""Public application entry point for standard study execution."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from fbf.core.application.cohort_batches import (
    CohortBatchResult,
    CohortStartState,
    CohortTrajectory,
    OpenStudy,
    UnitOutcome,
    cohort_start_states,
    combine_cohort_batches,
    open_study,
    run_cohort_batch,
    run_trajectories,
    split_cohorts,
)
from fbf.core.application.memory_estimate import (
    MemoryEstimate,
    OutputMode,
    WorkerPlan,
    estimate_memory,
    plan_workers,
)
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Money
from fbf.core.execution import ExecutionOptions, ResearchExecutionResult, execute_study_plan
from fbf.core.study import (
    CohortSpecification,
    StudyConfiguration,
    build_study_plan,
)


def run_study(
    config: StudyConfiguration,
    data_dir: str,
    initial_wealth: Money,
    options: ExecutionOptions | None = None,
    *,
    dataset: Dataset | None = None,
    cohort_filter: Callable[[CohortSpecification], bool] | None = None,
    files: Mapping[str, bytes] | None = None,
) -> ResearchExecutionResult:
    """Execute a standard study from configuration to results.

    This is the outermost public application entry point for standard study execution.
    It composes the study planning and execution phases into a single operation.

    Parameters
    ----------
    config:
        The study configuration parsed from YAML or constructed programmatically.
    data_dir:
        Path to the dataset directory containing canonical data files.
    initial_wealth:
        The initial portfolio wealth for the study.
    options:
        Execution options controlling result materialization, streaming,
        progress reporting, and profiling.
    dataset:
        Optional pre-built dataset.  When supplied, it is used directly
        instead of loading CSV data from ``data_dir``.
    cohort_filter:
        Optional predicate selecting a subset of horizon-feasible cohorts.
        Applied before the experiment and plan are materialized.

    Returns
    -------
    ResearchExecutionResult
        The complete execution result containing per-unit simulation results.
    """
    built = build_study_plan(
        config,
        data_dir,
        initial_wealth,
        dataset=dataset,
        cohort_filter=cohort_filter,
        files=files,
    )
    return execute_study_plan(built, options=options)


__all__ = [
    "CohortBatchResult",
    "CohortStartState",
    "CohortTrajectory",
    "ExecutionOptions",
    "MemoryEstimate",
    "OpenStudy",
    "OutputMode",
    "ResearchExecutionResult",
    "StudyConfiguration",
    "UnitOutcome",
    "WorkerPlan",
    "cohort_start_states",
    "combine_cohort_batches",
    "estimate_memory",
    "open_study",
    "plan_workers",
    "run_cohort_batch",
    "run_study",
    "run_trajectories",
    "split_cohorts",
]
