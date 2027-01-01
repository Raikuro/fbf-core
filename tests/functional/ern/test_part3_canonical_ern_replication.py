"""ERN Part 3 E2E replication — canonical 2026 and historical 2016.

Executes the 4 ERN Part 3 experiment configurations (A-D) with the
21-equity-weight grid. The historical 2016 replication validates against the
six published numerical anchors; the canonical 2026 study asserts its own
deterministic regression snapshots.

The 4 experiments are specific (WR, FV) pairs - NOT a Cartesian product:

    Exp A: 4% SWR, 0% TV (depletion)
    Exp B: 4% SWR, 50% TV
    Exp C: 3.5% SWR, 50% TV
    Exp D: 3.25% SWR, 50% TV

Each experiment runs 21 equity allocations (0-100% in 5% steps) x 2 horizons
(30Y, 60Y) x 1,739 canonical cohorts = 168 ERN parameter cells total.

Published anchors (see docs/ERN_METHODOLOGY.md section 2):

    Overall (no CAPE condition):
        C, 60Y, 100% equity -> 96%

    CAPE 20-30 conditioned:
        A, 30Y, 100% equity -> 89%
        A, 60Y, 100% equity -> 72%
        B, 60Y, 100% equity -> 71%
        C, 60Y, 100% equity -> 88%
        D, 60Y, 100% equity -> 97%

The published 97% is the D/60Y/CAPE20-30 result, not the D overall-population
result. D overall is retained as a diagnostic and is never compared with 97%.

The canonical 2026 study is ``examples/studies/ern_part3_replication.yaml``. The
historical 2016 replication is ``ern_part3_2016.yaml``, with a September 2016
cutoff and the Article Part 1 forward projections.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core import (
    StudyConfiguration,
    StudyDefinition,
    cohort_start_states,
    open_study,
    run_cohort_batch,
)
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.cape_regime import CapeRegime, classify_cape_regime
from fbf.core.study.builder import build_study_plan
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DATA_DIR = "data/inputs/ern"
INITIAL_WEALTH = Money(Decimal(1000000), Currency.EUR)
EXPENSE_RATIO = Decimal("0.0005")
# Cohorts of one batch, to bound the memory of the plans.
BATCH_COHORTS = 100

# Tolerance for anchor comparison: 1 percentage point.
ANCHOR_TOLERANCE = Decimal("0.01")


def _load_study(name: str) -> StudyConfiguration:
    return StudyConfiguration.from_mapping(load_yaml(Path("examples/studies") / name))


_CANONICAL_CONFIG = _load_study("ern_part3_replication.yaml")
_HISTORICAL_2016_CONFIG = _load_study("ern_part3_2016.yaml")


def _experiment_pairs(config: Any) -> dict[str, tuple[Decimal, Decimal]]:
    if config.experiments is None:
        raise RuntimeError("A Part 3 study must define experiments")
    return {
        experiment.id: (experiment.withdrawal_rate, experiment.final_value_target)
        for experiment in config.experiments
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _CellResult:
    rate: Decimal
    successes: int
    total: int


@dataclass(frozen=True)
class _Part3Metrics:
    """Lightweight Part 3 execution metrics retained by the E2E tests."""

    total_units: int
    n_cohorts: int
    n_params: int
    equities: frozenset[Decimal]
    horizons: frozenset[int]
    wr_fv_pairs: frozenset[tuple[Decimal, Decimal]]
    all_units_have_configured_expense_ratio: bool
    a30_high: _CellResult
    a60_high: _CellResult
    b60_high: _CellResult
    c60_overall: _CellResult
    c60_high: _CellResult
    d60_high: _CellResult
    d60_overall: _CellResult


def _rate(successes: int, total: int) -> Decimal:
    if total == 0:
        return Decimal(0)
    return Decimal(str(successes)) / Decimal(str(total))


@pytest.fixture(scope="class")
def part3_metrics(request: pytest.FixtureRequest) -> _Part3Metrics:
    """Execute Part 3 and retain only lightweight metrics for assertions."""
    assert request.cls is not None
    config: StudyConfiguration = request.cls.CONFIG
    experiments: dict[str, tuple[Decimal, Decimal]] = request.cls.EXPERIMENTS

    study = open_study(StudyDefinition(config, INITIAL_WEALTH), DATA_DIR, files=article_files())
    states = cohort_start_states(study)
    cells = tuple(
        (
            Decimal(str(pc.values["withdrawal_rate"])),
            Decimal(str(pc.values["final_value_target"])),
            int(str(pc.values["horizon_years"])),
            Decimal(str(pc.values["equity_allocation"])),
        )
        for pc in study.param_configs
    )

    total_units = 0
    totals: Counter[tuple[Any, ...]] = Counter()
    successes: Counter[tuple[Any, ...]] = Counter()
    high_totals: Counter[tuple[Any, ...]] = Counter()
    high_successes: Counter[tuple[Any, ...]] = Counter()
    for first in range(0, len(study.cohorts), BATCH_COHORTS):
        batch = run_cohort_batch(
            study, range(first, min(first + BATCH_COHORTS, len(study.cohorts)))
        )
        total_units += len(batch.outcomes)
        for outcome in batch.outcomes:
            cell = cells[outcome.configuration_index]
            totals[cell] += 1
            successes[cell] += outcome.success
            cape = states[outcome.cohort_index].cape
            if cape is not None and classify_cape_regime(cape) is CapeRegime.HIGH:
                high_totals[cell] += 1
                high_successes[cell] += outcome.success

    def cell_result(
        experiment_id: str, horizon: int, *, high: bool = True
    ) -> _CellResult:
        key = (*experiments[experiment_id], horizon, Decimal("1.0"))
        total = (high_totals if high else totals)[key]
        success = (high_successes if high else successes)[key]
        assert total > 0, f"No cohorts for {key}"
        return _CellResult(
            rate=_rate(success, total), successes=success, total=total
        )

    first_cohort = study.cohorts[0].start_date
    built = build_study_plan(
        config,
        DATA_DIR,
        INITIAL_WEALTH,
        cohort_filter=lambda cohort: cohort.start_date == first_cohort,
        files=article_files(),
    )

    return _Part3Metrics(
        total_units=total_units,
        n_cohorts=len(study.cohorts),
        n_params=len(study.param_configs),
        equities=frozenset(equity for _, _, _, equity in cells),
        horizons=frozenset(horizon for _, _, horizon, _ in cells),
        wr_fv_pairs=frozenset((wr, fv) for wr, fv, _, _ in cells),
        all_units_have_configured_expense_ratio=all(
            unit.expense_ratio == EXPENSE_RATIO for unit in built.plan
        ),
        a30_high=cell_result("A", 30),
        a60_high=cell_result("A", 60),
        b60_high=cell_result("B", 60),
        c60_overall=cell_result("C", 60, high=False),
        c60_high=cell_result("C", 60),
        d60_high=cell_result("D", 60),
        d60_overall=cell_result("D", 60, high=False),
    )


def _assert_anchor(
    label: str,
    cell: _CellResult,
    expected: Decimal,
) -> None:
    assert abs(cell.rate - expected) <= ANCHOR_TOLERANCE, (
        f"Anchor {label}: expected ~{expected}, got {cell.rate} "
        f"({cell.successes}/{cell.total})"
    )


def _assert_counts(
    label: str,
    cell: _CellResult,
    successes: int,
    total: int,
) -> None:
    assert (cell.successes, cell.total) == (successes, total), (
        f"Canonical regression {label}: expected {successes}/{total}, "
        f"got {cell.successes}/{cell.total}"
    )


# ---------------------------------------------------------------------------
# Shared replication tests
# ---------------------------------------------------------------------------


class _Part3ReplicationBase:
    """Shared structure and diagnostic tests for a Part 3 replication."""

    CONFIG: Any
    EXPERIMENTS: dict[str, tuple[Decimal, Decimal]]

    def test_all_experiments_execute(self, part3_metrics: _Part3Metrics) -> None:
        """All parameter cells execute without error."""
        assert part3_metrics.total_units == (
            part3_metrics.n_cohorts * part3_metrics.n_params
        )

    def test_all_units_use_configured_expense_ratio(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """The configured 0.05% annual fee reaches every planned unit."""
        assert self.CONFIG.expense_ratio == EXPENSE_RATIO
        assert part3_metrics.all_units_have_configured_expense_ratio

    def test_cohort_count(self, part3_metrics: _Part3Metrics) -> None:
        """The 1,739 cohorts of the article are present."""
        assert part3_metrics.n_cohorts == 1739

    def test_equity_weight_count(self, part3_metrics: _Part3Metrics) -> None:
        """21 equity weights are materialized in the parameter configs."""
        assert len(part3_metrics.equities) == 21
        for w in self.CONFIG.allocation_policy_values:
            assert w in part3_metrics.equities, f"Missing equity weight {w}"

    def test_horizon_count(self, part3_metrics: _Part3Metrics) -> None:
        """2 horizons (30Y, 60Y) are materialized."""
        assert part3_metrics.horizons == {30, 60}

    def test_experiment_cell_count(self, part3_metrics: _Part3Metrics) -> None:
        """4 explicit A-D pairs x 21 equity x 2 H = 168 param configs."""
        assert part3_metrics.n_params == 168

    def test_ern_experiment_params_present(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """All 4 ERN experiment (WR, FV) pairs exist in the parameter grid."""
        for exp_id, (wr, fv) in self.EXPERIMENTS.items():
            assert (wr, fv) in part3_metrics.wr_fv_pairs, (
                f"ERN experiment {exp_id} (WR={wr}, FV={fv}) not in grid"
            )

    def test_D_60Y_overall_diagnostic_is_not_published_anchor(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """D overall is a diagnostic; the published 97% belongs to CAPE 20-30."""
        assert part3_metrics.d60_overall.total == part3_metrics.n_cohorts
        assert (
            part3_metrics.d60_overall.successes
            >= part3_metrics.d60_high.successes
        )
        assert part3_metrics.d60_overall.rate >= part3_metrics.d60_high.rate, (
            f"D/60Y/overall diagnostic: {part3_metrics.d60_overall.rate} "
            f"({part3_metrics.d60_overall.successes}/"
            f"{part3_metrics.d60_overall.total}); "
            f"D/60Y/CAPE20-30: {part3_metrics.d60_high.rate} "
            f"({part3_metrics.d60_high.successes}/"
            f"{part3_metrics.d60_high.total})"
        )
        # Deliberately no comparison with 0.97: that is the HIGH-regime anchor.


# ---------------------------------------------------------------------------
# Test classes
# ---------------------------------------------------------------------------


@pytest.mark.ern_e2e
class TestPart3CanonicalERNReplication(_Part3ReplicationBase):
    """Canonical 2026 Part 3 study with its current assumptions.

    These tests are deterministic regression snapshots of the canonical study.
    They do not compare canonical outputs against the historical 2016 article
    anchors; those comparisons are recorded as diagnostics in the methodology
    documentation and the audit report.
    """

    CONFIG = _CANONICAL_CONFIG
    EXPERIMENTS = _experiment_pairs(_CANONICAL_CONFIG)

    def test_canonical_A_30Y_CAPE20_30(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Canonical A/30Y/CAPE20-30 regression snapshot."""
        _assert_counts("A/30Y/CAPE20-30", part3_metrics.a30_high, 321, 358)

    def test_canonical_A_60Y_CAPE20_30(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Canonical A/60Y/CAPE20-30 regression snapshot."""
        _assert_counts("A/60Y/CAPE20-30", part3_metrics.a60_high, 258, 358)

    def test_canonical_B_60Y_CAPE20_30(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Canonical B/60Y/CAPE20-30 regression snapshot."""
        _assert_counts("B/60Y/CAPE20-30", part3_metrics.b60_high, 256, 358)

    def test_canonical_C_60Y_overall(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Canonical C/60Y/overall regression snapshot."""
        _assert_counts(
            "C/60Y/overall", part3_metrics.c60_overall, 1700, 1739
        )

    def test_canonical_C_60Y_CAPE20_30(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Canonical C/60Y/CAPE20-30 regression snapshot."""
        _assert_counts("C/60Y/CAPE20-30", part3_metrics.c60_high, 328, 358)

    def test_canonical_D_60Y_CAPE20_30(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Canonical D/60Y/CAPE20-30 regression snapshot."""
        _assert_counts("D/60Y/CAPE20-30", part3_metrics.d60_high, 349, 358)

    def test_canonical_D_60Y_overall(self, part3_metrics: _Part3Metrics) -> None:
        """Canonical D/60Y/overall diagnostic regression snapshot."""
        _assert_counts("D/60Y/overall", part3_metrics.d60_overall, 1727, 1739)


@pytest.mark.ern_e2e
class TestPart32016ERNReplication(_Part3ReplicationBase):
    """Historical 2016 Part 3 replication with article-era assumptions."""

    CONFIG = _HISTORICAL_2016_CONFIG
    EXPERIMENTS = _experiment_pairs(_HISTORICAL_2016_CONFIG)

    def test_anchor_A_30Y_CAPE20_30(self, part3_metrics: _Part3Metrics) -> None:
        """Anchor A: 4% SWR, 0% TV, 30Y, 100% equity, CAPE 20-30 -> 89%."""
        _assert_anchor(
            "A/30Y/CAPE20-30", part3_metrics.a30_high, Decimal("0.89")
        )

    def test_anchor_A_60Y_CAPE20_30(self, part3_metrics: _Part3Metrics) -> None:
        """Anchor A: 4% SWR, 0% TV, 60Y, 100% equity, CAPE 20-30 -> 72%."""
        _assert_anchor(
            "A/60Y/CAPE20-30", part3_metrics.a60_high, Decimal("0.72")
        )

    def test_anchor_B_60Y_CAPE20_30(self, part3_metrics: _Part3Metrics) -> None:
        """Anchor B: 4% SWR, 50% TV, 60Y, 100% equity, CAPE 20-30 -> 71%."""
        _assert_anchor(
            "B/60Y/CAPE20-30", part3_metrics.b60_high, Decimal("0.71")
        )

    def test_anchor_C_60Y_overall(self, part3_metrics: _Part3Metrics) -> None:
        """Anchor C: 3.5% SWR, 50% TV, 60Y, 100% equity, Overall -> 96%."""
        _assert_anchor(
            "C/60Y/overall", part3_metrics.c60_overall, Decimal("0.96")
        )

    def test_anchor_C_60Y_CAPE20_30(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Anchor C: 3.5% SWR, 50% TV, 60Y, 100% equity, CAPE 20-30 -> 88%."""
        _assert_anchor(
            "C/60Y/CAPE20-30", part3_metrics.c60_high, Decimal("0.88")
        )

    def test_anchor_D_60Y_CAPE20_30(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Anchor D: 3.25% SWR, 50% TV, 60Y, 100% equity, CAPE 20-30 -> 97%."""
        _assert_anchor(
            "D/60Y/CAPE20-30", part3_metrics.d60_high, Decimal("0.97")
        )

    def test_2016_exact_regression_counts(
        self, part3_metrics: _Part3Metrics
    ) -> None:
        """Exact 2016 counts under prior-month (CAPE t-1) classification."""
        _assert_counts("A/30Y/CAPE20-30", part3_metrics.a30_high, 320, 358)
        _assert_counts("A/60Y/CAPE20-30", part3_metrics.a60_high, 258, 358)
        _assert_counts("B/60Y/CAPE20-30", part3_metrics.b60_high, 255, 358)
        _assert_counts("C/60Y/overall", part3_metrics.c60_overall, 1674, 1739)
        _assert_counts("C/60Y/CAPE20-30", part3_metrics.c60_high, 317, 358)
        _assert_counts("D/60Y/CAPE20-30", part3_metrics.d60_high, 348, 358)
        _assert_counts("D/60Y/overall", part3_metrics.d60_overall, 1722, 1739)
