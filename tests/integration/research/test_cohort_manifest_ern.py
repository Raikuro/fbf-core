"""The cohort manifest of the articles, built from the canonical data."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

from fbf.core.datasets import load_canonical_dataset
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tests.support.ern.verified_manifest import ARTICLE_FEE, verified_manifest


class TestManifestContent:
    def test_manifest_cohort_count(self) -> None:
        manifest = verified_manifest()
        assert len(manifest.cohorts) == 1739

    def test_manifest_first_cohort(self) -> None:
        manifest = verified_manifest()
        first = manifest.cohorts[0]
        assert first.cohort_date == "1871-02-01"
        assert first.market_available is True
        # With the canonical Shiller CAPE, CAPE is now available from 1871-02-01
        assert first.cape_available is True
        assert first.cape_value is not None
        assert first.cape_regime == "BELOW_15"

    def test_manifest_statistics(self) -> None:
        manifest = verified_manifest()
        assert manifest.statistics["total_cohorts"] == 1739
        # Updated: all 1739 cohorts now have CAPE from cape_shiller.csv
        assert manifest.statistics["cape_available"] == 1739

    def test_manifest_is_deterministic(self) -> None:
        m1 = verified_manifest()
        m2 = verified_manifest.__wrapped__()
        assert m1.cohorts == m2.cohorts
        assert m1.statistics == m2.statistics

    def test_manifest_fee_is_the_fee_of_the_articles(self) -> None:
        manifest = verified_manifest()
        assert Decimal(str(manifest.fee)) == ARTICLE_FEE


class TestManifestCape:
    def test_market_available_count(self) -> None:
        manifest = verified_manifest()
        market_available = sum(1 for c in manifest.cohorts if c.market_available)
        assert market_available == 1739

    def test_cape_available_count(self) -> None:
        manifest = verified_manifest()
        cape_available = sum(1 for c in manifest.cohorts if c.cape_available)
        # Updated: all 1739 cohorts now have CAPE from cape_shiller.csv
        assert cape_available == 1739

    def test_regime_distribution(self) -> None:
        manifest = verified_manifest()
        regimes = Counter(c.cape_regime for c in manifest.cohorts if c.cape_available)
        # Verified v2.0 manifest with prior-month (CAPE t-1) classification.
        assert regimes["BELOW_15"] == 803
        assert regimes["MODERATE"] == 520
        assert regimes["HIGH"] == 358
        assert regimes["EXTREME"] == 58


class TestManifestIndexConvention:
    """Regression tests proving the manifest's start_month_index convention
    and corrected max_horizon computation.

    The manifest uses start_month_index = trajectory_index - 1.
    max_horizon = n_snapshots - trajectory_index = n_snapshots - (start_month_index + 1).
    """

    def test_start_month_index_offset(self) -> None:
        """start_month_index is trajectory_index - 1 for all cohorts."""

        manifest = verified_manifest()
        dataset = load_canonical_dataset(CANONICAL_DATA_DIR)
        traj_date_to_idx = {s.date.isoformat(): i for i, s in enumerate(dataset)}

        for entry in manifest.cohorts:
            traj_idx = traj_date_to_idx[entry.cohort_date]
            assert entry.start_month_index == traj_idx - 1, (
                f"{entry.cohort_date}: start_month_index={entry.start_month_index} "
                f"but trajectory_index={traj_idx}"
            )

    def test_max_horizon_formula(self) -> None:
        """max_horizon = n_snapshots - trajectory_index for all cohorts."""

        manifest = verified_manifest()
        dataset = load_canonical_dataset(CANONICAL_DATA_DIR)
        n = len(dataset)
        traj_date_to_idx = {s.date.isoformat(): i for i, s in enumerate(dataset)}

        for entry in manifest.cohorts:
            traj_idx = traj_date_to_idx[entry.cohort_date]
            expected = n - traj_idx
            assert entry.max_horizon_months == expected, (
                f"{entry.cohort_date}: max_horizon={entry.max_horizon_months} "
                f"but expected {expected} (n={n}, traj_idx={traj_idx})"
            )

    def test_first_cohort_max_horizon(self) -> None:
        """1871-02-01: trajectory index 1, max_horizon = 2460 - 1 = 2459."""
        manifest = verified_manifest()
        first = manifest.cohorts[0]
        assert first.cohort_date == "1871-02-01"
        assert first.max_horizon_months == 2459

    def test_2015_10_01_max_horizon(self) -> None:
        """2015-10-01: trajectory index 1737, max_horizon = 2460 - 1737 = 723."""
        manifest = verified_manifest()
        entry = next(c for c in manifest.cohorts if c.cohort_date == "2015-10-01")
        assert entry.max_horizon_months == 723

    def test_2015_11_01_max_horizon(self) -> None:
        """2015-11-01: trajectory index 1738, max_horizon = 2460 - 1738 = 722."""
        manifest = verified_manifest()
        entry = next(c for c in manifest.cohorts if c.cohort_date == "2015-11-01")
        assert entry.max_horizon_months == 722

    def test_2015_12_01_max_horizon(self) -> None:
        """2015-12-01: trajectory index 1739, max_horizon = 2460 - 1739 = 721."""
        manifest = verified_manifest()
        entry = next(c for c in manifest.cohorts if c.cohort_date == "2015-12-01")
        assert entry.max_horizon_months == 721

    def test_60y_eligibility_count(self) -> None:
        """All 1,739 cohorts have max_horizon >= 721 (full 60-year coverage)."""
        manifest = verified_manifest()
        eligible = sum(1 for c in manifest.cohorts if c.max_horizon_months >= 721)
        assert eligible == 1739

    def test_2015_12_01_covers_60y(self) -> None:
        """2015-12-01 has max_horizon=721 (full 60-year coverage)."""
        manifest = verified_manifest()
        entry = next(c for c in manifest.cohorts if c.cohort_date == "2015-12-01")
        assert entry.max_horizon_months == 721
        assert entry.max_horizon_months >= 721

    def test_no_systematic_offset(self) -> None:
        """max_horizon - (n_snapshots - trajectory_index) == 0 for all cohorts."""

        manifest = verified_manifest()
        dataset = load_canonical_dataset(CANONICAL_DATA_DIR)
        n = len(dataset)
        traj_date_to_idx = {s.date.isoformat(): i for i, s in enumerate(dataset)}

        for entry in manifest.cohorts:
            traj_idx = traj_date_to_idx[entry.cohort_date]
            correct = n - traj_idx
            assert entry.max_horizon_months == correct, (
                f"{entry.cohort_date}: off by {entry.max_horizon_months - correct}"
            )

    def test_horizon_eligibility_h720(self) -> None:
        """h720 eligibility = 1739 (all cohorts have max_horizon >= 720)."""
        manifest = verified_manifest()
        assert manifest.statistics["horizon_eligibility"]["h720"] == 1739
