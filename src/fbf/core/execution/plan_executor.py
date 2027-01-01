"""Single-process research plan execution orchestration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from fbf.core.execution.executor import ResearchExecutor
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import (
    ExperimentRun,
    SimulationResult,
    SimulationTimeline,
)
from fbf.core.execution.profiling import NoOpProfiler, Profiler
from fbf.core.execution.result import ResearchExecutionResult
from fbf.core.study.plan import ResearchPlan

if TYPE_CHECKING:
    from fbf.core.execution.pipeline.simulation_context import SimulationContext
    from fbf.core.study.definition import StudyProvenance


def _to_summary_result(result: SimulationResult) -> SimulationResult:
    """Return a copy of a SimulationResult carrying only its aggregate statistics.

    The per-month timeline is dropped so a result can be retained by a caller
    that only needs aggregate statistics, such as a summary,
    without retaining hundreds of megabytes of monthly payloads. Simulation
    semantics are unchanged; this only discards the detailed timeline of an
    already-completed run.
    """
    return SimulationResult(
        timeline=SimulationTimeline(monthly_results=()),
        statistics=result.statistics,
    )


def _strip_result_timelines(result: ResearchExecutionResult) -> ResearchExecutionResult:
    """Return a copy of a ResearchExecutionResult with per-month timelines stripped."""
    summary_run = ExperimentRun(
        definition=result.experiment_result.definition,
        simulation_results=tuple(_to_summary_result(r) for r in result.results),
    )
    return ResearchExecutionResult(
        plan=result.plan,
        experiment_result=summary_run,
        provenance=result.provenance,
    )


def execute_plan(
    plan: ResearchPlan,
    simulation_executor: SimulationExecutor | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
    summary_only: bool = False,
    profiler: Profiler | None = None,
    provenance: StudyProvenance | None = None,
    contexts: tuple[SimulationContext, ...] | None = None,
) -> ResearchExecutionResult:
    """Execute a research plan with the single production orchestration path.

    Parameters
    ----------
    plan:
        The immutable research plan to execute.
    simulation_executor:
        Optional custom SimulationExecutor.
    progress_callback:
        Optional callback(completed_units, total_units), called once, when all the
        units are done: an executor runs them together.
    summary_only:
        When True, per-month timelines are stripped before returning.
    profiler:
        Optional profiler for timing.  Default is ``NoOpProfiler`` (zero overhead).
    provenance:
        Identity of the study, data, and Core version, stored in the result.
    contexts:
        The contexts of the units of ``plan``, in order, when the caller has
        already translated them.

    Returns
    -------
    ResearchExecutionResult
        The ordered execution result.
    """
    profiler = profiler or NoOpProfiler()

    profiler.start("execution_setup")
    if simulation_executor is None:
        raise ValueError("simulation_executor is required")
    profiler.stop("execution_setup")

    profiler.start("execution")
    research_executor = ResearchExecutor(simulation_executor, profiler=profiler)
    result = research_executor.execute(plan, contexts)
    if progress_callback is not None:
        progress_callback(len(plan.units), len(plan.units))
    if provenance is not None:
        result = replace(result, provenance=provenance)
    profiler.stop("execution")

    if summary_only:
        profiler.start("execution_strip_timelines")
        result = _strip_result_timelines(result)
        profiler.stop("execution_strip_timelines")

    profiler.record("execution_units", len(plan.units))
    return result


__all__ = ["execute_plan"]
