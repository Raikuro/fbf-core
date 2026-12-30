"""Research domain plan value objects.

Contains ``PlannedSimulationUnit`` and ``ResearchPlan`` — the immutable Public Research
Domain Contracts that represent a fully materialised study ready for execution.

These are pure value objects. Construction belongs exclusively to a dedicated planning
component (to be introduced in a future milestone). ``ResearchExecutor`` consumes these
objects but never builds, modifies, or reorders them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.loan import InvestmentLoan
from fbf.core.domain.model.money import Money
from fbf.core.domain.model.portfolio import Portfolio
from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.domain.validation import (
    validate_decimal_greater_than_minus_one_sequence,
    validate_non_negative_decimal,
    validate_non_negative_decimal_sequence,
    validate_unit_interval_decimal,
)
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration

if TYPE_CHECKING:
    from fbf.core.study.internal.experiment.definition import ExperimentDefinition


@dataclass(frozen=True, slots=True)
class PlannedSimulationUnit:
    """Immutable representation of one planned simulation run within a ResearchPlan.

    Canonical identity is the value tuple: (cohort.start_date, parameter_config).

    Fields
    ------
    cohort:
        The cohort specification identifying the historical start date for this run.
    parameter_config:
        The domain-agnostic scalar parameter configuration for this run.
    allocation_policy:
        A fully materialised concrete allocation policy ready for engine execution.
    withdrawal_policy:
        A fully materialised concrete withdrawal policy ready for engine execution.
    initial_portfolio:
        A fully materialised initial portfolio ready for engine execution. Ownership of
        portfolio materialisation belongs to the planning boundary that constructs this
        unit; ResearchExecutor maps the value through and never invents it.
    dataset:
        A fully materialised cohort-sliced Dataset ready for engine execution.
    horizon_months:
        The per-unit simulation horizon in months. When ``None`` the executor
        falls back to the shared ``ExperimentDefinition.horizon_months``
        (the pre-grid behaviour); plans produced by the planner always set it
        explicitly so the executor reads the horizon from the unit.
    withdrawal_base:
        Optional explicit base for fixed-real withdrawals. When ``None`` each
        execution family preserves its existing default; Part 42 sets the
        original pre-OMY wealth so withdrawals do not scale with the
        accumulated portfolio.
    """

    cohort: CohortSpecification
    parameter_config: ParameterConfiguration
    allocation_policy: AllocationPolicy
    withdrawal_policy: WithdrawalPolicy
    initial_portfolio: Portfolio
    dataset: Dataset
    horizon_months: int | None = None
    final_value_target: Decimal | None = None
    withdrawal_base: Money | None = None
    external_cash_flow_schedule: ExternalCashFlowSchedule | None = None
    # Part 49 debt parameters (None when leverage is not configured)
    interest_rate: Decimal | None = None
    interest_rate_schedule: tuple[Decimal, ...] | None = None
    reference_rates: tuple[Decimal, ...] | None = None
    ltv_limit: Decimal | None = None
    ltv_enforcement: bool = True
    loan_draw_rate: Decimal | None = None
    expense_ratio: Decimal | None = None
    debt_interest_rate_is_real: bool = False
    ltv_is_failure: bool = True
    loans: tuple[InvestmentLoan, ...] = ()

    def __post_init__(self) -> None:
        if self.cohort is None:
            raise ValueError("PlannedSimulationUnit.cohort cannot be None")
        if self.parameter_config is None:
            raise ValueError("PlannedSimulationUnit.parameter_config cannot be None")
        if self.allocation_policy is None:
            raise ValueError("PlannedSimulationUnit.allocation_policy cannot be None")
        if self.withdrawal_policy is None:
            raise ValueError("PlannedSimulationUnit.withdrawal_policy cannot be None")
        if self.initial_portfolio is None:
            raise ValueError("PlannedSimulationUnit.initial_portfolio cannot be None")
        if self.dataset is None or not isinstance(self.dataset, Dataset):
            raise ValueError(
                "PlannedSimulationUnit.dataset must be a valid engine Dataset instance"
            )
        if self.horizon_months is not None and (
            not isinstance(self.horizon_months, int)
            or isinstance(self.horizon_months, bool)
            or self.horizon_months <= 0
        ):
            raise ValueError(
                "PlannedSimulationUnit.horizon_months must be a positive integer or None"
            )
        if self.interest_rate is not None:
            validate_non_negative_decimal(
                self.interest_rate, field="interest_rate"
            )
        if self.final_value_target is not None:
            validate_non_negative_decimal(
                self.final_value_target, field="final_value_target"
            )
        if self.interest_rate_schedule is not None:
            validate_decimal_greater_than_minus_one_sequence(
                self.interest_rate_schedule, field="interest_rate_schedule"
            )
        if self.reference_rates is not None:
            validate_non_negative_decimal_sequence(
                self.reference_rates, field="reference_rates"
            )
        if self.ltv_limit is not None:
            validate_unit_interval_decimal(
                self.ltv_limit,
                field="ltv_limit",
            )
        if self.loan_draw_rate is not None:
            validate_non_negative_decimal(
                self.loan_draw_rate, field="loan_draw_rate"
            )
        if self.expense_ratio is not None:
            validate_non_negative_decimal(
                self.expense_ratio, field="expense_ratio"
            )
        if not isinstance(self.ltv_is_failure, bool):
            raise ValueError("ltv_is_failure must be a boolean")
        if not isinstance(self.loans, tuple) or any(
            not isinstance(loan, InvestmentLoan) for loan in self.loans
        ):
            raise ValueError("loans must be a tuple of InvestmentLoan instances")
        if self.withdrawal_base is not None:
            if not isinstance(self.withdrawal_base, Money):
                raise TypeError(
                    "PlannedSimulationUnit.withdrawal_base must be a Money instance or None"
                )
            if self.withdrawal_base.amount <= 0:
                raise ValueError(
                    "PlannedSimulationUnit.withdrawal_base must be positive"
                )
        if self.external_cash_flow_schedule is not None:
            if not isinstance(
                self.external_cash_flow_schedule, ExternalCashFlowSchedule
            ):
                raise TypeError(
                    "PlannedSimulationUnit.external_cash_flow_schedule must be an "
                    "ExternalCashFlowSchedule instance or None"
                )
            if self.horizon_months is not None:
                effective_horizon = self.horizon_months - 1
                if self.external_cash_flow_schedule.end_period > effective_horizon:
                    raise ValueError(
                        "PlannedSimulationUnit.external_cash_flow_schedule.end_period "
                        "must not exceed horizon_months - 1"
                    )
                if (
                    self.external_cash_flow_schedule.horizon_transitions is not None
                    and self.external_cash_flow_schedule.horizon_transitions
                    != effective_horizon
                ):
                    raise ValueError(
                        "PlannedSimulationUnit.external_cash_flow_schedule "
                        "horizon_transitions must match horizon_months - 1"
                    )
        # Ensure the planner materialised an engine Portfolio value (ownership
        # belongs to the planning boundary). This prevents the executor from
        # inventing or coercing portfolio representations at execution time.
        if not isinstance(self.initial_portfolio, Portfolio):
            raise TypeError(
                "PlannedSimulationUnit.initial_portfolio must be an engine Portfolio instance"
            )



@dataclass(frozen=True, slots=True)
class ResearchPlan:
    """Immutable, fully materialised study plan ready for execution by ResearchExecutor.

    Represents the exact boundary between planning and execution. It is produced
    exclusively by a dedicated planning component and consumed (never mutated) by
    ``ResearchExecutor``.

    Fields
    ------
    experiment_definition:
        The immutable source study definition shared across all planned units.
    units:
        An ordered, non-empty, immutable tuple of ``PlannedSimulationUnit`` objects.
        Uniqueness is enforced by canonical identity ``(unit.cohort.start_date,
        unit.parameter_config)``.
    """

    experiment_definition: ExperimentDefinition
    units: tuple[PlannedSimulationUnit, ...]

    def __post_init__(self) -> None:
        if self.experiment_definition is None:
            raise ValueError("ResearchPlan.experiment_definition cannot be None")

        # Coerce sequences to tuple if needed (defensive coercion)
        if not isinstance(self.units, tuple):
            object.__setattr__(self, "units", tuple(self.units))

        if not self.units:
            raise ValueError("ResearchPlan.units tuple cannot be empty")

        # Verify every element is a PlannedSimulationUnit and identities are unique
        seen_keys: set[tuple[date, ParameterConfiguration]] = set()
        for idx, unit in enumerate(self.units):
            if not isinstance(unit, PlannedSimulationUnit):
                raise TypeError(
                    f"Unit at index {idx} is not a PlannedSimulationUnit: {type(unit)!r}"
                )
            key = (unit.cohort.start_date, unit.parameter_config)
            if key in seen_keys:
                raise ValueError(
                    f"Duplicate PlannedSimulationUnit identity detected in plan at index {idx}: "
                    f"cohort={unit.cohort.start_date.isoformat()!r}, "
                    f"parameter_config={unit.parameter_config!r}"
                )
            seen_keys.add(key)

    def __len__(self) -> int:
        return len(self.units)

    def __getitem__(self, index: int) -> PlannedSimulationUnit:
        return self.units[index]

    def __iter__(self) -> Iterator[PlannedSimulationUnit]:
        return iter(self.units)


def materialize_research_plan(
    experiment_def: ExperimentDefinition,
    canonical_trajectory: Dataset,
    cohorts: tuple[CohortSpecification, ...],
    param_configs: tuple[ParameterConfiguration, ...],
    horizon_resolver: Callable[[ParameterConfiguration], int],
    policy_resolver: Callable[
        [ParameterConfiguration], tuple[AllocationPolicy, WithdrawalPolicy]
    ],
    target_resolver: Callable[[ParameterConfiguration], Decimal | None] | None = None,
    interest_rate: Decimal | None = None,
    interest_rate_resolver: Callable[[ParameterConfiguration], Decimal | None] | None = None,
    interest_rate_schedule: tuple[Decimal, ...] | None = None,
    ffr_rates: tuple[tuple[date, Decimal], ...] | None = None,
    ffr_spread: Decimal | None = None,
    ffr_inflation_adjustment: Decimal | None = None,
    ffr_forward_fill: bool = True,
    ffr_forward_rate: Decimal | None = None,
    ltv_limit: Decimal | None = None,
    ltv_enforcement: bool = True,
    loan_draw_rate: Decimal | None = None,
    expense_ratio: Decimal | None = None,
    debt_interest_rate_is_real: bool = False,
    ltv_is_failure: bool = True,
    loans: tuple[InvestmentLoan, ...] = (),
    external_cash_flow_schedule_resolver: Callable[
        [int], ExternalCashFlowSchedule | None
    ] | None = None,
) -> ResearchPlan:
    """Build a ResearchPlan whose units take horizon and policies per parameter config.

    All units are sliced from a single *canonical_trajectory*: a unit with a
    shorter horizon receives the prefix of the trajectory that the longest
    horizon would use. The trajectory is shared across the whole study and
    never independently re-loaded per horizon.

    Parameters
    ----------
    experiment_def:
        The shared source study definition (canonical trajectory reference).
    canonical_trajectory:
        The canonical dataset; shorter-horizon units are prefix slices of it.
        Ownership belongs to the planning boundary that resolved it.
    cohorts:
        Horizon-feasible cohort specifications, generated against the longest
        horizon so every cohort is feasible for every declared horizon.
    param_configs:
        The Cartesian parameter space; each configuration resolves to a
        per-unit horizon (via *horizon_resolver*) and per-unit policies (via
        *policy_resolver*).
    horizon_resolver:
        Maps a parameter configuration to its ``horizon_months``.
    policy_resolver:
        Maps a parameter configuration to the ``(allocation, withdrawal)``
        policy pair for its unit.
    target_resolver:
        Maps a parameter configuration to its ``final_value_target``
        (a ``Decimal`` fraction of initial wealth, or ``None`` when no
        final-value criterion is configured).  When ``None`` is passed,
        all units default to ``final_value_target=None``.
    interest_rate:
        Monthly interest rate for margin loan (Part 49). ``None`` when
        leverage is not configured; debt steps become no-ops.
        Used as a fallback when *interest_rate_resolver* is ``None``.
    interest_rate_resolver:
        Per-configuration interest rate resolver. When provided, each unit's
        interest rate is determined by its parameter configuration. When
        ``None``, falls back to the *interest_rate* scalar.
    interest_rate_schedule:
        Per-period interest rate schedule for FFR-based floating rates (S6.2).
        ``None`` when fixed-rate or no leverage. When provided, passed through
        to every unit (the schedule is shared across all cohorts).
    ffr_rates:
        FFR dataset as ordered (date, annual_rate) pairs. When provided
        together with *ffr_spread*, a per-cohort interest_rate_schedule is
        built automatically using the cohort's start date and horizon.
        A variable loan in *loans* gets the rates without a spread, in
        ``reference_rates``.
    ffr_spread:
        Spread to add to each FFR rate (e.g. 0.0050 for FFR + 0.50%).
        ``None`` when the loan for spending has no variable rate.
    ltv_limit:
        Loan-to-value limit for margin calls (Part 49). ``None`` when
        leverage is not configured.
    ltv_enforcement:
        Whether to enforce the LTV limit with forced liquidation.
        ``True`` (default) enforces the constraint; ``False`` observes
        LTV without enforcing (ERN Part 49 behavior).
    loan_draw_rate:
        Annual rate of initial wealth drawn as a loan each period (Part 49).
        ``None`` when leverage is not configured.

    Returns
    -------
    ResearchPlan
        A normal immutable plan; ``(cohort.start_date, parameter_config)``
        uniqueness is enforced by ``ResearchPlan`` itself.

    Notes
    -----
    Each unit's initial portfolio is materialised from
    ``experiment_def.initial_wealth`` and that unit's cohort-sliced dataset.
    There is no shared study-level portfolio: per-cohort initialisation is an
    invariant of the plan, and every unit has its own ``Portfolio`` instance.
    Datasets and FFR schedules are shared by units with the same cohort start
    date and horizon.
    """
    units: list[PlannedSimulationUnit] = []
    materialization_cache: dict[
        tuple[date, int],
        tuple[
            Dataset,
            tuple[Decimal, ...] | None,
            tuple[Decimal, ...] | None,
        ],
    ] = {}
    # Late imports keep the study builder and plan modules acyclic.
    from fbf.core.study.builder import build_initial_portfolio
    from fbf.core.study.interest_rates import build_interest_rate_schedule

    for cohort in cohorts:
        for param_config in param_configs:
            horizon_months = horizon_resolver(param_config)
            alloc_policy, withdrawal_policy = policy_resolver(param_config)
            final_value_target = (
                target_resolver(param_config) if target_resolver is not None else None
            )
            # Resolve interest rate: per-config resolver takes precedence
            if interest_rate_resolver is not None:
                unit_interest_rate = interest_rate_resolver(param_config)
            else:
                unit_interest_rate = interest_rate
            cache_key = (cohort.start_date, horizon_months)
            if cache_key not in materialization_cache:
                cohort_dataset = canonical_trajectory.slice(
                    cohort.start_date, horizon_months
                )
                unit_schedule = interest_rate_schedule
                if ffr_rates is not None and ffr_spread is not None:
                    unit_schedule = build_interest_rate_schedule(
                        ffr_rates=ffr_rates,
                        spread=ffr_spread,
                        start_date=cohort.start_date,
                        horizon_months=horizon_months,
                        lag_months=1,  # ERN Part 52: month T uses FFR from month T-1
                        inflation_adjustment=ffr_inflation_adjustment,
                        forward_fill=ffr_forward_fill,
                        forward_rate=ffr_forward_rate,
                    )
                reference_rates = None
                if ffr_rates is not None and any(
                    loan.variable_rate is not None for loan in loans
                ):
                    reference_rates = build_interest_rate_schedule(
                        ffr_rates=ffr_rates,
                        spread=Decimal("0"),
                        start_date=cohort.start_date,
                        horizon_months=horizon_months,
                        lag_months=1,
                        forward_fill=ffr_forward_fill,
                        forward_rate=ffr_forward_rate,
                    )
                materialization_cache[cache_key] = (
                    cohort_dataset,
                    unit_schedule,
                    reference_rates,
                )
            cohort_dataset, unit_schedule, reference_rates = materialization_cache[
                cache_key
            ]
            units.append(
                PlannedSimulationUnit(
                    cohort=cohort,
                    parameter_config=param_config,
                    allocation_policy=alloc_policy,
                    withdrawal_policy=withdrawal_policy,
                    initial_portfolio=build_initial_portfolio(
                        experiment_def.initial_wealth, cohort_dataset
                    ),
                    dataset=cohort_dataset,
                    horizon_months=horizon_months,
                    final_value_target=final_value_target,
                    interest_rate=unit_interest_rate,
                    interest_rate_schedule=unit_schedule,
                    reference_rates=reference_rates,
                    ltv_limit=ltv_limit,
                    ltv_enforcement=ltv_enforcement,
                    loan_draw_rate=loan_draw_rate,
                    expense_ratio=expense_ratio,
                    debt_interest_rate_is_real=debt_interest_rate_is_real,
                    ltv_is_failure=ltv_is_failure,
                    loans=loans,
                    external_cash_flow_schedule=(
                        external_cash_flow_schedule_resolver(horizon_months)
                        if external_cash_flow_schedule_resolver is not None
                        else None
                    ),
                )
            )
    return ResearchPlan(experiment_definition=experiment_def, units=tuple(units))

