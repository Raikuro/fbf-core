"""Translation of planned units into engine contexts."""

from __future__ import annotations

from fbf.core.errors import InvalidResearchPlanError, ResearchExecutionError
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.plan import PlannedSimulationUnit, ResearchPlan


def translate_plan(plan: ResearchPlan) -> tuple[SimulationContext, ...]:
    """Translate every unit of the plan, in order.

    The executor is chosen from these contexts and then runs them, so each unit
    is translated once.

    Raises ``InvalidResearchPlanError`` for a unit that cannot be translated.
    """
    contexts = []
    for index, unit in enumerate(plan.units):
        try:
            contexts.append(context_for_unit(plan.experiment_definition, unit))
        except (InvalidResearchPlanError, ResearchExecutionError):
            raise
        except Exception as err:
            raise InvalidResearchPlanError(
                f"Failed to translate plan unit at index {index} "
                f"(cohort={unit.cohort.start_date.isoformat()!r}) "
                f"to SimulationContext: {err}"
            ) from err
    return tuple(contexts)


def context_for_unit(
    experiment_def: ExperimentDefinition,
    unit: PlannedSimulationUnit,
) -> SimulationContext:
    """Translate one unit into the context of the engine.

    The unit horizon is authoritative and falls back to the experiment's
    horizon when absent. Policies and the materialised initial portfolio are
    passed through unchanged.

    Raises ``InvalidResearchPlanError`` if the unit is incomplete or its money
    has another currency than the experiment's.
    """
    # Validate completeness of the unit's engine-ready fields before constructing a
    # context. Fail-fast: all translation failures are caught before the first call
    # to SimulationExecutor.
    if unit.allocation_policy is None:
        raise InvalidResearchPlanError(
            f"PlannedSimulationUnit with cohort={unit.cohort.start_date.isoformat()!r} "
            "has a None allocation_policy; unit is incomplete"
        )
    if unit.withdrawal_policy is None:
        raise InvalidResearchPlanError(
            f"PlannedSimulationUnit with cohort={unit.cohort.start_date.isoformat()!r} "
            "has a None withdrawal_policy; unit is incomplete"
        )
    if unit.initial_portfolio is None:
        raise InvalidResearchPlanError(
            f"PlannedSimulationUnit with cohort={unit.cohort.start_date.isoformat()!r} "
            "has a None initial_portfolio; unit is incomplete"
        )

    # CohortSpecification.__post_init__ always sets a non-None id; assert for mypy.
    cohort_id = unit.cohort.id
    assert (
        cohort_id is not None
    ), f"CohortSpecification.id must not be None (cohort={unit.cohort.start_date!r})"

    if (
        unit.withdrawal_base is not None
        and unit.withdrawal_base.currency != experiment_def.initial_wealth.currency
    ):
        raise InvalidResearchPlanError(
            "PlannedSimulationUnit.withdrawal_base currency must match the "
            "experiment definition's initial_wealth"
        )
    if (
        unit.external_cash_flow_schedule is not None
        and unit.external_cash_flow_schedule.monthly_amount.currency
        != experiment_def.initial_wealth.currency
    ):
        raise InvalidResearchPlanError(
            "PlannedSimulationUnit.external_cash_flow_schedule currency must "
            "match the experiment definition's initial_wealth"
        )

    return SimulationContext(
        experiment_name=experiment_def.name,
        cohort=cohort_id,
        start_date=unit.cohort.start_date,
        horizon_months=(
            unit.horizon_months
            if unit.horizon_months is not None
            else experiment_def.horizon_months
        ),
        initial_wealth=experiment_def.initial_wealth,
        initial_portfolio=unit.initial_portfolio,
        dataset=unit.dataset,
        allocation_policy=unit.allocation_policy,
        withdrawal_policy=unit.withdrawal_policy,
        final_value_target=unit.final_value_target,
        withdrawal_base=unit.withdrawal_base,
        external_cash_flow_schedule=unit.external_cash_flow_schedule,
        loan_draw_rate=unit.loan_draw_rate,
        interest_rate=unit.interest_rate,
        interest_rate_schedule=unit.interest_rate_schedule,
        reference_rates=unit.reference_rates,
        ltv_limit=unit.ltv_limit,
        ltv_enforcement=unit.ltv_enforcement,
        expense_ratio=unit.expense_ratio,
        debt_interest_rate_is_real=unit.debt_interest_rate_is_real,
        ltv_is_failure=unit.ltv_is_failure,
        loans=unit.loans,
    )
