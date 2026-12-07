"""Experiment E research adapter — ERN Part 20 deterministic case study.

This module implements the Experiment E composition in the research layer,
using only the generic core capabilities implemented in Phases 1–3.

Experiment E is a 10-year deterministic mechanical case study from
ERN Part 20 Tables 01/05. It defines four trajectories:

1. Bear→Bull, Static 80% equity
2. Bear→Bull, 70→90% annual glidepath
3. Bull→Bear, Static 80% equity
4. Bull→Bear, 70→90% annual glidepath

All Experiment E-specific configuration lives here. No generic execution
mechanisms are introduced; the adapter composes existing core capabilities.

The published case study is specified with annual returns.  Experiment E
therefore realizes each annual return in the final month of its twelve-month
block and uses zero returns for the other eleven months.  This is an
implementation adapter for the published annual table, not an observed
historical monthly return series.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fbf.core.datasets import build_prescribed_dataset
from fbf.core.domain.model.allocation import AllocationTarget
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.return_sequence import ReturnSequence
from fbf.core.domain.policies import (
    ConstantAllocationPolicy,
    EscalatingWithdrawalPolicy,
    GlidepathAllocationPolicy,
    GlidepathCadence,
)
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.execution import (
    DeterministicResult,
    DeterministicTrajectory,
    execute_deterministic_trajectory,
)
from fbf.core.execution.pipeline.schedule import StepCadence

__all__ = [
    "ExperimentECase",
    "ExperimentEResult",
    "build_experiment_e_trajectories",
    "execute_experiment_e",
]


# ---------------------------------------------------------------------------
# Experiment E Return Sequences (Article Tables 01/05)
# ---------------------------------------------------------------------------

# Bear→Bull annual returns from Article Table 01
_BEAR_BULL_ANNUAL_EQUITY = (
    Decimal("-0.30"),  # Year 1
    Decimal("-0.05"),  # Year 2
    Decimal("0.20"),  # Year 3
    Decimal("0.15"),  # Year 4
    Decimal("0.10"),  # Year 5
    Decimal("0.10"),  # Year 6
    Decimal("0.10"),  # Year 7
    Decimal("0.10"),  # Year 8
    Decimal("0.10"),  # Year 9
    Decimal("0.10"),  # Year 10
)

_BEAR_BULL_ANNUAL_BONDS = (
    Decimal("0.08"),  # Year 1
    Decimal("0.05"),  # Year 2
    Decimal("-0.01"),  # Year 3
    Decimal("0.01"),  # Year 4
    Decimal("0.02"),  # Year 5
    Decimal("0.02"),  # Year 6
    Decimal("0.02"),  # Year 7
    Decimal("0.02"),  # Year 8
    Decimal("0.02"),  # Year 9
    Decimal("0.02"),  # Year 10
)


def _expand_annual_returns_year_end(
    annual_returns: tuple[Decimal, ...],
) -> tuple[Decimal, ...]:
    """Expand annual returns into year-end monthly realization blocks.

    Each annual return is placed in the twelfth month of its block.  The first
    eleven months of the block are zero-return months.  This models the annual
    source table; it is not an observed historical monthly series.
    """
    if len(annual_returns) != 10:
        raise ValueError(f"Expected 10 annual returns, got {len(annual_returns)}")

    monthly: list[Decimal] = []
    for annual_return in annual_returns:
        monthly.extend([Decimal("0")] * 11)
        monthly.append(annual_return)
    return tuple(monthly)


def _build_year_end_return_sequence(
    annual_equity: tuple[Decimal, ...],
    annual_bonds: tuple[Decimal, ...],
    name: str,
) -> ReturnSequence:
    """Build a prescribed sequence with annual returns realized at year end."""
    return ReturnSequence(
        equity_returns=_expand_annual_returns_year_end(annual_equity),
        bond_returns=_expand_annual_returns_year_end(annual_bonds),
        start_date=date(1929, 9, 1),
        name=name,
    )


def build_ern_table01_return_sequence() -> ReturnSequence:
    """Build the Bear→Bull ReturnSequence from ERN Table 01.

    Expands the 10 annual returns to 120 monthly values by realizing each
    annual return in the final month of its twelve-month block.  The other
    eleven months in each block are zero-return months.

    The start date is 1929-09-01 (matching the article's 1929 start).

    Returns
    -------
    ReturnSequence
        120 monthly equity and bond values for the Bear→Bull scenario.
    """
    return _build_year_end_return_sequence(
        _BEAR_BULL_ANNUAL_EQUITY,
        _BEAR_BULL_ANNUAL_BONDS,
        "ERN_Table01_BearBull",
    )


def _build_bull_bear_return_sequence() -> ReturnSequence:
    """Build the Bull→Bear sequence from the reversed annual source.

    Reversing the annual source before year-end expansion preserves the
    published annual ordering.  Reversing the expanded monthly values would
    move each return to the first month of its block instead.
    """
    return _build_year_end_return_sequence(
        tuple(reversed(_BEAR_BULL_ANNUAL_EQUITY)),
        tuple(reversed(_BEAR_BULL_ANNUAL_BONDS)),
        "ERN_Table01_BearBull_reversed",
    )


# ---------------------------------------------------------------------------
# Experiment E Configuration Constants
# ---------------------------------------------------------------------------

_EXPERIMENT_E_INITIAL_WEALTH = Money(Decimal("1000000"), Currency.EUR)
_EXPERIMENT_E_HORIZON_MONTHS = 120
# Zero fee is the Experiment E table-reproduction convention.  It does not
# change the general Part 20 expense ratio or A-D methodology.
_EXPERIMENT_E_EXPENSE_RATIO = Decimal("0")

# Initial allocations
_STATIC_80_INITIAL_ALLOCATION = AllocationTarget(
    weights={
        AssetClass(id="equity", name="", description=""): Decimal("0.80"),
        AssetClass(id="bond", name="", description=""): Decimal("0.20"),
    }
)

_GLIDEPATH_70_90_INITIAL_ALLOCATION = AllocationTarget(
    weights={
        AssetClass(id="equity", name="", description=""): Decimal("0.70"),
        AssetClass(id="bond", name="", description=""): Decimal("0.30"),
    }
)

# Withdrawal policy: 3.5% initial, 2% annual escalation, annual frequency
_EXPERIMENT_E_WITHDRAWAL = EscalatingWithdrawalPolicy(
    withdrawal_rate=Decimal("0.035"),
    escalation_rate=Decimal("0.02"),
    frequency=WithdrawalFrequency.ANNUAL,
)

# Annual rebalance cadence
_EXPERIMENT_E_REBALANCE_CADENCE = StepCadence.ANNUAL


# ---------------------------------------------------------------------------
# Experiment E Trajectory Construction
# ---------------------------------------------------------------------------


def build_experiment_e_trajectories() -> list[DeterministicTrajectory]:
    """Build the four Experiment E deterministic trajectories.

    Returns the four cases:
    1. Bear→Bull, Static 80%
    2. Bear→Bull, 70→90% annual glidepath
    3. Bull→Bear, Static 80%
    4. Bull→Bear, 70→90% annual glidepath

    Each trajectory uses the Experiment E parameters:
    - $1M initial wealth
    - 3.5% initial withdrawal, 2% annual escalation
    - Annual withdrawal frequency
    - Annual rebalance
    - 10-year horizon (120 months)
    - Zero expense ratio for published-table reproduction
    - Annual glidepath cadence for glidepath cases

    Returns
    -------
    list[DeterministicTrajectory]
        Four trajectories ready for deterministic execution.
    """
    # 1. Build Bear→Bull return sequence and dataset
    bear_bull_seq = build_ern_table01_return_sequence()
    bear_bull_ds = build_prescribed_dataset(bear_bull_seq)

    # 2. Build Bull→Bear by reversing the ANNUAL source sequence
    bull_bear_seq = _build_bull_bear_return_sequence()
    bull_bear_ds = build_prescribed_dataset(bull_bear_seq)

    # 3. 70→90% annual glidepath (2pp/year, passive)
    glidepath_70_90 = GlidepathAllocationPolicy(
        start_equity=Decimal("0.70"),
        end_equity=Decimal("0.90"),
        slope=Decimal("0.02"),  # 2pp per YEAR
        mode="passive",
        cadence=GlidepathCadence.ANNUAL,
    )

    # 4. Static 80%
    static_80 = ConstantAllocationPolicy(equity_allocation=Decimal("0.80"))

    return [
        # 1. Bear→Bull, Static 80%
        DeterministicTrajectory(
            name="E_bear_bull_static_080",
            initial_wealth=_EXPERIMENT_E_INITIAL_WEALTH,
            initial_allocation=_STATIC_80_INITIAL_ALLOCATION,
            dataset=bear_bull_ds,
            allocation_policy=static_80,
            withdrawal_policy=_EXPERIMENT_E_WITHDRAWAL,
            horizon_months=_EXPERIMENT_E_HORIZON_MONTHS,
            expense_ratio=_EXPERIMENT_E_EXPENSE_RATIO,
            rebalance_cadence=_EXPERIMENT_E_REBALANCE_CADENCE,
        ),
        # 2. Bear→Bull, 70→90% annual glidepath
        DeterministicTrajectory(
            name="E_bear_bull_glidepath_070_090",
            initial_wealth=_EXPERIMENT_E_INITIAL_WEALTH,
            initial_allocation=_GLIDEPATH_70_90_INITIAL_ALLOCATION,
            dataset=bear_bull_ds,
            allocation_policy=glidepath_70_90,
            withdrawal_policy=_EXPERIMENT_E_WITHDRAWAL,
            horizon_months=_EXPERIMENT_E_HORIZON_MONTHS,
            expense_ratio=_EXPERIMENT_E_EXPENSE_RATIO,
            rebalance_cadence=_EXPERIMENT_E_REBALANCE_CADENCE,
        ),
        # 3. Bull→Bear, Static 80%
        DeterministicTrajectory(
            name="E_bull_bear_static_080",
            initial_wealth=_EXPERIMENT_E_INITIAL_WEALTH,
            initial_allocation=_STATIC_80_INITIAL_ALLOCATION,
            dataset=bull_bear_ds,
            allocation_policy=static_80,
            withdrawal_policy=_EXPERIMENT_E_WITHDRAWAL,
            horizon_months=_EXPERIMENT_E_HORIZON_MONTHS,
            expense_ratio=_EXPERIMENT_E_EXPENSE_RATIO,
            rebalance_cadence=_EXPERIMENT_E_REBALANCE_CADENCE,
        ),
        # 4. Bull→Bear, 70→90% annual glidepath
        DeterministicTrajectory(
            name="E_bull_bear_glidepath_070_090",
            initial_wealth=_EXPERIMENT_E_INITIAL_WEALTH,
            initial_allocation=_GLIDEPATH_70_90_INITIAL_ALLOCATION,
            dataset=bull_bear_ds,
            allocation_policy=glidepath_70_90,
            withdrawal_policy=_EXPERIMENT_E_WITHDRAWAL,
            horizon_months=_EXPERIMENT_E_HORIZON_MONTHS,
            expense_ratio=_EXPERIMENT_E_EXPENSE_RATIO,
            rebalance_cadence=_EXPERIMENT_E_REBALANCE_CADENCE,
        ),
    ]


# ---------------------------------------------------------------------------
# Experiment E Execution and Result Types
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExperimentECase:
    """Identifies one Experiment E case for result lookup."""

    sequence: str  # "bear_bull" or "bull_bear"
    strategy: str  # "static_080" or "glidepath_070_090"


@dataclass(frozen=True, slots=True)
class ExperimentEResult:
    """Container for Experiment E execution results.

    Holds the deterministic results for all four cases, keyed by
    ExperimentECase for easy lookup by Phase 5.
    """

    cases: dict[ExperimentECase, DeterministicTrajectory]

    def get(self, case: ExperimentECase) -> DeterministicTrajectory:
        """Get the trajectory for a specific case."""
        return self.cases[case]

    def get_result(self, case: ExperimentECase) -> DeterministicResult:
        """Execute and return the deterministic result for a case."""
        trajectory = self.get(case)
        return execute_deterministic_trajectory(trajectory)


def execute_experiment_e() -> ExperimentEResult:
    """Execute all four Experiment E trajectories.

    Returns
    -------
    ExperimentEResult
        Container with all four executed cases.
    """
    trajectories = build_experiment_e_trajectories()

    # Map trajectories to cases
    case_map: dict[ExperimentECase, DeterministicTrajectory] = {}
    for traj in trajectories:
        if "bear_bull" in traj.name and "static" in traj.name:
            case = ExperimentECase(sequence="bear_bull", strategy="static_080")
        elif "bear_bull" in traj.name and "glidepath" in traj.name:
            case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        elif "bull_bear" in traj.name and "static" in traj.name:
            case = ExperimentECase(sequence="bull_bear", strategy="static_080")
        elif "bull_bear" in traj.name and "glidepath" in traj.name:
            case = ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090")
        else:
            raise ValueError(f"Unknown trajectory: {traj.name}")
        case_map[case] = traj

    return ExperimentEResult(cases=case_map)


# ---------------------------------------------------------------------------
# Withdrawal-Source Reconstruction
# ---------------------------------------------------------------------------

_SOURCE_RECONCILIATION_TOLERANCE = Decimal("1e-8")
_MONTHS_PER_YEAR = Decimal("12")


@dataclass(frozen=True, slots=True)
class _WithdrawalSourceTotals:
    """Cumulative withdrawal funding reconstructed from actual holdings."""

    stock_funded: Decimal
    bond_funded: Decimal
    total_withdrawals: Decimal
    stock_share_percent: Decimal
    bond_share_percent: Decimal

    @property
    def reconciliation_difference(self) -> Decimal:
        """Stock plus bond funding minus the trajectory's total withdrawals."""
        return self.stock_funded + self.bond_funded - self.total_withdrawals


def _source_asset_classes(
    trajectory: DeterministicTrajectory,
) -> tuple[AssetClass, AssetClass]:
    weights = trajectory.initial_allocation.weights
    equity = next(asset for asset in weights if asset.id == "equity")
    bond = next(asset for asset in weights if asset is not equity)
    return equity, bond


def _pre_withdrawal_asset_values(
    trajectory: DeterministicTrajectory,
    result: DeterministicResult,
    period_index: int,
    equity: AssetClass,
    bond: AssetClass,
) -> dict[AssetClass, Decimal]:
    """Reconstruct equity/bond values immediately before a withdrawal.

    Month zero starts from the initial allocation and has no prior return.
    Later months start from the preceding month's post-withdrawal holdings,
    revalue them at the current prices, and apply the trajectory's fee
    proportionally.  The rebalancing trade itself occurs after withdrawal and
    is therefore reflected only in the post-withdrawal comparison.
    """
    monthly = result.timeline[period_index]
    prices = monthly.market_snapshot.index_levels

    if period_index == 0:
        return {
            asset: trajectory.initial_wealth.amount * trajectory.initial_allocation.weights[asset]
            for asset in (equity, bond)
        }

    previous = result.timeline[period_index - 1]
    previous_prices = previous.market_snapshot.index_levels
    previous_units = {holding.asset_class: holding.units for holding in previous.portfolio.holdings}
    gross = {asset: previous_units[asset] * prices[asset] for asset in (equity, bond)}
    gross_total = gross[equity] + gross[bond]
    if gross_total <= 0:
        return {equity: Decimal("0"), bond: Decimal("0")}

    previous_value = sum(
        (previous_units[asset] * previous_prices[asset] for asset in (equity, bond)),
        Decimal("0"),
    )
    fee = previous_value * trajectory.expense_ratio / _MONTHS_PER_YEAR
    available = gross_total - fee
    if available < 0:
        available = Decimal("0")
    scale = available / gross_total
    return {asset: gross[asset] * scale for asset in (equity, bond)}


def _withdrawal_source_amounts(
    trajectory: DeterministicTrajectory,
    result: DeterministicResult,
    period_index: int,
) -> tuple[Decimal, Decimal]:
    """Return the stock- and bond-funded amounts at one withdrawal.

    The funded amount for each asset is its pre-withdrawal value minus its
    post-withdrawal value.  Experiment E rebalances at each withdrawal, so the
    net amount includes the rebalancing trade and may be negative when the
    post-withdrawal target requires buying that asset.  This is the published
    withdrawal-source convention, not a target-weight approximation.
    """
    if period_index < 0 or period_index >= len(result.timeline):
        raise ValueError(f"period_index out of range: {period_index}")

    equity, bond = _source_asset_classes(trajectory)
    monthly = result.timeline[period_index]
    prices = monthly.market_snapshot.index_levels
    pre = _pre_withdrawal_asset_values(trajectory, result, period_index, equity, bond)
    post_units = {holding.asset_class: holding.units for holding in monthly.portfolio.holdings}
    post = {asset: post_units[asset] * prices[asset] for asset in (equity, bond)}
    return pre[equity] - post[equity], pre[bond] - post[bond]


def _withdrawal_source_totals(
    trajectory: DeterministicTrajectory,
    result: DeterministicResult,
) -> _WithdrawalSourceTotals:
    """Aggregate the ten-year stock- and bond-funded withdrawal amounts.

    Amounts are reconstructed from the actual pre-withdrawal holdings and the
    actual post-withdrawal holdings, then reconciled to the trajectory's total
    withdrawals.  They are never clipped or normalized to 100%.
    """
    stock_funded = Decimal("0")
    bond_funded = Decimal("0")
    total_withdrawals = Decimal("0")

    for monthly in result.timeline:
        decision = monthly.withdrawal_decision
        if decision is None or decision.nominal_amount.amount == 0:
            continue
        stock_amount, bond_amount = _withdrawal_source_amounts(
            trajectory, result, monthly.period_index
        )
        stock_funded += stock_amount
        bond_funded += bond_amount
        total_withdrawals += decision.nominal_amount.amount

    if total_withdrawals == 0:
        raise ValueError("cannot calculate withdrawal-source shares without withdrawals")

    difference = stock_funded + bond_funded - total_withdrawals
    if abs(difference) > _SOURCE_RECONCILIATION_TOLERANCE:
        raise ValueError(
            "withdrawal-source amounts do not reconcile to total withdrawals: "
            f"difference={difference}"
        )

    return _WithdrawalSourceTotals(
        stock_funded=stock_funded,
        bond_funded=bond_funded,
        total_withdrawals=total_withdrawals,
        stock_share_percent=stock_funded / total_withdrawals * Decimal("100"),
        bond_share_percent=bond_funded / total_withdrawals * Decimal("100"),
    )


# ---------------------------------------------------------------------------
# Export the return sequences for testing/verification
# ---------------------------------------------------------------------------

# The annual source sequences (for verification that Bull→Bear is the reverse)
BEAR_BULL_ANNUAL_EQUITY = _BEAR_BULL_ANNUAL_EQUITY
BEAR_BULL_ANNUAL_BONDS = _BEAR_BULL_ANNUAL_BONDS
