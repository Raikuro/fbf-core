"""Shared translation from a planned unit to an engine context."""

from __future__ import annotations

from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.plan import PlannedSimulationUnit


def simulation_context_for_unit(
    experiment_def: ExperimentDefinition,
    unit: PlannedSimulationUnit,
    *,
    experiment_name: str,
) -> SimulationContext:
    """Build one context for dispatch eligibility and execution.

    The unit horizon is authoritative and falls back to the experiment's
    horizon when absent. Dispatch eligibility and execution must see the same
    context so they agree on the effective horizon and unit inputs.
    """
    return SimulationContext(
        experiment_name=experiment_name,
        cohort=(unit.cohort.id or str(unit.cohort.start_date)),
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
