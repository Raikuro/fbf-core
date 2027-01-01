"""Research execution orchestrator.

Contains ``ResearchExecutor`` — the stateless research execution orchestration service.

``ResearchExecutor`` accepts an immutable, pre-validated ``ResearchPlan``, translates
every planned simulation unit into the frozen engine's ``SimulationContext`` contract,
delegates execution exactly once to the injected ``SimulationExecutor``, and returns
a ``ResearchExecutionResult`` preserving lossless index-based provenance between each
planned unit and its corresponding engine result.

Ownership Boundaries (Frozen)
------------------------------
- ``ResearchPlan`` is consumed, never built or modified.
- No planning logic, cohort generation, parameter generation, policy materialisation,
  aggregation, optimisation, or financial calculations are present in this module.
- ``ResearchExecutor`` is deterministic and single-threaded; parallel acceleration
  belongs inside the Numba kernels, not in this orchestration layer.
"""

from __future__ import annotations

from fbf.core.errors import InvalidResearchPlanError, ResearchExecutionError
from fbf.core.execution._unit_context import translate_plan
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import NoOpProfiler, Profiler
from fbf.core.execution.result import ResearchExecutionResult
from fbf.core.study.plan import ResearchPlan


class ResearchExecutor:
    """Stateless Research Execution Orchestrator.

    Translates one pre-validated, immutable ``ResearchPlan`` into engine execution
    requests, delegates exactly once to the injected ``SimulationExecutor``, and
    returns an immutable ``ResearchExecutionResult`` with lossless, ordered plan-unit
    provenance.

    Parameters
    ----------
    simulation_executor:
        A fully initialised ``SimulationExecutor`` instance injected by the caller.
        ``ResearchExecutor`` never instantiates runners, generators, policies, or
        any other collaborator internally.
    profiler:
        Optional profiler for timing the orchestrator phase.  Default is
        ``NoOpProfiler`` (zero overhead).  The profiler is resolved once
        at the execution boundary and passed here.
    """

    def __init__(
        self,
        simulation_executor: SimulationExecutor,
        profiler: Profiler | None = None,
    ) -> None:
        if simulation_executor is None:
            raise ValueError("simulation_executor cannot be None")
        if not callable(getattr(simulation_executor, "execute", None)):
            raise ValueError("simulation_executor must expose a callable execute() method")
        self._simulation_executor = simulation_executor
        self._profiler = profiler or NoOpProfiler()

    def execute(
        self,
        plan: ResearchPlan,
        contexts: tuple[SimulationContext, ...] | None = None,
    ) -> ResearchExecutionResult:
        """Execute an immutable ResearchPlan exactly once via SimulationExecutor.

        Steps
        -----
        1. Defensively validate the plan's structural invariants.
        2. Translate every ``PlannedSimulationUnit`` into a ``SimulationContext``
           in the plan's exact index order.
        3. Delegate to ``SimulationExecutor.execute(...)`` exactly once.
        4. Wrap the result in a ``ResearchExecutionResult`` preserving provenance.

        Parameters
        ----------
        plan:
            An immutable, fully materialised ``ResearchPlan`` built externally by
            a dedicated planning component. Must satisfy the approved ``ResearchPlan``
            structural contract.
        contexts:
            The contexts of the units of ``plan``, in order, when the caller has
            already translated them.

        Returns
        -------
        ResearchExecutionResult
            Immutable result containing the original plan and the ordered engine output.

        Raises
        ------
        InvalidResearchPlanError
            If the plan is missing, of wrong type, empty, structurally malformed, or
            a planned unit cannot be translated to a ``SimulationContext``. Raised
            before any call to ``SimulationExecutor``.
        ResearchExecutionError
            If ``SimulationExecutor`` raises an unexpected exception during execution.
            The original exception is preserved as the cause.
        """
        profiler = self._profiler

        self._validate_plan_structure(plan)
        if contexts is None:
            profiler.start("context_translation")
            contexts = translate_plan(plan)
            profiler.stop("context_translation")

        # --- Step 3: Build the engine experiment definition and delegate exactly once ---
        engine_definition = EngineExperimentDefinition(
            name=plan.experiment_definition.name,
            description=plan.experiment_definition.description,
            simulation_contexts=contexts,
        )
        profiler.start("engine_execution")
        try:
            experiment_run = self._simulation_executor.execute(engine_definition)
        except Exception as err:
            raise ResearchExecutionError(
                f"SimulationExecutor delegation failed for experiment "
                f"{plan.experiment_definition.name!r}: {err}"
            ) from err
        profiler.stop("engine_execution")

        # --- Step 4: Return result preserving lossless index provenance ---
        return ResearchExecutionResult(plan=plan, experiment_result=experiment_run)

    def _validate_plan_structure(self, plan: ResearchPlan) -> None:
        if not isinstance(plan, ResearchPlan):
            raise InvalidResearchPlanError(
                f"execute() expected a ResearchPlan, got {type(plan)!r}"
            )
        # ResearchPlan.__post_init__ already enforces non-empty, but we validate again
        # here as per the approved defensive boundary at the executor's public entry point.
        if len(plan) == 0:
            raise InvalidResearchPlanError(
                "Cannot execute an empty ResearchPlan: units tuple must be non-empty"
            )
