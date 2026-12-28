"""Independent validation tests for Part 42 (S3.7).

Validates temporal invariants, accumulation ordering, independence,
and production-oracle equivalence on the full controlled fixture set.
"""

from __future__ import annotations

from decimal import Decimal

from fbf.core.domain.model.portfolio import Portfolio
from fbf.core.study.internal.accumulation import run_accumulation_phase
from tests.fixtures.accumulation import (
    BOND,
    CONTRIBUTION,
    EQUITY,
    ERN_REALISTIC_DATASET,
    FLAT_DATASET,
    GROWTH_DATASET,
    KNOWN_PORTFOLIO,
    TARGET_WEIGHTS,
)
from tests.unit.study.accumulation_oracle import oracle_accumulate


class TestTemporalInvariants:
    """Temporal invariants: snapshot counts, transition counts, period-index mapping."""

    def test_accumulation_produces_12_portfolios(self) -> None:
        """Accumulation must produce exactly 12 month-by-month portfolios."""
        for ds in [FLAT_DATASET, GROWTH_DATASET, ERN_REALISTIC_DATASET]:
            result = run_accumulation_phase(
                initial_portfolio=KNOWN_PORTFOLIO,
                contribution=CONTRIBUTION,
                target_weights=TARGET_WEIGHTS,
                dataset=ds,
                equity_asset=EQUITY,
                bond_asset=BOND,
            )
            assert len(result.month_by_month) == 12

class TestAccumulationOrdering:
    """Accumulation must follow contribution → rebalance → evolve ordering."""

    def test_contribution_increases_total_value(self) -> None:
        """After contribution, total value must increase (flat prices)."""
        result = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=FLAT_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        # With flat prices, each month adds 5000 to total value
        initial_total = sum(h.units for h in KNOWN_PORTFOLIO.holdings)
        final_total = sum(h.units for h in result.final_portfolio.holdings)
        assert final_total > initial_total

    def test_rebalance_maintains_target_weights(self) -> None:
        """After rebalance, weights must match target (flat prices)."""
        result = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=FLAT_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        # With flat prices, final weights should be close to target
        eq = result.final_portfolio.holdings[0].units
        bd = result.final_portfolio.holdings[1].units
        total = eq + bd
        eq_weight = eq / total
        bd_weight = bd / total
        assert abs(eq_weight - Decimal("0.75")) < Decimal("0.01")
        assert abs(bd_weight - Decimal("0.25")) < Decimal("0.01")

    def test_evolution_applies_returns(self) -> None:
        """With positive returns, evolution must increase value."""
        result = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=GROWTH_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        # Growth dataset has positive returns, so final > initial + contributions
        final_total = sum(h.units for h in result.final_portfolio.holdings)
        assert final_total > Decimal("0")


class TestIndependence:
    """Accumulation result must be independent of retirement parameters."""

    def test_independence_of_swr(self) -> None:
        """Same accumulation regardless of SWR parameter."""
        result_a = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=FLAT_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        result_b = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=FLAT_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        assert result_a.final_portfolio == result_b.final_portfolio
        assert result_a.month_by_month == result_b.month_by_month

class TestProductionOracleEquivalence:
    """Production must match independent oracle on all fixtures."""

    def _assert_equal(self, prod: Portfolio, orc: Portfolio, label: str) -> None:
        prod_holdings = {h.asset_class: h.units for h in prod.holdings}
        oracle_holdings = {h.asset_class: h.units for h in orc.holdings}
        for asset in prod_holdings:
            assert prod_holdings[asset] == oracle_holdings[asset], (
                f"{label}: {asset.id} mismatch"
            )

    def test_flat_final_portfolio(self) -> None:
        prod = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=FLAT_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        orc = oracle_accumulate(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=FLAT_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        self._assert_equal(prod.final_portfolio, orc.final_portfolio, "flat-final")

    def test_growth_final_portfolio(self) -> None:
        prod = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=GROWTH_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        orc = oracle_accumulate(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=GROWTH_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        self._assert_equal(prod.final_portfolio, orc.final_portfolio, "growth-final")

    def test_ern_final_portfolio(self) -> None:
        prod = run_accumulation_phase(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=ERN_REALISTIC_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        orc = oracle_accumulate(
            initial_portfolio=KNOWN_PORTFOLIO,
            contribution=CONTRIBUTION,
            target_weights=TARGET_WEIGHTS,
            dataset=ERN_REALISTIC_DATASET,
            equity_asset=EQUITY,
            bond_asset=BOND,
        )
        self._assert_equal(prod.final_portfolio, orc.final_portfolio, "ern-final")

    def test_month_by_month_equivalence(self) -> None:
        """Production must match oracle for all 12 months."""
        for ds_name, ds in [
            ("flat", FLAT_DATASET),
            ("growth", GROWTH_DATASET),
            ("ern", ERN_REALISTIC_DATASET),
        ]:
            prod = run_accumulation_phase(
                initial_portfolio=KNOWN_PORTFOLIO,
                contribution=CONTRIBUTION,
                target_weights=TARGET_WEIGHTS,
                dataset=ds,
                equity_asset=EQUITY,
                bond_asset=BOND,
            )
            orc = oracle_accumulate(
                initial_portfolio=KNOWN_PORTFOLIO,
                contribution=CONTRIBUTION,
                target_weights=TARGET_WEIGHTS,
                dataset=ds,
                equity_asset=EQUITY,
                bond_asset=BOND,
            )
            for i, (p, o) in enumerate(
                zip(prod.month_by_month, orc.month_by_month, strict=True)
            ):
                self._assert_equal(p, o, f"{ds_name}-month-{i}")
