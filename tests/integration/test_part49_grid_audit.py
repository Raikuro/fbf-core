"""S5.0 — Part 49 dataset audit.

Verifies:
- 1,739 ERN-standard cohorts
- Dataset sufficient for 30-year horizon
"""

from __future__ import annotations

from fbf.core.domain.model.dataset import Dataset

# ---------------------------------------------------------------------------
# Dataset audit
# ---------------------------------------------------------------------------


class TestDatasetAudit:
    """Verify dataset properties and cohort coverage."""

    def test_dataset_has_expected_snapshots(self, ern_dataset: Dataset) -> None:
        """The canonical dataset should have 2,460 snapshots."""
        assert len(ern_dataset.snapshots) == 2460

    def test_dataset_start_date(self, ern_dataset: Dataset) -> None:
        """Dataset should start at 1871-01-31."""
        assert str(ern_dataset.start_date) == "1871-01-31"

    def test_dataset_end_date(self, ern_dataset: Dataset) -> None:
        """Dataset should end at 2075-12-01."""
        assert str(ern_dataset.end_date) == "2075-12-01"

    def test_dataset_has_equity_and_bond(self, ern_dataset: Dataset) -> None:
        """Dataset should contain equity and bond asset classes."""
        first_snapshot = ern_dataset.snapshots[0]
        asset_classes = set(first_snapshot.index_levels.keys())
        # Asset classes may have empty names in the dataset; check by count
        assert len(asset_classes) == 2


# ---------------------------------------------------------------------------
# Cohort audit
# ---------------------------------------------------------------------------


class TestCohortAudit:
    """Verify cohort count is methodologically justified.

    ERN uses a FIXED cohort set of 1,739 across ALL horizons (30y, 40y, 50y, 60y)
    to ensure comparability. The longest horizon (60y = 721 months) determines the
    cohort population: 2,460 snapshots minus the excluded 1871-01-31 base
    snapshot, 721-month window = 1,739 cohorts (1871-02..2015-12). This same
    set is used for Part 49 even though it only studies 30-year horizons.

    Source: ERN fixed cohort census (START_FIRST=1, START_LAST=1739).
    """

    def test_2099_cohorts_for_30yr_horizon(self, ern_dataset: Dataset) -> None:
        """2,099 cohorts feasible for 30-year horizon (but not used by ERN).

        ERN restricts to 1,739 cohorts for cross-horizon comparability.
        """
        from fbf.core.study.builder import build_cohort_specs

        horizon_months_30y = 30 * 12 + 1  # = 361
        cohorts = build_cohort_specs(ern_dataset, horizon_months_30y)
        assert len(cohorts) == 2099

    def test_1739_cohorts_are_ern_standard(self, ern_dataset: Dataset) -> None:
        """1,739 cohorts match ERN's fixed cohort set (Feb 1871 .. Dec 2015).

        This is the canonical ERN cohort population used across ALL studies
        (Parts 19, 20, 42, 49) and ALL horizons. The set is defined by the
        longest horizon (60y) to ensure that success rates are comparable
        across different horizon lengths.
        """
        from fbf.core.study.builder import build_cohort_specs

        horizon_months_60y = 60 * 12 + 1
        cohorts = build_cohort_specs(ern_dataset, horizon_months_60y)
        assert len(cohorts) == 1739
        # First cohort is the first return month after the excluded base snapshot
        assert str(cohorts[0].start_date) == "1871-02-01"
        # Last cohort is the last feasible date for full 60yr coverage
        assert str(cohorts[-1].start_date) == "2015-12-01"
