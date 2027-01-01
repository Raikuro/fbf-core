"""Canonical ERN Part 19 E2E replication — Experiment B: Failsafe/Percentile SWR.

Executes the Part 19 Experiment B grid (45 strategies × 2 CAPE conditions)
and validates its structure, its rates, and the published table.

Validation levels:
1. Structural: 90 cells × cohorts executed
2. Computational: Real SWR percentiles, monotonic ordering, determinism
3. Independent calculation: all rates
4. Published: the 330 values of table 01
5. Cross-validation: the same cells of Part 20 Experiment A
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from fbf.core.datasets import load_canonical_dataset
from fbf.core.execution import ExecutionOptions
from fbf.core.research.part20_aggregation import PART20_FAILURE_PROBABILITIES
from fbf.core.research.part20_pipeline import (
    PART20_SWR_PRECISION,
    SWRSearchResult,
    run_percentile_search,
)
from fbf.core.research.part20_planner import Part20ExecutionContext
from fbf.core.research.part20_strategies import part20_strategy_universe
from tests.support.ern.article_rates import article_name
from tests.support.ern.verified_manifest import verified_manifest
from tools.ern import compare_published_tables as comparison

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DATA_DIR = Path("data/inputs/ern")
PART19_EXPERIMENT_B_HORIZON_YEARS = 60
PART19_EXPERIMENT_B_FV_TARGET = Decimal(0)
PART19_EXPERIMENT_B_PERCENTILES = PART20_FAILURE_PROBABILITIES
PART19_EXPERIMENT_B_STRATEGY_COUNT = 45
# The 21 static shares and the 24 glidepaths of Part 19, which open the Part 20 universe.
PART19_STRATEGIES = part20_strategy_universe()[:PART19_EXPERIMENT_B_STRATEGY_COUNT]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_part20_experiment_a_map(
    ctx: Part20ExecutionContext,
) -> dict[str, Any]:
    """Build Part 20 Experiment A failsafe results for cross-validation."""
    options = ExecutionOptions(summary_only=True)
    strategies = PART19_STRATEGIES
    high_dates = ctx.populations.high_dates

    results = run_percentile_search(
        ctx=ctx,
        strategies=strategies,
        cohort_dates=high_dates,
        horizon_years=60,
        final_value_target=Decimal(0),
        cape_regime="HIGH",
        options=options,
        step_label="part20_expA_crossval",
    )
    return dict(results.items())


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.ern_e2e
class TestPart19ExperimentB:
    """Canonical ERN Part 19 Experiment B replication."""

    @pytest.fixture(scope="class")
    @classmethod
    def ctx(cls) -> Part20ExecutionContext:
        """Build the Part 20 execution context (shared canonical cohort populations)."""
        trajectory = load_canonical_dataset(DATA_DIR)
        return Part20ExecutionContext.create(verified_manifest(), trajectory)

    @pytest.fixture(scope="class")
    @classmethod
    def experiment_b_cells(cls, ctx: Part20ExecutionContext) -> tuple[SWRSearchResult, ...]:
        """Execute Part 19 Experiment B once for all tests."""
        populations = {"ALL": ctx.populations.all_dates, "HIGH": ctx.populations.high_dates}
        return tuple(
            result
            for condition, dates in populations.items()
            for result in run_percentile_search(
                ctx=ctx,
                strategies=PART19_STRATEGIES,
                cohort_dates=dates,
                horizon_years=PART19_EXPERIMENT_B_HORIZON_YEARS,
                final_value_target=PART19_EXPERIMENT_B_FV_TARGET,
                cape_regime=condition,
                options=ExecutionOptions(summary_only=True),
                step_label=f"part19_expB_{condition}",
            ).values()
        )

    @pytest.fixture(scope="class")
    @classmethod
    def part20_experiment_a_cells(cls, ctx: Part20ExecutionContext) -> dict[str, Any]:
        """Load Part 20 Experiment A results for cross-validation (60Y, FV=0, HIGH)."""
        return _build_part20_experiment_a_map(ctx)

    # -----------------------------------------------------------------------
    # Structural validation
    # -----------------------------------------------------------------------

    def test_strategy_universe_correct(self) -> None:
        """Verify the exact 45 strategies are selected."""
        strategies = PART19_STRATEGIES
        assert len(strategies) == PART19_EXPERIMENT_B_STRATEGY_COUNT

        static_ids = [s.id for s in strategies if s.kind == "static"]
        glidepath_ids = [s.id for s in strategies if s.kind == "glidepath"]

        assert static_ids == [f"static_{share:03d}" for share in range(0, 105, 5)]
        assert len(glidepath_ids) == 24
        assert not any(i.startswith(("gp_030_070_", "gp_020_060_")) for i in glidepath_ids)

    def test_cell_count(self, experiment_b_cells: tuple[SWRSearchResult, ...]) -> None:
        """Exactly 90 cells (45 strategies × 2 CAPE)."""
        assert len(experiment_b_cells) == 90

    def test_cell_dimensions(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """Every cell has correct dimension values."""
        strategies_seen = set()
        cape_regimes_seen = set()
        horizons_seen = set()
        fv_targets_seen = set()

        for cell in experiment_b_cells:
            strategies_seen.add(cell.strategy_id)
            cape_regimes_seen.add(cell.cape_regime)
            horizons_seen.add(cell.horizon_years)
            fv_targets_seen.add(cell.final_value_target)

        assert len(strategies_seen) == 45
        assert cape_regimes_seen == {"ALL", "HIGH"}
        assert horizons_seen == {60}
        assert fv_targets_seen == {Decimal(0)}

    def test_cohort_counts(self, experiment_b_cells: tuple[SWRSearchResult, ...]) -> None:
        """ALL CAPE condition uses 1,739 cohorts; lagged HIGH uses 416."""
        for cell in experiment_b_cells:
            if cell.cape_regime == "ALL":
                expected = 1739
                assert cell.cohort_count == expected, (
                    f"{cell.strategy_id}: ALL CAPE should have {expected} cohorts, "
                    f"got {cell.cohort_count}"
                )
            elif cell.cape_regime == "HIGH":
                expected = 416
                assert cell.cohort_count == expected, (
                    f"{cell.strategy_id}: HIGH CAPE should have {expected} cohorts, "
                    f"got {cell.cohort_count}"
                )

    def test_all_strategies_present_per_population(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """Every strategy appears exactly once per CAPE population."""
        by_pop: dict[str, set[str]] = defaultdict(set)
        for cell in experiment_b_cells:
            by_pop[cell.cape_regime].add(cell.strategy_id)

        assert len(by_pop["ALL"]) == 45
        assert len(by_pop["HIGH"]) == 45
        assert by_pop["ALL"] == by_pop["HIGH"]

    def test_no_duplicate_cells(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """No duplicate (strategy, CAPE) combinations."""
        seen = set()
        for cell in experiment_b_cells:
            key = (cell.strategy_id, cell.cape_regime)
            assert key not in seen, f"Duplicate cell: {key}"
            seen.add(key)

    # -----------------------------------------------------------------------
    # Computational validation
    # -----------------------------------------------------------------------

    def test_percentile_metrics_present(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """All cells have the required six percentile metrics."""
        for cell in experiment_b_cells:
            percentiles = cell.percentiles
            for p in PART19_EXPERIMENT_B_PERCENTILES:
                assert p in percentiles, f"{cell.strategy_id}: missing percentile {p}"

            assert cell.failsafe == percentiles[Decimal(0)]

    def test_percentile_monotonicity(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """Percentiles are monotonically increasing: failsafe ≤ p01 ≤ p03 ≤ p05 ≤ p10 ≤ p25."""
        for cell in experiment_b_cells:
            p = cell.percentiles
            vals = [
                p[Decimal(0)],
                p[Decimal("0.01")],
                p[Decimal("0.03")],
                p[Decimal("0.05")],
                p[Decimal("0.10")],
                p[Decimal("0.25")],
            ]
            for i in range(1, len(vals)):
                assert vals[i] >= vals[i - 1], (
                    f"{cell.strategy_id}: percentile monotonicity violated: {vals}"
                )

    def test_failsafe_equals_p00(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """failsafe property equals the p00 percentile."""
        for cell in experiment_b_cells:
            assert cell.failsafe == cell.percentiles[Decimal(0)]

    def test_percentiles_valid_range(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """All percentiles are valid SWR fractions."""
        for cell in experiment_b_cells:
            for p in PART19_EXPERIMENT_B_PERCENTILES:
                val = cell.percentiles[p]
                assert Decimal(0) <= val <= Decimal(1), (
                    f"{cell.strategy_id}: percentile {p} = {val} not in [0,1]"
                )

    def test_determinism(
        self,
        ctx: Part20ExecutionContext,
        experiment_b_cells: tuple[SWRSearchResult, ...],
    ) -> None:
        """A second search of two strategies gives identical rates."""
        chosen = {"static_080", "gp_060_100_0.004_active"}
        again = run_percentile_search(
            ctx=ctx,
            strategies=[s for s in PART19_STRATEGIES if s.id in chosen],
            cohort_dates=ctx.populations.high_dates,
            horizon_years=PART19_EXPERIMENT_B_HORIZON_YEARS,
            final_value_target=PART19_EXPERIMENT_B_FV_TARGET,
            cape_regime="HIGH",
            options=ExecutionOptions(summary_only=True),
            step_label="determinism",
        )
        first = {
            cell.strategy_id: cell.percentiles
            for cell in experiment_b_cells
            if cell.cape_regime == "HIGH" and cell.strategy_id in chosen
        }
        assert set(first) == chosen
        assert {name: result.percentiles for name, result in again.items()} == first

    # -----------------------------------------------------------------------
    # Independent calculation and published values
    # -----------------------------------------------------------------------

    def test_rates_match_the_independent_calculation(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """All 540 rates, with current data."""
        market = comparison.Market.load()
        glidepaths = comparison.Glidepaths.load(market, comparison.CURRENT, nominal_peak=True)
        high = market.high_cape()
        for cell in experiment_b_cells:
            rates = glidepaths.rates(article_name(cell.strategy_id))(60, 0)
            if cell.cape_regime == "HIGH":
                rates = rates[high]
            for name, probability in comparison.PERCENTILES.items():
                ours = 100 * float(cell.percentiles[Decimal(str(probability))])
                # The studies take the largest rate that fails in at most that share of the cohorts,
                # not the interpolated percentile of ``comparison.percentile``.
                largest = float(np.sort(rates)[int(probability * len(rates) + 1e-9)])
                missing = largest - ours
                # The search returns a rate that succeeds, just below the largest one.
                assert -1e-9 <= missing <= 100 * float(PART20_SWR_PRECISION), (
                    cell.strategy_id,
                    cell.cape_regime,
                    name,
                )

    def test_published_table_01(
        self, experiment_b_cells: tuple[SWRSearchResult, ...]
    ) -> None:
        """All 330 published values. The current data moves some of them up to 0.2 points.

        ``test_article_classification.py`` compares them with the data of the article.
        """
        cells = {
            (article_name(cell.strategy_id), cell.cape_regime): cell
            for cell in experiment_b_cells
        }
        table = comparison.load_tables()["part19_table01"]
        differences = []
        for (strategy,), row in table["rows"]:
            for column, published in zip(table["columns"], row, strict=True):
                group, name = column.split(" ")
                cell = cells[strategy, "ALL" if group == "all" else "HIGH"]
                probability = Decimal(str(comparison.PERCENTILES[name]))
                differences.append(abs(100 * float(cell.percentiles[probability]) - published))
        assert len(differences) == 330
        assert max(differences) < 0.2
        assert sum(differences) / len(differences) < 0.03

    # -----------------------------------------------------------------------
    # Cross-validation with Part 20 Experiment A
    # -----------------------------------------------------------------------

    def test_cross_validation_part20_experiment_a(
        self,
        experiment_b_cells: tuple[SWRSearchResult, ...],
        part20_experiment_a_cells: dict[str, Any],
    ) -> None:
        """Part 19 Experiment B cells at FV=0, CAPE>20 match Part 20 Experiment A failsafe.

        Overlap: 45 Part 19 Experiment B strategies at 60Y, FV=0, CAPE>20.
        All 45 are cross-validated against identical computation.
        """
        # Filter Part 19 cells to the overlapping condition
        overlap_cells = {
            cell.strategy_id: cell
            for cell in experiment_b_cells
            if cell.cape_regime == "HIGH"
        }

        assert len(overlap_cells) == 45, f"Expected 45 overlap cells, got {len(overlap_cells)}"

        mismatches = []
        for strategy_id, part19_cell in overlap_cells.items():
            part20_result = part20_experiment_a_cells.get(strategy_id)
            if part20_result is None:
                mismatches.append(f"{strategy_id}: missing from Part 20 Experiment A")
                continue

            # Compare failsafe values (should be exactly equal since same computation)
            if part19_cell.failsafe != part20_result.failsafe:
                mismatches.append(
                    f"{strategy_id}: Part19 failsafe={part19_cell.failsafe} "
                    f"!= Part20 failsafe={part20_result.failsafe}"
                )

        assert mismatches == []

    # -----------------------------------------------------------------------
    # Reporting
    # -----------------------------------------------------------------------

    def test_print_summary(self, experiment_b_cells: tuple[SWRSearchResult, ...]) -> None:
        """Print summary statistics for manual inspection."""
        print("\n" + "=" * 70)
        print("PART 19 EXPERIMENT B SUMMARY")
        print("=" * 70)
        print(f"Total cells: {len(experiment_b_cells)}")
        print("Strategies: 45 (21 static + 24 glidepath)")
        print(f"FV target: {PART19_EXPERIMENT_B_FV_TARGET}")
        print("CAPE conditions: ALL (1739), HIGH (416)")
        print(f"Horizon: {PART19_EXPERIMENT_B_HORIZON_YEARS}Y")
        print(f"Metrics: {[str(p) for p in PART19_EXPERIMENT_B_PERCENTILES]}")

        for cape in ("ALL", "HIGH"):
            subset = [c for c in experiment_b_cells if c.cape_regime == cape]
            failsafes = [c.failsafe for c in subset]
            p05s = [c.percentiles[Decimal("0.05")] for c in subset]
            print(f"\n  CAPE={cape}:")
            print(f"    failsafe: min={min(failsafes)*100:.2f}%, max={max(failsafes)*100:.2f}%")
            print(f"    p05: min={min(p05s)*100:.2f}%, max={max(p05s)*100:.2f}%")

        print("=" * 70)
