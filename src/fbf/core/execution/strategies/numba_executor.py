"""Numba-accelerated executor with horizon derivation and growth-factor cache.

Executor that evaluates eligible contexts (ConstantAllocationPolicy +
FixedRealWithdrawalPolicy) using the Numba scalar kernel, reusing a
longest-horizon evaluation to derive shorter-horizon results for
prefix-consistent context families.

Growth factors depend only on (market trajectory, allocation weights) and
are cached per executor instance to eliminate redundant computation across
groups sharing the same trajectory and allocation.  Trajectory identity is
part of the cache key (a dataset-identity token), so contexts built from
different market data never share growth factors.

Every context must be handled by one of the Numba kernels; ineligible
contexts are rejected rather than delegated to another engine.

Architecture
------------
The Numba kernel computes the same scalar recurrence as the independent
Decimal oracle::

    V_0      = value(initial_portfolio @ snapshot_0)
    W_m      = V_0 * withdrawal_rate / 12         (monthly)
             = V_0 * withdrawal_rate              (annual, m % 12 == 0; else 0)
    g_m      = sum_j w_j * P_{j,m+1} / P_{j,m}   (varies by month)
    V_{m+1}  = (V_m - W_m) * g_m

Horizon derivation works by cutting the longest simulated path to the
first H months, where H is the shorter horizon.  This is valid because
all contexts in a group share identical growth factors, initial value,
withdrawal amount, and withdrawal frequency, so the shorter recurrence is an
exact prefix.

For glidepath strategies, the growth factors vary by month because the
target equity weight changes.  The equity weight sequence is precomputed
from the glidepath parameters (including the monthly or annual cadence) and
the canonical market data:

    g_m = w_m * equity_return[m] + (1 - w_m) * bond_return[m]

where w_m is the equity weight after rebalancing at month m.  Fixed-real
withdrawals use the withdrawal-first timing; escalating withdrawals keep their own
documented timing.  The two contracts are evaluated separately.

Growth-factor caching
---------------------
Growth factors are a function of (market trajectory, allocation weights)
only.  They do not depend on withdrawal rate, initial wealth, or horizon.
The cache key is (start_date, equity_allocation, dataset_token) for static
strategies, or (start_date, glidepath_params, cadence, expense_ratio,
dataset_token) for glidepath strategies.  For the ERN workload this
significantly reduces growth-factor computation.

Glidepath growth-factor cache key:
(start_date, glidepath_type, start_equity, end_equity, slope, mode,
cadence, expense_ratio, dataset_token)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Literal, cast

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.model.money import Money
from fbf.core.domain.policies import (
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    EscalatingWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
)
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.glidepath import (
    GlidepathAllocationPolicy,
    GlidepathCadence,
)
from fbf.core.execution._glidepath import (
    active_glidepath_underwater_flags,
    equity_weight_sequence,
)
from fbf.core.execution.errors import UnsupportedConfigurationError
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    ExperimentRun,
    SimulationResult,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import NoOpProfiler, Profiler
from fbf.core.execution.strategies._market_cache import GFKey, MarketCache, gf_cache_key
from fbf.core.execution.strategies._numba_results import (
    NumbaReport,
    SimulatedPath,
    contexts_by_horizon,
    derive_shorter_path,
    path_drawdown,
    store_results,
)
from fbf.core.execution.strategies.drawdown import FlowTiming, flows_from_timeline_net_cash_flows
from fbf.core.execution.strategies.eligibility import (
    _dataset_token,
    _effective_fixed_real_withdrawal_base,
    _group_key,
    _initial_portfolio_value,
    _trajectory_clusters,
    has_two_asset_coverage,
    is_constant_allocation_eligible,
)
from fbf.core.execution.strategies.numba_kernel import (
    _simulate_trajectory_buy_and_hold,
    _simulate_trajectory_constant_nominal,
    _simulate_trajectory_escalating,
    _simulate_trajectory_fixed_real,
    _simulate_trajectory_fixed_real_net_flows,
    compute_growth_factors_varying_weights_batch,
)

# Glidepath trajectory-parameter key (no dataset identity):
# (start_date, glidepath_type, start_equity, end_equity, slope, mode,
#  cadence, expense_ratio, withdrawal_rate, withdrawal_frequency,
#  initial_portfolio, effective_withdrawal_base)
GlidepathGroupKey = tuple[
    date,
    str,
    Decimal,
    Decimal,
    Decimal,
    str,
    GlidepathCadence,
    Decimal,
    Decimal,
    WithdrawalFrequency,
    object,
    Decimal,
]

# Glidepath growth-factor cache key:
# (start_date, glidepath_type, start_equity, end_equity, slope, mode,
#  cadence, expense_ratio, dataset_token)
GlidepathGFKey = tuple[
    date, str, Decimal, Decimal, Decimal, str, GlidepathCadence, Decimal, int
]

# Glidepath + escalating trajectory key (no dataset identity):
# (start_date, glidepath_type, start_equity, end_equity, slope, mode,
#  cadence, expense_ratio, withdrawal_rate, escalation_rate, frequency,
#  initial_portfolio)
GlidepathEscalatingGroupKey = tuple[
    date,
    str,
    Decimal,
    Decimal,
    Decimal,
    str,
    GlidepathCadence,
    Decimal,
    Decimal,
    Decimal,
    WithdrawalFrequency,
    object,
]


def _initial_value_equals_wealth(context: SimulationContext) -> bool:
    """Return True when the kernel receives equal float64 initial values.

    The Numba trajectories derive their withdrawal base from the initial
    portfolio value (``v0``) whereas the withdrawal policies derive it from
    ``context.initial_wealth``.  Sharing one evaluated path, and omitting
    ``initial_wealth`` from the trajectory key, therefore requires the two to
    agree at the precision used by the kernel.  Both values are converted to
    float64 inside the kernels, so equality is checked there: Decimal division
    in ``build_initial_portfolio`` can leave a negligible representation
    difference even when the float64 values are identical.  Contexts whose
    float64 values differ are still rejected.
    """
    snapshot = context.dataset[0]
    value = Decimal("0")
    for holding in context.initial_portfolio.holdings:
        price = snapshot.index_levels.get(holding.asset_class)
        if price is None:
            return False
        value += holding.units * price
    return float(value) == float(context.initial_wealth.amount)


def _is_constant_nominal_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can use the Numba executor for constant nominal withdrawal.

    Eligibility criteria: ConstantAllocationPolicy + ConstantWithdrawalPolicy,
    monthly frequency, sufficient dataset, two-asset portfolio.
    """
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, ConstantAllocationPolicy):
        return False
    if context.allocation_policy.allocations is not None:
        # Explicit N-asset allocations are only supported by the fixed-real
        # fixed-real path; constant-nominal rejects them.
        return False
    if not isinstance(context.withdrawal_policy, ConstantWithdrawalPolicy):
        return False
    if context.withdrawal_policy.frequency is not WithdrawalFrequency.MONTHLY:
        return False
    return has_two_asset_coverage(context)


def _is_escalating_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can use the Numba executor for escalating withdrawal.

    Eligibility criteria: ConstantAllocationPolicy + EscalatingWithdrawalPolicy,
    sufficient dataset, two-asset portfolio.
    """
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, ConstantAllocationPolicy):
        return False
    if context.allocation_policy.allocations is not None:
        # Explicit N-asset allocations are only supported by the fixed-real
        # fixed-real path; escalating rejects them.
        return False
    if not isinstance(context.withdrawal_policy, EscalatingWithdrawalPolicy):
        return False
    return has_two_asset_coverage(context) and _initial_value_equals_wealth(context)


def _is_glidepath_escalating_eligible(context: SimulationContext) -> bool:
    """Return True for a glidepath allocation with escalating withdrawals.

    The combined capability uses the documented escalating-withdrawal timing
    (withdrawal before growth, no growth after the final withdrawal) while the
    glidepath target weight advances according to its own cadence.  It is a
    separate contract from the fixed-real glidepath path.
    """
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, GlidepathAllocationPolicy):
        return False
    if not isinstance(context.withdrawal_policy, EscalatingWithdrawalPolicy):
        return False
    return has_two_asset_coverage(context) and _initial_value_equals_wealth(context)


def _is_glidepath_eligible(context: SimulationContext) -> bool:
    """Return True when *context* is a glidepath strategy eligible for Numba.

    Glidepath eligibility requires:
    - GlidepathAllocationPolicy (passive or active)
    - FixedRealWithdrawalPolicy with monthly or annual frequency
    - Sufficient dataset (horizon months of prices)
    - Two-asset portfolio (equity + bond)
    """
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, GlidepathAllocationPolicy):
        return False
    if not isinstance(context.withdrawal_policy, FixedRealWithdrawalPolicy):
        return False
    return has_two_asset_coverage(context) and _initial_value_equals_wealth(context)


def _is_buy_and_hold_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can use the Numba buy-and-hold kernel.

    Eligibility requires the buy-and-hold allocation policy (no periodic
    rebalancing), a monthly constant-real withdrawal policy, a sufficient
    dataset, and a two-asset (equity + bond) portfolio.  Expense ratios use the
    additive convention (``blended_return - fee/12``) inside the kernel; the
    legacy buy-and-hold fee path was removed, so there is no stale-base
    correction to reproduce.

    The withdrawal base is the value-independent initial portfolio value
    (``v0``) while the withdrawal amount is derived from ``initial_wealth``;
    the two must agree in float64 (see ``_initial_value_equals_wealth``).
    """
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, BuyAndHoldAllocationPolicy):
        return False
    if not isinstance(context.withdrawal_policy, FixedRealWithdrawalPolicy):
        return False
    if context.withdrawal_policy.frequency is not WithdrawalFrequency.MONTHLY:
        return False
    return has_two_asset_coverage(context) and _initial_value_equals_wealth(context)


def _is_fixed_real_glidepath_eligible(context: SimulationContext) -> bool:
    """Return True for a fixed-real glidepath whose base equals ``v0``."""
    return _is_glidepath_eligible(context) and _initial_value_equals_wealth(context)


@dataclass(frozen=True)
class _Family:
    """One generic policy family: who belongs to it and how it is simulated.

    ``growth`` says which growth factors must exist before ``simulate`` runs;
    buy and hold computes its per-asset factors on demand.
    """

    name: str
    is_eligible: Callable[[SimulationContext], bool]
    group_key: Callable[[SimulationContext], tuple[object, ...]]
    growth: Literal["static", "glidepath", "none"]
    simulate: Callable[[NumbaSimulationExecutor, SimulationContext, int], SimulatedPath]


def _admitted_family(context: SimulationContext) -> _Family | None:
    """Return the first family that admits *context*, or None.

    Debt and LTV fields belong to the dedicated Part 49/52 executors; the
    generic kernels would ignore them, so contexts that set them are rejected.
    """
    if context.loan_draw_rate is not None or context.ltv_limit is not None:
        return None
    return next((family for family in _FAMILIES if family.is_eligible(context)), None)


def is_numba_context_eligible(context: SimulationContext) -> bool:
    """Return True when the generic Numba executor can run *context* itself.

    This is the admission predicate for an explicit ``FAST`` request.  It
    requires one of the generic Numba policy families and rejects context
    features that the generic kernels do not model.

    Every fixed-real constant-allocation context uses the withdrawal-first recurrence.
    The final-value target is an evaluation dimension and does not affect
    admission or the simulated path.  Fixed-real contexts use ``v0`` as their
    explicit starting value and do not require it to equal ``initial_wealth``.
    """
    return _admitted_family(context) is not None


def _buy_and_hold_group_key(context: SimulationContext) -> tuple[object, ...]:
    """Trajectory key for buy-and-hold, fixed-real contexts.

    The path depends on the market trajectory (``start_date`` + dataset),
    the target equity allocation, the withdrawal rate, the expense ratio, the
    initial portfolio, and the effective withdrawal base.  The default base is
    ``initial_wealth``; eligible contexts require it to equal ``v0``.  An
    explicit override must split the group.  Dataset identity is enforced
    separately by the identity-prefix clustering.
    """
    allocation = cast(BuyAndHoldAllocationPolicy, context.allocation_policy)
    withdrawal = cast(FixedRealWithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
        allocation.equity_allocation,
        withdrawal.withdrawal_rate,
        context.expense_ratio or Decimal("0"),
        context.initial_portfolio,
        _effective_fixed_real_withdrawal_base(
            context, context.initial_wealth.amount
        ),
    )


def _constant_nominal_group_key(context: SimulationContext) -> tuple[object, ...]:
    """Trajectory key for constant nominal withdrawal: excludes initial_wealth.

    For ConstantWithdrawalPolicy, the withdrawal amount scales with the
    current portfolio value, not the initial wealth.  Therefore, contexts
    with different initial_wealth but same trajectory parameters can share
    the same growth-factor computation.  The FV check is applied per-target
    after the path is evaluated.  The expense ratio is part of the key because
    fees are embedded in the growth factors.
    """
    allocation = cast(ConstantAllocationPolicy, context.allocation_policy)
    withdrawal = cast(ConstantWithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
        allocation.equity_allocation,
        context.expense_ratio or Decimal("0"),
        withdrawal.withdrawal_rate,
        context.initial_portfolio,
    )


def _escalating_group_key(context: SimulationContext) -> tuple[object, ...]:
    """Trajectory key for escalating withdrawal: excludes initial_wealth.

    The withdrawal base is the value-independent initial portfolio value
    (``v0``), escalated by ``(1 + escalation_rate) ** (m // 12)``.  Contexts
    that share the trajectory parameters, withdrawal rate, escalation rate,
    cadence, and initial portfolio therefore share one evaluated path; the FV
    check is applied per-target afterwards.  ``initial_wealth`` does not enter
    the kernel, so it is excluded (matching ``_constant_nominal_group_key``).
    The expense ratio is included because fees are embedded in the growth
    factors.
    """
    allocation = cast(ConstantAllocationPolicy, context.allocation_policy)
    withdrawal = cast(EscalatingWithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
        allocation.equity_allocation,
        context.expense_ratio or Decimal("0"),
        withdrawal.withdrawal_rate,
        withdrawal.escalation_rate,
        withdrawal.frequency,
        context.initial_portfolio,
    )


def _glidepath_group_key(context: SimulationContext) -> GlidepathGroupKey:
    """Trajectory-parameter key for fixed-real glidepath contexts.

    Withdrawal rate and frequency, cadence, expense ratio, the initial
    portfolio, and the effective withdrawal base are part of the key: contexts
    that differ in any of them cannot share one evaluated trajectory.  Dataset
    identity is enforced separately by the identity-prefix guard.
    """
    allocation = cast(GlidepathAllocationPolicy, context.allocation_policy)
    withdrawal = cast(FixedRealWithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
        "glidepath",
        allocation.start_equity,
        allocation.end_equity,
        allocation.slope,
        allocation.mode,
        allocation.cadence,
        context.expense_ratio or Decimal("0"),
        withdrawal.withdrawal_rate,
        withdrawal.frequency,
        context.initial_portfolio,
        _effective_fixed_real_withdrawal_base(
            context, context.initial_wealth.amount
        ),
    )


def _glidepath_escalating_group_key(
    context: SimulationContext,
) -> GlidepathEscalatingGroupKey:
    """Trajectory-parameter key for glidepath + escalating contexts.

    The withdrawal base is the value-independent initial portfolio value
    (``v0``), so ``initial_wealth`` is excluded; the FV check is applied per
    context afterwards.  Withdrawal cadence and escalation rate must match,
    as must the glidepath cadence and expense ratio.
    """
    allocation = cast(GlidepathAllocationPolicy, context.allocation_policy)
    withdrawal = cast(EscalatingWithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
        "glidepath-escalating",
        allocation.start_equity,
        allocation.end_equity,
        allocation.slope,
        allocation.mode,
        allocation.cadence,
        context.expense_ratio or Decimal("0"),
        withdrawal.withdrawal_rate,
        withdrawal.escalation_rate,
        withdrawal.frequency,
        context.initial_portfolio,
    )


def _glidepath_gf_cache_key(context: SimulationContext) -> GlidepathGFKey:
    """Cache key for glidepath growth factors.

    Growth factors depend on the market trajectory, the glidepath weight
    sequence, and the additive fee.  Withdrawal parameters do not enter the
    key, so fixed-real and escalating contexts may share them.  The dataset
    token keeps contexts built from different data from sharing growth factors.
    """
    allocation = cast(GlidepathAllocationPolicy, context.allocation_policy)
    return (
        context.start_date,
        "glidepath",
        allocation.start_equity,
        allocation.end_equity,
        allocation.slope,
        allocation.mode,
        allocation.cadence,
        context.expense_ratio or Decimal("0"),
        _dataset_token(context),
    )


class NumbaSimulationExecutor(SimulationExecutor):
    """Numba-accelerated executor with horizon derivation and GF cache.

    Contexts sharing the same cohort start date, initial wealth, initial
    portfolio, allocation weights and withdrawal rate are evaluated together:
    the longest horizon is run once through the Numba kernel and every
    shorter horizon is derived from that path's prefix.  Grouping is further
    split into identity-prefix clusters so a derived context only ever reuses a
    trajectory whose snapshots are the very same objects (see
    ``eligibility._trajectory_clusters``).

    Growth factors are cached by
    (start_date, equity_allocation, dataset_token), so computation is shared
    across groups with the same trajectory and allocation but differing in
    withdrawal rate, while contexts built from different market data never
    share growth factors.

    For glidepath strategies, growth factors are cached by
    (start_date, glidepath_type, start_equity, end_equity, slope, mode,
    dataset_token).  An optional shared glidepath GF cache can be provided to
    persist growth factors across multiple executor invocations (e.g., across
    bisection steps).

    Every context must be eligible for one of the Numba kernels.  An ineligible
    context raises ``UnsupportedConfigurationError``; there is no fallback
    execution engine.

    Advertises ``processes_whole_definition = True`` so progress wrappers
    pass the full definition through unchanged (preserving group-level
    optimisation).
    """

    processes_whole_definition = True

    def __init__(
        self,
        profiler: Profiler | None = None,
        glidepath_gf_cache: (
            dict[GlidepathGFKey, NDArray[np.float64]] | None
        ) = None,
        materialize_timeline: bool = False,
    ) -> None:
        self._profiler = profiler or NoOpProfiler()
        self._materialize_timeline = materialize_timeline
        self._last_report: NumbaReport | None = None
        self._glidepath_gf_cache: dict[GlidepathGFKey, NDArray[np.float64]] = {}
        self._shared_glidepath_gf_cache = glidepath_gf_cache
        self._market = MarketCache()

    @property
    def report(self) -> NumbaReport | None:
        """Return the report recorded by the most recent ``execute`` call."""
        return self._last_report

    @property
    def gf_cache(self) -> dict[GFKey, NDArray[np.float64]]:
        """Return the current growth-factor cache (read-only for inspection)."""
        return self._market.static_growth

    def execute(self, definition: EngineExperimentDefinition) -> ExperimentRun:
        profiler = self._profiler
        contexts = definition.simulation_contexts
        self._market.retain(contexts)

        # --- Pass 1: group contexts by trajectory parameters, then split each
        # group into clusters whose datasets are identity prefixes of one another.
        # Contexts built from different data never derive from one another.
        profiler.start("numba_grouping")
        groups: dict[tuple[object, ...], tuple[_Family, list[SimulationContext]]] = {}
        for context in contexts:
            family = _admitted_family(context)
            if family is None:
                raise UnsupportedConfigurationError(
                    "Numba execution cannot run this plan: a context is not "
                    "supported by the generic Numba kernels; fixed-real "
                    "constant-allocation and glidepath withdrawals support "
                    "monthly or annual frequency, while constant-nominal and "
                    "buy-and-hold withdrawals require monthly frequency "
                    f"(cohort={context.cohort!r}, "
                    f"start_date={context.start_date.isoformat()!r})."
                )
            key = (family.name, family.group_key(context))
            groups.setdefault(key, (family, []))[1].append(context)
        profiler.stop("numba_grouping")

        prefix_memo: dict[tuple[int, int], bool] = {}
        clusters = [
            (family, cluster)
            for family, group in groups.values()
            for cluster in _trajectory_clusters(group, prefix_memo)
        ]

        # --- Pass 2: precompute growth factors up to each cluster's longest horizon.
        profiler.start("numba_growth_factors_static")
        gf_hits = 0
        gf_misses = 0
        for family, cluster in clusters:
            if family.growth == "static":
                if self._market.ensure_static_growth(cluster[0], cluster[0].horizon_months):
                    gf_hits += 1
                else:
                    gf_misses += 1
        profiler.stop("numba_growth_factors_static")

        profiler.start("numba_growth_factors_glidepath")
        for family, cluster in clusters:
            if family.growth == "glidepath":
                if self._ensure_glidepath_growth(
                    cluster[0], cluster[0].horizon_months
                ):
                    gf_hits += 1
                else:
                    gf_misses += 1
        profiler.stop("numba_growth_factors_glidepath")

        # --- Pass 3: run the kernel once per cluster at its longest horizon
        # and derive every shorter horizon from that path.
        profiler.start("numba_kernel_execution")
        results: dict[int, SimulationResult] = {}
        derived = 0
        month_work = 0
        longest_path_evaluations = 0
        for family, cluster in clusters:
            representative = cluster[0]
            longest = representative.horizon_months
            longest_path_evaluations += 1
            month_work += longest
            path = family.simulate(self, representative, longest)
            drawdown = path_drawdown(path)
            for horizon, horizon_contexts in contexts_by_horizon(cluster).items():
                if horizon == longest:
                    horizon_path, horizon_drawdown = path, drawdown
                else:
                    horizon_path, horizon_drawdown = derive_shorter_path(
                        path, drawdown, horizon
                    )
                derived += store_results(
                    horizon_contexts,
                    horizon_path,
                    horizon_drawdown,
                    materialize_timeline=self._materialize_timeline,
                    results=results,
                )
        profiler.stop("numba_kernel_execution")

        profiler.start("numba_assembly")
        ordered_results = tuple(results[id(context)] for context in contexts)
        profiler.stop("numba_assembly")

        self._last_report = NumbaReport(
            logical_units=len(contexts),
            groups=len(clusters),
            longest_path_evaluations=longest_path_evaluations,
            derived_results=derived - longest_path_evaluations,
            independent_evaluations=0,
            month_work=month_work,
            gf_cache_hits=gf_hits,
            gf_cache_misses=gf_misses,
        )

        profiler.record("numba_groups", len(clusters))
        profiler.record("numba_derived", derived)
        profiler.record("numba_independent", 0)
        profiler.record("numba_month_work", month_work)
        profiler.record("numba_gf_cache_hits", gf_hits)
        profiler.record("numba_gf_cache_misses", gf_misses)

        return ExperimentRun(definition=definition, simulation_results=ordered_results)

    def _ensure_glidepath_growth(
        self, context: SimulationContext, months: int
    ) -> bool:
        """Ensure glidepath growth factors exist; return whether cached.

        The cache shared by the caller, when present, persists across executors
        (for example across bisection steps) and is consulted first.
        """
        key = _glidepath_gf_cache_key(context)
        shared = self._shared_glidepath_gf_cache
        for cache in (shared, self._glidepath_gf_cache):
            cached = None if cache is None else cache.get(key)
            if cached is not None and len(cached) >= months:
                self._glidepath_gf_cache[key] = cached
                return True

        weights = np.array(
            [float(weight) for weight in _glidepath_weights(context, months)],
            dtype=np.float64,
        )
        equity, bond = self._market.equity_and_bond_prices(context)
        growth = compute_growth_factors_varying_weights_batch(
            weights[None, :],
            equity[None, :],
            bond[None, :],
            months,
            float(context.expense_ratio or Decimal("0")),
        )[0]
        self._glidepath_gf_cache[key] = growth
        if shared is not None:
            shared[key] = growth
        return False

    def _simulate_static(self, context: SimulationContext, horizon: int) -> SimulatedPath:
        """Simulate a constant allocation with fixed-real withdrawals.

        ``success`` is the actual trajectory verdict.  The month the trajectory
        reaches zero is taken from the trajectory itself and never inferred from
        an SCR rate, because the withdrawal base need not equal ``v0``.
        """
        v0 = _initial_portfolio_value(context)
        withdrawal, interval = _fixed_real_withdrawal(context, v0)
        growth = self._market.static_growth[gf_cache_key(context)]
        schedule = context.external_cash_flow_schedule
        if schedule is None:
            return _fixed_real_path(
                growth, float(v0), withdrawal, horizon, interval
            )

        periods = horizon - 1
        values = np.empty(horizon, dtype=np.float64)
        final_value, _, fail_period, _ = _simulate_trajectory_fixed_real_net_flows(
            growth[:periods],
            float(v0),
            withdrawal,
            schedule.start_period,
            schedule.end_period,
            float(schedule.monthly_amount.amount),
            periods,
            values,
            interval,
        )
        path = _fixed_real_result(
            values, final_value, fail_period, withdrawal, interval
        )
        currency = context.initial_wealth.currency
        net_cash_flows = [Money(Decimal("0"), currency)]
        net_cash_flows.extend(
            Money(amount, currency) - schedule.amount_at(period)
            for period, amount in enumerate(path.withdrawal_amounts[1:])
        )
        flows = flows_from_timeline_net_cash_flows(net_cash_flows)
        return replace(
            path, net_cash_flows=net_cash_flows, flows=np.array(flows, dtype=np.float64)
        )

    def _simulate_glidepath(self, context: SimulationContext, horizon: int) -> SimulatedPath:
        """Simulate a glidepath with fixed-real withdrawals.

        Active advancement uses the nominal equity index and its peak since the
        cohort's first snapshot. Passive advancement follows its cadence.
        """
        withdrawal, interval = _fixed_real_withdrawal(
            context, context.initial_wealth.amount
        )
        path = _fixed_real_path(
            self._glidepath_gf_cache[_glidepath_gf_cache_key(context)],
            float(_initial_portfolio_value(context)),
            withdrawal,
            horizon,
            interval,
        )
        if not self._materialize_timeline:
            return path
        # Month 0 is the pre-retirement base row.  The weight applied to the
        # return from month j-1 to month j is entry j-1, so the timeline shows the
        # initial weight at month 0 and shifts the sequence by one month after it.
        weights = _glidepath_weights(context, max(horizon - 1, 1))
        return replace(path, target_equity_weights=[weights[0], *weights])

    def _simulate_constant_nominal(
        self, context: SimulationContext, horizon: int
    ) -> SimulatedPath:
        """Simulate withdrawals proportional to the current portfolio value."""
        rate = float(cast(ConstantWithdrawalPolicy, context.withdrawal_policy).withdrawal_rate)
        values = np.empty(horizon, dtype=np.float64)
        final_value, _, fail_month, _ = _simulate_trajectory_constant_nominal(
            self._market.static_growth[gf_cache_key(context)][:horizon],
            float(_initial_portfolio_value(context)),
            rate,
            horizon,
            values,
        )
        # The kernel records post-withdrawal values, so the amount withdrawn is
        # recovered from them.
        rate_monthly = Decimal(str(rate)) / Decimal("12")
        factor = Decimal("1") - rate_monthly

        def withdrawals(months: int) -> tuple[list[Decimal], NDArray[np.float64]]:
            amounts = [Decimal(str(value)) for value in values[:months].tolist()]
            if factor != Decimal("0"):
                amounts = [post * rate_monthly / factor for post in amounts]
            return amounts, np.array(amounts, dtype=np.float64)

        return _monthly_path(values, final_value, fail_month, withdrawals)

    def _simulate_escalating(self, context: SimulationContext, horizon: int) -> SimulatedPath:
        """Simulate escalating withdrawals with a constant allocation."""
        growth = self._market.static_growth[gf_cache_key(context)]
        return _escalating_path(growth, context, horizon)

    def _simulate_glidepath_escalating(
        self, context: SimulationContext, horizon: int
    ) -> SimulatedPath:
        """Simulate escalating withdrawals with a glidepath.

        The target weight advances according to the glidepath cadence, and the
        portfolio is rebalanced to it before each month's growth.
        """
        growth = self._glidepath_gf_cache[_glidepath_gf_cache_key(context)]
        path = _escalating_path(growth, context, horizon)
        if not self._materialize_timeline:
            return path
        return replace(path, target_equity_weights=_glidepath_weights(context, horizon))

    def _simulate_buy_and_hold(self, context: SimulationContext, horizon: int) -> SimulatedPath:
        """Simulate a never-rebalanced portfolio with fixed-real withdrawals."""
        allocation = cast(BuyAndHoldAllocationPolicy, context.allocation_policy)
        withdrawal, _ = _fixed_real_withdrawal(
            context, context.initial_wealth.amount
        )
        equity_growth, bond_growth = self._market.buy_and_hold_growth(context)
        values = np.empty(horizon, dtype=np.float64)
        weights = np.empty(horizon, dtype=np.float64) if self._materialize_timeline else None
        final_value, _, fail_month, _ = _simulate_trajectory_buy_and_hold(
            equity_growth[:horizon],
            bond_growth[:horizon],
            float(_initial_portfolio_value(context)),
            float(allocation.equity_allocation),
            withdrawal,
            horizon,
            float(context.expense_ratio or Decimal("0")),
            values,
            weights,
        )
        amount = Decimal(str(withdrawal))
        path = _monthly_path(
            values,
            final_value,
            fail_month,
            lambda months: ([amount] * months, np.full(months, withdrawal, dtype=np.float64)),
        )
        return replace(path, actual_equity_weights=weights)


def _glidepath_weights(context: SimulationContext, months: int) -> list[Decimal]:
    """Return the target equity weights of the first *months* months."""
    policy = cast(GlidepathAllocationPolicy, context.allocation_policy)
    return equity_weight_sequence(
        policy,
        active_glidepath_underwater_flags(context.dataset, months)
        if policy.mode == "active"
        else (),
        months,
    )


def _fixed_real_withdrawal(
    context: SimulationContext, default_base: Decimal
) -> tuple[float, int]:
    """Return the constant real withdrawal amount and its period interval."""
    policy = cast(FixedRealWithdrawalPolicy, context.withdrawal_policy)
    base = _effective_fixed_real_withdrawal_base(context, default_base)
    if policy.frequency is WithdrawalFrequency.ANNUAL:
        return float(base) * float(policy.withdrawal_rate), 12
    return float(base) * float(policy.withdrawal_rate) / 12.0, 1


def _fixed_real_path(
    growth: NDArray[np.float64],
    v0: float,
    withdrawal: float,
    horizon: int,
    withdrawal_interval: int,
) -> SimulatedPath:
    """Run the withdrawal-first recurrence for *horizon* monthly snapshots."""
    periods = horizon - 1
    values = np.empty(horizon, dtype=np.float64)
    final_value, _, fail_period, _ = _simulate_trajectory_fixed_real(
        growth[:periods],
        v0,
        withdrawal,
        periods,
        values,
        withdrawal_interval,
    )
    return _fixed_real_result(
        values, final_value, fail_period, withdrawal, withdrawal_interval
    )


def _fixed_real_result(
    values: NDArray[np.float64],
    final_value: float,
    fail_period: int,
    withdrawal: float,
    withdrawal_interval: int,
) -> SimulatedPath:
    """Interpret the output of a fixed-real kernel.

    The horizon includes the pre-retirement snapshot, so there are
    ``horizon - 1`` withdrawal and return periods.  Each period withdraws its
    due amount before growth and the last return is compounded.  Month 0 has no
    withdrawal, and the reported failure month is the 0-based period index plus
    one.  A withdrawal is due when ``period % withdrawal_interval == 0``.
    """
    horizon = len(values)
    failure_month = fail_period + 1 if 0 <= fail_period < horizon - 1 else None
    months = horizon if failure_month is None else failure_month
    due_months = range(1, months, withdrawal_interval)
    flows = np.zeros(months, dtype=np.float64)
    flows[1::withdrawal_interval] = -withdrawal
    withdrawal_amounts = [Decimal("0")] * months
    withdrawal_amounts[1::withdrawal_interval] = [Decimal(str(withdrawal))] * len(due_months)
    return SimulatedPath(
        values=values,
        final_value=final_value if failure_month is None else 0.0,
        failure_month=failure_month,
        failure_state=None if failure_month is None else "depleted",
        months_simulated=months,
        withdrawal_amounts=withdrawal_amounts,
        flows=flows,
        flow_timing=FlowTiming.BEGINNING,
    )


def _escalating_path(
    growth: NDArray[np.float64], context: SimulationContext, horizon: int
) -> SimulatedPath:
    """Run the escalating kernel: withdraw before growth, none after the last one."""
    policy = cast(EscalatingWithdrawalPolicy, context.withdrawal_policy)
    v0 = float(_initial_portfolio_value(context))
    rate = float(policy.withdrawal_rate)
    escalation = float(policy.escalation_rate)
    annual = policy.frequency is WithdrawalFrequency.ANNUAL
    values = np.empty(horizon, dtype=np.float64)
    final_value, _, fail_month, _ = _simulate_trajectory_escalating(
        growth[:horizon], v0, rate, escalation, horizon, annual, values
    )
    base = Decimal(str(v0)) * Decimal(str(rate))
    factor = Decimal("1") + Decimal(str(escalation))

    def withdrawals(months: int) -> tuple[list[Decimal], NDArray[np.float64]]:
        years = -(-months // 12)
        yearly = [base * factor**year for year in range(years)]
        by_month = np.zeros((years, 12), dtype=np.float64)
        amounts: list[Decimal] = []
        if annual:
            by_month[:, 0] = [float(amount) for amount in yearly]
            for amount in yearly:
                amounts += [amount, *[Decimal("0")] * 11]
        else:
            yearly = [amount / Decimal("12") for amount in yearly]
            by_month.T[:] = [float(amount) for amount in yearly]
            for amount in yearly:
                amounts += [amount] * 12
        return amounts[:months], by_month.reshape(-1)[:months]

    return _monthly_path(values, final_value, fail_month, withdrawals)


def _monthly_path(
    values: NDArray[np.float64],
    final_value: float,
    fail_month: int,
    withdrawals: Callable[[int], tuple[list[Decimal], NDArray[np.float64]]],
) -> SimulatedPath:
    """Interpret the output of a kernel that withdraws from month 0 onwards.

    ``withdrawals`` returns the amounts of the first months, as ``Decimal`` and as ``float``.
    """
    failed = 0 <= fail_month < len(values)
    months = fail_month if failed else len(values)
    amounts, float_amounts = withdrawals(months)
    return SimulatedPath(
        values=values,
        final_value=0.0 if failed else final_value,
        failure_month=fail_month if failed else None,
        failure_state="depleted" if failed else None,
        months_simulated=months,
        withdrawal_amounts=amounts,
        flows=-float_amounts,
        flow_timing=FlowTiming.END,
    )


# Order is precedence: the first family that admits a context runs it.
_FAMILIES = (
    _Family(
        "constant",
        is_constant_allocation_eligible,
        _group_key,
        "static",
        NumbaSimulationExecutor._simulate_static,
    ),
    _Family(
        "constant-nominal",
        _is_constant_nominal_eligible,
        _constant_nominal_group_key,
        "static",
        NumbaSimulationExecutor._simulate_constant_nominal,
    ),
    _Family(
        "escalating",
        _is_escalating_eligible,
        _escalating_group_key,
        "static",
        NumbaSimulationExecutor._simulate_escalating,
    ),
    _Family(
        "glidepath-escalating",
        _is_glidepath_escalating_eligible,
        _glidepath_escalating_group_key,
        "glidepath",
        NumbaSimulationExecutor._simulate_glidepath_escalating,
    ),
    _Family(
        "buy-and-hold",
        _is_buy_and_hold_eligible,
        _buy_and_hold_group_key,
        "none",
        NumbaSimulationExecutor._simulate_buy_and_hold,
    ),
    _Family(
        "glidepath",
        _is_fixed_real_glidepath_eligible,
        _glidepath_group_key,
        "glidepath",
        NumbaSimulationExecutor._simulate_glidepath,
    ),
)
