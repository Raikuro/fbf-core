"""Deterministic reproduction of the Part 52 workbook Solver optimum.

The workbook ``Timing-Leverage-Calc.xlsx`` stores its Solver configuration as
hidden defined names on the ``Calc`` sheet.  The recovered problem is:

* maximize ``Calc!B12`` (monthly consumption), which is equivalent to
  maximizing the withdrawal rate because ``B12 = B5 * B11 / 12``;
* decision variables ``Calc!B11`` (WR) and ``Calc!B21`` (Borrow%);
* meaningful constraints ``S32 >= 1000``, ``S33 >= 250000``,
  ``B29 <= 0.5``, and ``B21 <= 1``.

Cohort boundary
----------------
The workbook's ``OFFSET('Return Data'!A$3, O3 + t, 0)`` uses the header row as
its base.  With ``O3 = 1138`` this maps ``Calc`` row 40 to ``Return Data`` row
1141, which is **1965-10**, not 1965-11.  The workbook therefore solved a
cohort with 360 withdrawal months from 1965-10 through 1995-09 plus a terminal
valuation at 1995-10.

The canonical published/tested Part 52 anchor starts at **1965-11** and its
tests live in ``test_part52_replication.py``.  That anchor is intentionally
kept unchanged.  The one-month difference is a real property of the workbook's
OFFSET references, not an indexing correction: do not shift either convention
to make the two cases agree.

Search domain
-------------
The workbook configured no explicit WR bound.  This reproduction uses
``WR in [0, 0.06]`` and ``Borrow% in [0, 1]``:

* ``Borrow% = 1`` is the workbook's explicit ``B21 <= 1`` Solver constraint and
  ``Borrow% = 0`` is the economic no-borrow boundary.
* ``WR = 0`` is the economic lower bound.  ``WR = 0.06`` is an implementation
  choice, not a Solver-configured bound: a coarse feasibility scan over the
  full Borrow% domain finds no feasible point above ``0.0463``, so ``0.06``
  comfortably contains the feasible region.

The reproduction search uses the production Part 52 feasibility metrics and a
bounded scan-and-refine procedure.  It scans WR over ``[0, 0.06]`` with 120
equal intervals (step ``0.0005``) and Borrow% over ``[0, 1]`` with 40 equal
intervals (step ``0.025``), including both endpoints.  At each sampled WR it
groups consecutive growth-feasible Borrow% samples, refines locally observed
growth transitions, evaluates LTV feasibility at the growth-region endpoints
and interior samples, and refines locally observed true-to-false LTV
boundaries.  The highest feasible sampled WR is refined only inside the
bracket between that sample and the next higher WR sample.  This preserves
disconnected growth/LTV regions represented by the Borrow% samples and does
not assume global monotonicity in Borrow% or WR.  It can miss growth or LTV
regions narrower than the Borrow% scan interval, transitions hidden inside one
sampled bracket, or isolated feasible WR pockets inside the refined WR
bracket.  The result is a feasible point just inside the LTV boundary.  This
reproduces the recorded optimum; it does not replay GRG's iteration path or
prove global optimality of the original Solver run.  A coarse dominance scan
provides evidence, not proof.

The fixture is an exact cached-value extraction of the workbook's ``Return
Data`` series (CPI, SPX total return, 10-year bond, FFR) for the effective
cohort.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache, lru_cache
from pathlib import Path

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies.concrete import ConstantAllocationPolicy
from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
from fbf.core.execution.pipeline.simulation import ExperimentDefinition
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.part52_numba_executor import (
    Part52FeasibilityMetrics,
    Part52NumbaExecutor,
    evaluate_part52_feasibility,
)

_FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "ern"
    / "part52_solver_workbook_1965_10.csv"
)
_PROVENANCE = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "ern"
    / "part52_solver_workbook_1965_10.provenance.json"
)
_SOURCE_WORKBOOK_SHA256 = (
    "e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38"
)
_EXPECTED_SOURCE_COLUMNS = {
    "date": "A (year) and B (month)",
    "cpi": "C",
    "spx_tr": "E",
    "bond_10y": "F",
    "ffr": "K",
    "spx": "D",
}

_EQUITY = AssetClass(id="equity", name="", description="")
_BOND = AssetClass(id="bond", name="", description="")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")
_HUNDRED = Decimal("100")

INITIAL_WEALTH = Decimal("1000000")
EQUITY_WEIGHT = Decimal("0.75")
BOND_WEIGHT = Decimal("0.25")
EXPENSE_RATIO = Decimal("0.0005")
FFR_SPREAD = Decimal("0.005")
DRAWDOWN_THRESHOLD = Decimal("0.20")
MIN_NW_TARGET = Decimal("1000")
TERMINAL_NW_TARGET = Decimal("250000")
LTV_LIMIT = Decimal("0.50")
HORIZON_MONTHS = 361
START_DATE = date(1965, 10, 1)
END_DATE = date(1995, 10, 1)

RECORDED_WR = Decimal("0.039083138465484564")
RECORDED_BORROW_PCT = Decimal("0.41077504950778576")
RECORDED_MONTHLY_CONSUMPTION = Decimal("3256.9282054570467")

REFERENCE_FINAL_PORTFOLIO_VALUE = Decimal("380446.8471104856")
REFERENCE_FINAL_LOAN_BALANCE = Decimal("130447.0714066872")
REFERENCE_FINAL_NET_WORTH = Decimal("249999.7757037983")
REFERENCE_MIN_NET_WORTH = Decimal("170343.9887653289")
REFERENCE_MAX_LTV = Decimal("0.5000002015300957")
REFERENCE_DRAW_MONTHS = 125
REFERENCE_REPAYMENT_MONTHS = 47

WR_SEARCH_LOWER = Decimal("0")
WR_SEARCH_UPPER = Decimal("0.06")
BORROW_SEARCH_LOWER = Decimal("0")
BORROW_SEARCH_UPPER = Decimal("1")
WR_SCAN_STEPS = 120
BORROW_SCAN_STEPS = 40
SEARCH_TOLERANCE = Decimal("1e-14")
MAX_SEARCH_ITERATIONS = 100

WR_TOLERANCE = Decimal("1e-6")
BORROW_TOLERANCE = Decimal("1e-6")
CASH_TOLERANCE = Decimal("1e-6")
LTV_TOLERANCE = Decimal("1e-9")
DOMINANCE_TOLERANCE = Decimal("1e-9")


@dataclass(frozen=True)
class _WorkbookCohort:
    dataset: Dataset
    initial_portfolio: Portfolio
    interest_rate_schedule: tuple[Decimal, ...]


@dataclass(frozen=True)
class _BorrowSearch:
    borrow_pct: Decimal | None
    metrics: Part52FeasibilityMetrics | None
    interval: tuple[Decimal, Decimal]
    iterations: int
    growth_regions: tuple[tuple[Decimal, Decimal], ...] = ()

    @property
    def found(self) -> bool:
        return self.borrow_pct is not None


def _read_fixture() -> tuple[dict[str, str], ...]:
    with _FIXTURE.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        expected = ["date", "cpi", "spx_tr", "bond_10y", "ffr", "spx"]
        assert header == expected, f"Unexpected fixture header: {header}"
        rows: list[dict[str, str]] = []
        for raw_row in reader:
            rows.append(dict(zip(header, raw_row, strict=True)))
    return tuple(rows)


@lru_cache(maxsize=1)
def _load_workbook_cohort() -> _WorkbookCohort:
    rows = _read_fixture()
    assert len(rows) == HORIZON_MONTHS, (
        f"Workbook Solver fixture must contain {HORIZON_MONTHS} rows, "
        f"got {len(rows)}"
    )

    cpi = tuple(Decimal(row["cpi"]) for row in rows)
    spx_tr = tuple(Decimal(row["spx_tr"]) for row in rows)
    bond_10y = tuple(Decimal(row["bond_10y"]) for row in rows)
    ffr = tuple(Decimal(row["ffr"]) for row in rows)

    # Normalize the real total-return levels to 100 at the cohort start.  The
    # kernel consumes only price ratios, so this leaves returns and drawdowns
    # unchanged while making the initial portfolio value exactly $1,000,000.
    base_equity = spx_tr[0] / cpi[0]
    base_bond = bond_10y[0] / cpi[0]

    snapshots: list[MarketSnapshot] = []
    running_ath = _ZERO
    for index, row in enumerate(rows):
        equity_level = spx_tr[index] / cpi[index] / base_equity * _HUNDRED
        bond_level = bond_10y[index] / cpi[index] / base_bond * _HUNDRED

        if index == 0:
            inflation = _ZERO
            running_ath = equity_level
            is_ath = False
            is_underwater = True
        else:
            inflation = cpi[index] / cpi[index - 1] - _ONE
            running_ath = max(running_ath, equity_level)
            is_ath = equity_level >= running_ath
            is_underwater = equity_level < running_ath

        snapshots.append(
            MarketSnapshot(
                date=date.fromisoformat(row["date"]),
                index_levels={_EQUITY: equity_level, _BOND: bond_level},
                inflation=inflation,
                inflation_cumulative=cpi[index],
                is_ath=is_ath,
                is_underwater=is_underwater,
                running_ath=running_ath,
            )
        )

    dataset = Dataset(snapshots=tuple(snapshots), frequency="monthly")
    initial_portfolio = Portfolio(
        holdings=(
            AssetHolding(
                asset_class=_EQUITY,
                units=INITIAL_WEALTH * EQUITY_WEIGHT / _HUNDRED,
            ),
            AssetHolding(
                asset_class=_BOND,
                units=INITIAL_WEALTH * BOND_WEIGHT / _HUNDRED,
            ),
        )
    )
    # The workbook uses FFR from month T-1: M_t = (1 + I_{t-1}/12 + spread/12)
    # * CPI_{t-1}/CPI_t - 1.  Index 0 is a filler and is never consumed because
    # the loan balance is zero at initialization.
    interest_rate_schedule = tuple(
        (ffr[index - 1] if index > 0 else ffr[0]) + FFR_SPREAD
        for index in range(len(rows))
    )
    return _WorkbookCohort(
        dataset=dataset,
        initial_portfolio=initial_portfolio,
        interest_rate_schedule=interest_rate_schedule,
    )


def _context(withdrawal_rate: Decimal, borrow_pct: Decimal) -> SimulationContext:
    cohort = _load_workbook_cohort()
    return SimulationContext(
        experiment_name="part52-workbook-solver-reproduction",
        cohort="1965-10",
        start_date=START_DATE,
        horizon_months=HORIZON_MONTHS,
        initial_wealth=Money(INITIAL_WEALTH, Currency.EUR),
        initial_portfolio=cohort.initial_portfolio,
        dataset=cohort.dataset,
        allocation_policy=ConstantAllocationPolicy(equity_allocation=EQUITY_WEIGHT),
        withdrawal_policy=Part52WithdrawalPolicy(
            withdrawal_rate,
            borrow_pct,
            DRAWDOWN_THRESHOLD,
        ),
        interest_rate_schedule=cohort.interest_rate_schedule,
        ltv_limit=LTV_LIMIT,
        ltv_enforcement=False,
        expense_ratio=EXPENSE_RATIO,
    )


@cache
def _metrics(
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
) -> Part52FeasibilityMetrics:
    return evaluate_part52_feasibility(_context(withdrawal_rate, borrow_pct))


def _growth_feasible(metrics: Part52FeasibilityMetrics) -> bool:
    return (
        metrics.min_net_worth >= MIN_NW_TARGET
        and metrics.final_net_worth >= TERMINAL_NW_TARGET
    )


def _strictly_feasible(metrics: Part52FeasibilityMetrics) -> bool:
    return _growth_feasible(metrics) and metrics.max_loan_to_portfolio_ok


def _ltv_feasible(metrics: Part52FeasibilityMetrics) -> bool:
    return metrics.max_loan_to_portfolio_ok


def _grid_values(lower: Decimal, upper: Decimal, steps: int) -> tuple[Decimal, ...]:
    step = (upper - lower) / Decimal(steps)
    values: list[Decimal] = []
    for index in range(steps + 1):
        if index == 0:
            value = lower
        elif index == steps:
            value = upper
        else:
            value = lower + step * Decimal(index)
        values.append(value)
    return tuple(values)


def _refine_boundary(
    withdrawal_rate: Decimal,
    low: Decimal,
    high: Decimal,
    predicate: Callable[[Part52FeasibilityMetrics], bool],
    *,
    return_feasible_high: bool,
) -> tuple[
    Decimal,
    Part52FeasibilityMetrics,
    tuple[Decimal, Decimal],
    int,
]:
    """Refine one locally observed feasibility transition at fixed WR."""
    low_metrics = _metrics(withdrawal_rate, low)
    high_metrics = _metrics(withdrawal_rate, high)
    low_feasible = predicate(low_metrics)
    high_feasible = predicate(high_metrics)
    if return_feasible_high:
        if low_feasible or not high_feasible:
            raise RuntimeError("Boundary transition bracket is not false-to-true")
    elif not low_feasible or high_feasible:
        raise RuntimeError("Boundary transition bracket is not true-to-false")

    iterations = 0
    while high - low > SEARCH_TOLERANCE:
        if iterations >= MAX_SEARCH_ITERATIONS:
            raise RuntimeError(
                "Borrow% boundary refinement failed to converge at "
                f"withdrawal rate {withdrawal_rate} after {iterations} iterations"
            )
        midpoint = (low + high) / _TWO
        midpoint_metrics = _metrics(withdrawal_rate, midpoint)
        if predicate(midpoint_metrics):
            if return_feasible_high:
                high = midpoint
                high_metrics = midpoint_metrics
            else:
                low = midpoint
                low_metrics = midpoint_metrics
        elif return_feasible_high:
            low = midpoint
        else:
            high = midpoint
        iterations += 1

    if return_feasible_high:
        return high, high_metrics, (low, high), iterations
    return low, low_metrics, (low, high), iterations


def _growth_regions(
    withdrawal_rate: Decimal,
    borrow_values: tuple[Decimal, ...],
    growth_flags: tuple[bool, ...],
) -> tuple[tuple[tuple[Decimal, Decimal], ...], int]:
    """Group adjacent growth-feasible Borrow% samples and refine local edges."""
    regions: list[tuple[Decimal, Decimal]] = []
    iterations = 0
    index = 0
    count = len(borrow_values)
    while index < count:
        if not growth_flags[index]:
            index += 1
            continue
        start_index = index
        while index + 1 < count and growth_flags[index + 1]:
            index += 1
        end_index = index

        if start_index == 0:
            region_start = borrow_values[0]
        else:
            region_start, _, _, search_iterations = _refine_boundary(
                withdrawal_rate,
                borrow_values[start_index - 1],
                borrow_values[start_index],
                _growth_feasible,
                return_feasible_high=True,
            )
            iterations += search_iterations

        if end_index == count - 1:
            region_end = borrow_values[-1]
        else:
            region_end, _, _, search_iterations = _refine_boundary(
                withdrawal_rate,
                borrow_values[end_index],
                borrow_values[end_index + 1],
                _growth_feasible,
                return_feasible_high=False,
            )
            iterations += search_iterations

        regions.append((region_start, region_end))
        index += 1
    return tuple(regions), iterations


def _ltv_candidates(
    withdrawal_rate: Decimal,
    region: tuple[Decimal, Decimal],
    borrow_values: tuple[Decimal, ...],
    evaluations: tuple[Part52FeasibilityMetrics, ...],
) -> tuple[
    tuple[tuple[Decimal, Part52FeasibilityMetrics, tuple[Decimal, Decimal]], ...],
    int,
]:
    """Return locally refined LTV-feasible candidates within one growth region."""
    region_start, region_end = region
    points: list[tuple[Decimal, Part52FeasibilityMetrics]] = [
        (region_start, _metrics(withdrawal_rate, region_start))
    ]
    for borrow_pct, metrics in zip(borrow_values, evaluations, strict=True):
        if region_start < borrow_pct < region_end:
            points.append((borrow_pct, metrics))
    if region_end != region_start:
        points.append((region_end, _metrics(withdrawal_rate, region_end)))

    candidates: list[
        tuple[Decimal, Part52FeasibilityMetrics, tuple[Decimal, Decimal]]
    ] = []
    iterations = 0
    index = 0
    while index < len(points):
        if not _ltv_feasible(points[index][1]):
            index += 1
            continue
        run_end = index
        while run_end + 1 < len(points) and _ltv_feasible(points[run_end + 1][1]):
            run_end += 1

        if run_end == len(points) - 1:
            candidate, candidate_metrics = points[run_end]
            interval = (candidate, candidate)
        else:
            candidate, candidate_metrics, interval, search_iterations = (
                _refine_boundary(
                    withdrawal_rate,
                    points[run_end][0],
                    points[run_end + 1][0],
                    _ltv_feasible,
                    return_feasible_high=False,
                )
            )
            iterations += search_iterations
        if not _strictly_feasible(candidate_metrics):
            raise RuntimeError(
                "Borrow% candidate is not strictly feasible at "
                f"withdrawal rate {withdrawal_rate}"
            )
        candidates.append((candidate, candidate_metrics, interval))
        index = run_end + 1
    return tuple(candidates), iterations


def _search_borrow_pct(withdrawal_rate: Decimal) -> _BorrowSearch:
    """Scan Borrow% at fixed WR and refine locally observed region boundaries.

    Borrow% is sampled over ``[0, 1]`` with 40 equal intervals (step
    ``0.025``), including both endpoints.  Consecutive growth-feasible and
    LTV-feasible runs represented by the samples are preserved; a region
    narrower than the scan interval can be missed, and refinement assumes no
    additional transition inside a locally observed bracket.
    """
    borrow_values = _grid_values(
        BORROW_SEARCH_LOWER,
        BORROW_SEARCH_UPPER,
        BORROW_SCAN_STEPS,
    )
    evaluations = tuple(
        _metrics(withdrawal_rate, borrow_pct) for borrow_pct in borrow_values
    )
    growth_flags = tuple(_growth_feasible(metrics) for metrics in evaluations)
    growth_regions, iterations = _growth_regions(
        withdrawal_rate,
        borrow_values,
        growth_flags,
    )

    candidates: list[
        tuple[Decimal, Part52FeasibilityMetrics, tuple[Decimal, Decimal]]
    ] = []
    for region in growth_regions:
        region_candidates, search_iterations = _ltv_candidates(
            withdrawal_rate,
            region,
            borrow_values,
            evaluations,
        )
        candidates.extend(region_candidates)
        iterations += search_iterations

    if not candidates:
        return _BorrowSearch(
            None,
            None,
            (BORROW_SEARCH_LOWER, BORROW_SEARCH_UPPER),
            iterations,
            growth_regions,
        )

    candidate, candidate_metrics, interval = max(
        candidates,
        key=lambda item: item[0],
    )
    return _BorrowSearch(
        candidate,
        candidate_metrics,
        interval,
        iterations,
        growth_regions,
    )


def _max_feasible_wr(borrow_pct: Decimal) -> Decimal:
    """Return the largest growth-feasible WR found at fixed Borrow%.

    This diagnostic scans ``[0, 0.06]`` with 120 equal intervals and refines
    the bracket above the highest growth-feasible sample.  It makes no
    monotonicity claim across Borrow%.  A feasible WR pocket outside the
    sampled grid, or an additional transition inside the locally refined
    bracket, could be missed.
    """
    wr_values = _grid_values(WR_SEARCH_LOWER, WR_SEARCH_UPPER, WR_SCAN_STEPS)
    highest_feasible_index: int | None = None
    for index, withdrawal_rate in enumerate(wr_values):
        if _growth_feasible(_metrics(withdrawal_rate, borrow_pct)):
            highest_feasible_index = index
    if highest_feasible_index is None:
        raise ValueError(f"No growth-feasible withdrawal rate at Borrow% {borrow_pct}")
    if highest_feasible_index == len(wr_values) - 1:
        raise ValueError(
            "Withdrawal-rate upper bound is growth-feasible at "
            f"Borrow% {borrow_pct}"
        )

    lower = wr_values[highest_feasible_index]
    upper = wr_values[highest_feasible_index + 1]
    iterations = 0
    while upper - lower > SEARCH_TOLERANCE:
        if iterations >= MAX_SEARCH_ITERATIONS:
            raise RuntimeError(
                "Growth-feasible withdrawal-rate refinement failed to converge "
                f"at Borrow% {borrow_pct} after {iterations} iterations"
            )
        midpoint = (lower + upper) / _TWO
        if _growth_feasible(_metrics(midpoint, borrow_pct)):
            lower = midpoint
        else:
            upper = midpoint
        iterations += 1
    return lower


@lru_cache(maxsize=1)
def _solve_workbook_optimum() -> tuple[Decimal, Decimal, Part52FeasibilityMetrics]:
    """Reproduce the recorded optimum with bounded production-kernel search.

    WR is sampled over ``[0, 0.06]`` with 120 equal intervals (step ``0.0005``)
    and each sampled WR uses ``_search_borrow_pct`` (Borrow% ``[0, 1]`` with 40
    intervals, step ``0.025``).  The highest feasible sampled WR is refined
    only in the bracket to the next higher WR sample.  This preserves
    disconnected growth/LTV regions represented by the Borrow% grid and does
    not assume global Borrow% monotonicity.  It does not rule out regions
    narrower than the Borrow% grid or isolated feasible WR pockets inside the
    refined WR bracket, and it does not prove global optimality.
    """
    withdrawal_rates = _grid_values(WR_SEARCH_LOWER, WR_SEARCH_UPPER, WR_SCAN_STEPS)

    highest_feasible_index: int | None = None
    highest_feasible_search: _BorrowSearch | None = None
    for index, withdrawal_rate in enumerate(withdrawal_rates):
        search = _search_borrow_pct(withdrawal_rate)
        if search.found:
            highest_feasible_index = index
            highest_feasible_search = search

    if highest_feasible_index is None:
        raise ValueError("No feasible withdrawal rate found within the search domain")
    if highest_feasible_index == len(withdrawal_rates) - 1:
        raise ValueError("Withdrawal-rate upper bound is feasible; expand the search domain")
    if highest_feasible_search is None:
        raise RuntimeError("Highest feasible withdrawal-rate sample is inconsistent")

    lower = withdrawal_rates[highest_feasible_index]
    upper = withdrawal_rates[highest_feasible_index + 1]
    search = highest_feasible_search
    iterations = 0
    while upper - lower > SEARCH_TOLERANCE:
        if iterations >= MAX_SEARCH_ITERATIONS:
            raise RuntimeError(
                f"Withdrawal-rate refinement failed to converge after {iterations} iterations"
            )
        midpoint = (lower + upper) / _TWO
        midpoint_search = _search_borrow_pct(midpoint)
        if midpoint_search.found:
            lower = midpoint
            search = midpoint_search
        else:
            upper = midpoint
        iterations += 1

    if search.borrow_pct is None:
        raise RuntimeError("Final withdrawal-rate bracket has no feasible Borrow%")
    metrics = _metrics(lower, search.borrow_pct)
    if not _strictly_feasible(metrics):
        raise RuntimeError("Reproduced optimum is not strictly feasible")
    return lower, search.borrow_pct, metrics


def _trajectory_metrics(
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
) -> tuple[int, int, Decimal, Decimal]:
    definition = ExperimentDefinition(
        name="part52-workbook-solver-trajectory",
        description="Part 52 workbook Solver trajectory",
        simulation_contexts=(_context(withdrawal_rate, borrow_pct),),
    )
    result = Part52NumbaExecutor(materialize_timeline=True).execute(definition)
    months = result.simulation_results[0].timeline.monthly_results

    draw_months = 0
    repayment_months = 0
    max_ltv = _ZERO
    for month in months:
        decision = month.withdrawal_decision
        if decision is not None:
            if decision.loan_draw_amount > _ZERO:
                draw_months += 1
            if decision.is_repayment:
                repayment_months += 1
        debt = month.debt_snapshot
        if debt is not None and debt.ltv > max_ltv:
            max_ltv = debt.ltv

    last_debt = months[-1].debt_snapshot
    assert last_debt is not None
    return draw_months, repayment_months, last_debt.net_worth, max_ltv


def _assert_decimal_close(
    actual: Decimal,
    expected: Decimal,
    tolerance: Decimal,
) -> None:
    assert abs(actual - expected) <= tolerance, (
        f"{actual} != {expected} (tolerance {tolerance})"
    )


def test_fixture_matches_workbook_effective_cohort() -> None:
    cohort = _load_workbook_cohort()
    assert cohort.dataset.start_date == START_DATE
    assert cohort.dataset.end_date == END_DATE
    assert len(cohort.dataset) == HORIZON_MONTHS


def test_fixture_matches_provenance_metadata() -> None:
    fixture_bytes = _FIXTURE.read_bytes()
    provenance = json.loads(_PROVENANCE.read_text(encoding="utf-8"))
    rows = _read_fixture()

    assert hashlib.sha256(fixture_bytes).hexdigest() == provenance["artifact_sha256"]
    assert provenance["schema_version"] == "1.0"
    assert provenance["source_file"] == "Timing-Leverage-Calc.xlsx"
    assert provenance["source_sha256"] == _SOURCE_WORKBOOK_SHA256
    assert provenance["source_sheet"] == "Return Data"
    assert provenance["source_rows"] == "1141:1501"
    assert provenance["source_columns"] == _EXPECTED_SOURCE_COLUMNS
    assert provenance["date_range"] == f"{rows[0]['date']} to {rows[-1]['date']}"
    assert provenance["observation_count"] == len(rows) == HORIZON_MONTHS
    assert list(rows[0]) == list(provenance["source_columns"])

    start_row, end_row = (
        int(value) for value in provenance["source_rows"].split(":")
    )
    assert end_row - start_row + 1 == provenance["observation_count"]

    cohort_note = provenance["cohort_note"]
    assert "Calc row 40 maps to Return Data row 1141 (1965-10)" in cohort_note
    assert "360 withdrawal months plus a terminal valuation month" in cohort_note
    assert "1965-11" in cohort_note


def test_recorded_point_constraint_residuals_are_recorded() -> None:
    metrics = _metrics(RECORDED_WR, RECORDED_BORROW_PCT)

    assert metrics.gross_survival is True
    assert metrics.min_net_worth >= MIN_NW_TARGET
    assert metrics.final_net_worth < TERMINAL_NW_TARGET
    assert metrics.max_loan_to_portfolio > LTV_LIMIT

    terminal_shortfall = TERMINAL_NW_TARGET - metrics.final_net_worth
    ltv_excess = metrics.max_loan_to_portfolio - LTV_LIMIT
    assert terminal_shortfall > 0
    assert ltv_excess > 0
    _assert_decimal_close(
        terminal_shortfall,
        Decimal("0.22429622256"),
        CASH_TOLERANCE,
    )
    _assert_decimal_close(
        ltv_excess,
        Decimal("2.015300998e-07"),
        LTV_TOLERANCE,
    )


def test_recorded_point_matches_independent_workbook_trajectory() -> None:
    metrics = _metrics(RECORDED_WR, RECORDED_BORROW_PCT)

    _assert_decimal_close(
        metrics.final_portfolio_value,
        REFERENCE_FINAL_PORTFOLIO_VALUE,
        CASH_TOLERANCE,
    )
    _assert_decimal_close(
        metrics.final_loan_balance,
        REFERENCE_FINAL_LOAN_BALANCE,
        CASH_TOLERANCE,
    )
    _assert_decimal_close(
        metrics.final_net_worth,
        REFERENCE_FINAL_NET_WORTH,
        CASH_TOLERANCE,
    )
    _assert_decimal_close(
        metrics.min_net_worth,
        REFERENCE_MIN_NET_WORTH,
        CASH_TOLERANCE,
    )
    _assert_decimal_close(
        metrics.max_loan_to_portfolio,
        REFERENCE_MAX_LTV,
        LTV_TOLERANCE,
    )
    _assert_decimal_close(
        INITIAL_WEALTH * RECORDED_WR / Decimal("12"),
        RECORDED_MONTHLY_CONSUMPTION,
        CASH_TOLERANCE,
    )


def test_reproduced_optimum_matches_recorded_values() -> None:
    withdrawal_rate, borrow_pct, _ = _solve_workbook_optimum()

    assert abs(withdrawal_rate - RECORDED_WR) <= WR_TOLERANCE
    assert abs(borrow_pct - RECORDED_BORROW_PCT) <= BORROW_TOLERANCE


def test_reproduced_optimum_satisfies_constraints() -> None:
    _, _, metrics = _solve_workbook_optimum()

    assert metrics.gross_survival is True
    assert metrics.min_net_worth >= MIN_NW_TARGET
    assert metrics.final_net_worth >= TERMINAL_NW_TARGET - CASH_TOLERANCE
    assert metrics.max_loan_to_portfolio <= LTV_LIMIT + LTV_TOLERANCE
    assert metrics.feasible is True
    assert metrics.withdrawal_months == HORIZON_MONTHS - 1


def test_reproduced_trajectory_loan_activity_matches_workbook() -> None:
    withdrawal_rate, borrow_pct, _ = _solve_workbook_optimum()
    draw_months, repayment_months, final_net_worth, max_ltv = _trajectory_metrics(
        withdrawal_rate,
        borrow_pct,
    )

    assert draw_months == REFERENCE_DRAW_MONTHS
    assert repayment_months == REFERENCE_REPAYMENT_MONTHS
    _assert_decimal_close(final_net_worth, TERMINAL_NW_TARGET, CASH_TOLERANCE)
    assert max_ltv <= LTV_LIMIT + LTV_TOLERANCE


def test_recorded_trajectory_matches_cached_reference() -> None:
    draw_months, repayment_months, final_net_worth, max_ltv = _trajectory_metrics(
        RECORDED_WR,
        RECORDED_BORROW_PCT,
    )

    assert draw_months == REFERENCE_DRAW_MONTHS
    assert repayment_months == REFERENCE_REPAYMENT_MONTHS
    _assert_decimal_close(final_net_worth, REFERENCE_FINAL_NET_WORTH, CASH_TOLERANCE)
    _assert_decimal_close(max_ltv, REFERENCE_MAX_LTV, LTV_TOLERANCE)


def test_feasibility_transition_around_reproduced_optimum() -> None:
    withdrawal_rate, borrow_pct, _ = _solve_workbook_optimum()

    assert _metrics(withdrawal_rate - Decimal("1e-5"), borrow_pct).feasible is True
    assert _metrics(withdrawal_rate + Decimal("1e-5"), borrow_pct).feasible is False


def test_ltv_boundary_transition_around_reproduced_optimum() -> None:
    _, borrow_pct, _ = _solve_workbook_optimum()
    step = Decimal("0.001")

    below = _metrics(_max_feasible_wr(borrow_pct - step), borrow_pct - step)
    above = _metrics(_max_feasible_wr(borrow_pct + step), borrow_pct + step)

    assert below.max_loan_to_portfolio < LTV_LIMIT
    assert above.max_loan_to_portfolio > LTV_LIMIT


def test_boundary_cases() -> None:
    assert _metrics(_ZERO, _ZERO).feasible is True
    assert _metrics(WR_SEARCH_UPPER, _ZERO).feasible is False
    assert _metrics(WR_SEARCH_UPPER, BORROW_SEARCH_UPPER).feasible is False


def test_search_upper_bound_excludes_feasible_points() -> None:
    for borrow_pct in (
        Decimal("0"),
        Decimal("0.25"),
        Decimal("0.50"),
        Decimal("0.75"),
        Decimal("1"),
    ):
        for withdrawal_rate in (
            Decimal("0.05"),
            Decimal("0.055"),
            WR_SEARCH_UPPER,
        ):
            assert _metrics(withdrawal_rate, borrow_pct).feasible is False


def test_max_feasible_wr_is_non_decreasing_on_coarse_borrow_grid() -> None:
    """Retain the coarse sampled check without claiming global monotonicity.

    Only the six coarse Borrow% samples below are checked.  The high-Borrow%
    region is not globally monotone; see the counterexample in
    ``test_high_borrow_region_preserves_non_monotone_growth_behavior`` and the
    related optimizer tests ``test_observed_nonmonotonicity_near_high_borrow``
    and ``test_growth_feasibility_is_not_monotonic_at_known_counterexample``.
    """
    samples = (
        Decimal("0"),
        Decimal("0.2"),
        Decimal("0.4"),
        Decimal("0.6"),
        Decimal("0.8"),
        Decimal("1"),
    )
    values = [_max_feasible_wr(borrow_pct) for borrow_pct in samples]
    for index in range(1, len(values)):
        assert values[index] >= values[index - 1] - DOMINANCE_TOLERANCE


def test_high_borrow_region_preserves_non_monotone_growth_behavior() -> None:
    """Preserve the documented WR 0.0463 counterexample at high Borrow%.

    This mirrors ``test_observed_nonmonotonicity_near_high_borrow``,
    ``test_fixed_wr_high_borrow_growth_regression``, and
    ``docs/ERN_METHODOLOGY.md`` ("Part 52 Workbook Solver Model").  The four-point behavior is local
    evidence: the Borrow% scan keeps the represented growth-feasible region at
    ``0.975``/``0.98`` instead of rejecting it from the infeasible ``1.0``
    endpoint, and does not claim global monotonicity.
    """
    withdrawal_rate = Decimal("0.0463")
    borrow_pcts = (
        Decimal("0.975"),
        Decimal("0.98"),
        Decimal("0.99"),
        Decimal("1.0"),
    )
    evaluations = tuple(
        _metrics(withdrawal_rate, borrow_pct) for borrow_pct in borrow_pcts
    )

    assert tuple(_growth_feasible(metrics) for metrics in evaluations) == (
        True,
        True,
        False,
        False,
    )
    assert all(
        current.min_net_worth < previous.min_net_worth
        for previous, current in zip(evaluations[:-1], evaluations[1:], strict=True)
    )

    max_growth_rates = tuple(
        _max_feasible_wr(borrow_pct) for borrow_pct in borrow_pcts
    )
    max_growth_ltvs = tuple(
        _metrics(withdrawal_rate, borrow_pct).max_loan_to_portfolio
        for withdrawal_rate, borrow_pct in zip(max_growth_rates, borrow_pcts, strict=True)
    )
    assert (
        max_growth_rates[0]
        > max_growth_rates[1]
        > max_growth_rates[2]
        > max_growth_rates[3]
    )
    assert (
        max_growth_ltvs[0]
        > max_growth_ltvs[1]
        > max_growth_ltvs[2]
        > max_growth_ltvs[3]
    )

    search = _search_borrow_pct(withdrawal_rate)
    assert search.found is False
    assert len(search.growth_regions) == 1
    region_start, region_end = search.growth_regions[0]
    assert region_start <= Decimal("0.975") <= region_end
    assert region_start <= Decimal("0.98") <= region_end
    assert not region_start <= Decimal("0.99") <= region_end
    assert not region_start <= Decimal("1.0") <= region_end


def test_solution_is_not_dominated_on_coarse_grid() -> None:
    withdrawal_rate, _, _ = _solve_workbook_optimum()
    best_wr = withdrawal_rate

    for borrow_index in range(21):
        borrow_pct = BORROW_SEARCH_UPPER * Decimal(borrow_index) / Decimal("20")
        for wr_index in range(25):
            candidate_wr = WR_SEARCH_UPPER * Decimal(wr_index) / Decimal("24")
            metrics = _metrics(candidate_wr, borrow_pct)
            if metrics.feasible and candidate_wr > best_wr:
                best_wr = candidate_wr

    assert best_wr <= withdrawal_rate + DOMINANCE_TOLERANCE
