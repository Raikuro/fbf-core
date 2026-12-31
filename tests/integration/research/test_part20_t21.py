"""T2.1 unit tests — Part 20 strategy universe, populations, percentiles, bisection, classification.

These tests run in the normal suite (no RUN_ERN_E2E) and cover pure
functions and structural helpers without executing the full audit grid.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.execution import ExecutionOptions, iter_execute_study_plan
from fbf.core.research.part3_planner import (
    CohortManifest,
    CohortManifestEntry,
)
from fbf.core.research.part20_aggregation import (
    PART20_FAILURE_PROBABILITIES,
    classify_displayed_value,
    percentile_swrs,
    swr_at_failure_probability,
    to_displayed_failure_percent,
    to_displayed_percent,
)
from fbf.core.research.part20_anchors import compare_anchor, structural_checks
from fbf.core.research.part20_audit_spec import (
    AuditAnchor,
    FixedSWRSpec,
    PercentileSearchSpec,
    UnsupportedSpec,
    load_part20_audit_spec,
)
from fbf.core.research.part20_pipeline import (
    PART20_SWR_DOMAIN_MIN,
    PART20_SWR_PRECISION,
    bisect_per_pair,
    default_max_steps,
)
from fbf.core.research.part20_planner import (
    PART20_EXPENSE_RATIO,
    Part20ExecutionContext,
    build_cohort_populations,
    load_part20_manifest,
)
from fbf.core.research.part20_strategies import (
    PART20_GLIDEPATH_COUNT,
    PART20_STATIC_COUNT,
    PART20_STRATEGY_COUNT,
    part20_strategy_universe,
)
from fbf.core.study.builder import BuiltStudy
from tests.support.ern.verified_manifest import verified_manifest_path
from tests.support.yaml import load_yaml

MANIFEST_PATH = verified_manifest_path()
AUDIT_SPEC_PATH = Path("tests/fixtures/ern_part20_e2e_audit.yaml")


def _entry(
    cohort_date: str,
    cape: Decimal | None,
    *,
    cape_available: bool = True,
) -> CohortManifestEntry:
    return CohortManifestEntry(
        cohort_date=cohort_date,
        market_available=True,
        cape_available=cape_available,
        cape_value=cape,
        cape_regime="HIGH" if cape is not None and cape > Decimal(20) else "BELOW_15",
        start_month_index=0,
        max_horizon_months=720,
    )


def _manifest(entries: tuple[CohortManifestEntry, ...]) -> CohortManifest:
    return CohortManifest(
        version="test",
        description="test",
        market_source="test",
        cape_source="test",
        fee=0.0005,
        statistics={},
        cohorts=entries,
    )


def _e_anchor(
    *,
    metric: str = "portfolio_y2",
    unit: str = "usd",
    scenario: str | None = "bear_bull",
    horizon_years: int | None = 10,
) -> AuditAnchor:
    return AuditAnchor(
        experiment="E",
        strategy="gp_070_090_annual",
        metric=metric,
        horizon_years=horizon_years,
        final_value_target=None,
        cape_regime="N/A",
        published=Decimal(733314),
        unit=unit,
        scenario=scenario,
    )


class TestStrategyUniverse:
    def test_counts(self) -> None:
        universe = part20_strategy_universe()
        assert len(universe) == 53
        assert PART20_STATIC_COUNT == 21
        assert PART20_GLIDEPATH_COUNT == 32
        assert PART20_STRATEGY_COUNT == 53

    def test_unique_ids(self) -> None:
        ids = [s.id for s in part20_strategy_universe()]
        assert len(set(ids)) == 53

    def test_static_equity_steps(self) -> None:
        statics = [s for s in part20_strategy_universe() if s.is_static]
        equities = sorted(
            s.equity_allocation for s in statics if s.equity_allocation is not None
        )
        expected = [Decimal(i) / Decimal(100) for i in range(0, 105, 5)]
        assert equities == expected

    def test_kitces_0111_present(self) -> None:
        ids = {s.id for s in part20_strategy_universe()}
        assert "gp_030_070_0.00111_passive" in ids
        assert "gp_020_060_0.00111_passive" in ids

    def test_active_count(self) -> None:
        actives = [s for s in part20_strategy_universe() if s.is_active]
        # 6 start/end combos × 2 slopes × 1 active mode = 12
        assert len(actives) == 12


class TestAuditSpec:
    def test_loads_fixture(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        assert sorted(exp.id for exp in spec.experiments) == ["A", "B", "C", "D", "E"]
        assert spec.structural_counts.total_cohorts == 1739
        assert spec.structural_counts.cape_high == 416
        assert spec.structural_counts.strategy_count == 53

    def test_anchor_counts(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        assert len(spec.anchors_for("A")) == 10
        assert len(spec.anchors_for("B")) == 11
        assert len(spec.anchors_for("C")) == 42
        assert len(spec.anchors_for("D")) == 6
        assert len(spec.anchors_for("E")) == 18
        assert len(spec.anchors) == 87

    def test_experiment_kinds(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        assert isinstance(spec.experiment("A"), PercentileSearchSpec)
        assert isinstance(spec.experiment("B"), PercentileSearchSpec)
        assert isinstance(spec.experiment("C"), FixedSWRSpec)
        assert isinstance(spec.experiment("D"), PercentileSearchSpec)
        assert isinstance(spec.experiment("E"), UnsupportedSpec)

    def test_c_fixed_swrs(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        exp_c = spec.experiment("C")
        assert isinstance(exp_c, FixedSWRSpec)
        assert exp_c.fixed_swrs == (
            Decimal("0.03"),
            Decimal("0.0325"),
            Decimal("0.035"),
            Decimal("0.0375"),
            Decimal("0.04"),
        )
        assert exp_c.horizons_years == (60, 30)

    def test_d_reuse_from_a(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        exp_d = spec.experiment("D")
        assert isinstance(exp_d, PercentileSearchSpec)
        assert exp_d.reuse_from == "A"
        assert exp_d.fv_targets == (Decimal(0), Decimal("0.5"), Decimal(1))

    def test_e_cases_and_gaps(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        exp_e = spec.experiment("E")
        assert isinstance(exp_e, UnsupportedSpec)
        assert len(exp_e.cases) == 4
        assert {(case.id, case.strategy, case.sequence) for case in exp_e.cases} == {
            ("bear_bull_glidepath", "gp_070_090_annual", "bear_bull"),
            ("bear_bull_static_080", "static_080", "bear_bull"),
            ("bull_bear_glidepath", "gp_070_090_annual", "bull_bear"),
            ("bull_bear_static_080", "static_080", "bull_bear"),
        }
        assert len(exp_e.capability_gaps) == 4
        joined = " ".join(exp_e.capability_gaps).lower()
        assert "not accepted into the canonical" in joined
        assert "review-only" in joined
        assert "published" in joined
        assert "canonical acceptance matrix" in joined
        assert "arbitrary synthetic sequences" in joined
        assert "not exposed as an execution frequency" not in joined
        assert "no annual rebalance step schedule" not in joined
        assert "require annual-rebalance mechanics" not in joined

    def test_e_anchor_inventory(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        anchors = spec.anchors_for("E")
        expected_metric_counts = {
            "portfolio_y2": 2,
            "portfolio_y10": 4,
            "total_withdrawals": 4,
            "withdrawal_source_stock": 4,
            "withdrawal_source_bond": 4,
        }
        assert len(anchors) == 18
        assert {a.metric for a in anchors} == set(expected_metric_counts)
        assert {
            metric: sum(a.metric == metric for a in anchors)
            for metric in expected_metric_counts
        } == expected_metric_counts
        assert {(a.scenario, a.strategy) for a in anchors} == {
            ("bear_bull", "gp_070_090_annual"),
            ("bear_bull", "static_080"),
            ("bull_bear", "gp_070_090_annual"),
            ("bull_bear", "static_080"),
        }
        assert all(a.horizon_years == 10 for a in anchors)
        assert all(
            a.unit
            == (
                "usd"
                if a.metric
                in {"portfolio_y2", "portfolio_y10", "total_withdrawals"}
                else "percent_1dp"
            )
            for a in anchors
        )
        assert all(
            a.published == Decimal(383240)
            for a in anchors
            if a.metric == "total_withdrawals"
        )
        bull_bear_static_bond = next(
            a
            for a in anchors
            if a.scenario == "bull_bear"
            and a.strategy == "static_080"
            and a.metric == "withdrawal_source_bond"
        )
        assert bull_bear_static_bond.published == Decimal("-15.1")

    def test_e_invalid_metric_rejected(self) -> None:
        with pytest.raises(ValueError, match="E anchor metric"):
            _e_anchor(metric="stock_allocation", unit="percent_1dp")

    def test_e_invalid_unit_rejected(self) -> None:
        with pytest.raises(ValueError, match="unit"):
            _e_anchor(metric="portfolio_y2", unit="percent_1dp")

    @pytest.mark.parametrize("scenario", [None, "sideways"])
    def test_e_invalid_scenario_rejected(self, scenario: str | None) -> None:
        with pytest.raises(ValueError, match="scenario"):
            _e_anchor(scenario=scenario)

    @pytest.mark.parametrize("horizon", [None, 9])
    def test_e_invalid_horizon_rejected(self, horizon: int | None) -> None:
        with pytest.raises(ValueError, match="horizon_years"):
            _e_anchor(horizon_years=horizon)

    def test_invalid_unit_rejected(self) -> None:
        with pytest.raises(ValueError, match="invalid unit"):
            AuditAnchor(
                experiment="A",
                strategy="static_075",
                metric="failsafe",
                horizon_years=60,
                final_value_target=Decimal(0),
                cape_regime="HIGH",
                published=Decimal("3.25"),
                unit="basis_points",
            )


@pytest.mark.skipif(not MANIFEST_PATH.is_file(), reason="manifest not present")
class TestCohortPopulations:
    def test_counts(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        manifest = load_part20_manifest(MANIFEST_PATH)
        pops = build_cohort_populations(manifest)
        counts = spec.structural_counts
        assert len(pops.all_dates) == counts.total_cohorts
        assert len(pops.cape_available_dates) == counts.cape_available
        assert len(pops.high_dates) == counts.cape_high
        assert len(pops.low_dates) == counts.cape_available - counts.cape_high
        assert (
            pops.excluded_no_cape
            == counts.total_cohorts - counts.cape_available
        )

    def test_high_and_low_partition(self) -> None:
        manifest = load_part20_manifest(MANIFEST_PATH)
        pops = build_cohort_populations(manifest)
        combined = set(pops.high_dates) | set(pops.low_dates)
        assert len(combined) == len(pops.high_dates) + len(pops.low_dates)
        assert combined == set(pops.cape_available_dates)

    def test_cape_uses_prior_month(self) -> None:
        """Binary populations classify CAPE at t-1, not the cohort month."""
        manifest = _manifest(
            (
                _entry("1871-01-01", Decimal(25)),
                _entry("1871-02-01", Decimal(19)),
                _entry("1871-03-01", Decimal(25)),
            )
        )
        pops = build_cohort_populations(manifest)
        # January has no prior cohort, so its own value is the boundary fallback.
        assert pops.high_dates == ("1871-01-01", "1871-02-01")
        assert pops.low_dates == ("1871-03-01",)

    def test_missing_prior_cape_excludes_cohort(self) -> None:
        manifest = _manifest(
            (
                _entry("1871-01-01", Decimal(25)),
                _entry("1871-03-01", Decimal(25)),
            )
        )
        pops = build_cohort_populations(manifest)
        assert pops.cape_available_dates == ("1871-01-01",)
        assert pops.high_dates == ("1871-01-01",)
        assert pops.low_dates == ()

    def test_real_manifest_lagged_counts(self) -> None:
        pops = build_cohort_populations(load_part20_manifest(MANIFEST_PATH))
        assert len(pops.high_dates) == 416
        assert len(pops.low_dates) == 1323
        assert pops.high_dates[0] == "1898-09-01"

    def test_effective_horizon_and_prior_month_base(self) -> None:
        """A 60Y request is 721 snapshots: 720 returns plus the base."""
        from datetime import date

        from fbf.core.datasets import load_canonical_dataset

        trajectory = load_canonical_dataset(Path("data/inputs/ern"))
        ctx = Part20ExecutionContext.create(MANIFEST_PATH, trajectory)

        assert ctx.effective_horizon("2015-12-01", 721) == 721
        assert ctx.effective_horizon("2015-11-01", 721) == 721
        assert ctx.effective_horizon("1871-02-01", 721) == 721
        assert ctx.effective_horizon("2015-12-01", 361) == 361

        last = ctx.dataset_for(
            "2015-12-01", ctx.effective_horizon("2015-12-01", 721)
        )
        assert len(last.snapshots) == 721
        assert last.snapshots[0].date == date(2015, 11, 1)
        assert last.snapshots[-1].date == date(2075, 11, 1)

        first = ctx.dataset_for(
            "1871-02-01", ctx.effective_horizon("1871-02-01", 721)
        )
        assert first.snapshots[0].date == date(1871, 1, 31)
        assert first.snapshots[1].date == date(1871, 2, 1)

    def test_build_units_sets_fee_and_prior_month_base(self) -> None:
        from datetime import date

        from fbf.core.datasets import load_canonical_dataset
        from fbf.core.research.part20_strategies import part20_strategy_universe

        trajectory = load_canonical_dataset(Path("data/inputs/ern"))
        ctx = Part20ExecutionContext.create(MANIFEST_PATH, trajectory)
        strategy = next(
            s for s in part20_strategy_universe() if s.id == "static_080"
        )
        bundle = ctx.build_units(
            rows=[
                (strategy, "1871-02-01", Decimal("0.035")),
                (strategy, "2015-12-01", Decimal("0.035")),
            ],
            horizon_months=721,
            final_value_target=Decimal(0),
            step_label="test",
        )

        assert ctx.expense_ratio == PART20_EXPENSE_RATIO == Decimal("0.0005")
        units = bundle.plan.units
        assert [u.horizon_months for u in units] == [721, 721]
        assert [u.dataset.snapshots[0].date for u in units] == [
            date(1871, 1, 31),
            date(2015, 11, 1),
        ]
        assert all(u.expense_ratio == PART20_EXPENSE_RATIO for u in units)


class TestTimelineAlignmentExecution:
    def test_unit_matches_fixed_real_recurrence(self) -> None:
        """Fee and prior-month indexing reproduce the withdrawal-first recurrence."""
        from datetime import date

        from fbf.core.datasets import load_canonical_dataset
        from fbf.core.research.part20_strategies import part20_strategy_universe

        trajectory = load_canonical_dataset(Path("data/inputs/ern"))
        ctx = Part20ExecutionContext.create(MANIFEST_PATH, trajectory)
        strategy = next(
            s for s in part20_strategy_universe() if s.id == "static_080"
        )
        bundle = ctx.build_units(
            rows=[(strategy, "1871-02-01", Decimal("0.035"))],
            horizon_months=13,
            final_value_target=Decimal(0),
            step_label="alignment",
        )
        unit = bundle.plan.units[0]
        assert unit.dataset.snapshots[0].date == date(1871, 1, 31)
        fee = unit.expense_ratio
        horizon = unit.horizon_months
        assert fee is not None
        assert horizon is not None

        built = BuiltStudy(
            plan=bundle.plan,
            experiment_definition=bundle.plan.experiment_definition,
            cohorts=bundle.cohorts,
            param_configs=bundle.param_configs,
        )
        options = ExecutionOptions(summary_only=True)
        actual: Decimal | None = None
        for chunk in iter_execute_study_plan(built, options):
            actual = chunk.result.results[0].statistics.final_wealth.amount
            break
        assert actual is not None

        equity = AssetClass(id="equity", name="", description="")
        bond = AssetClass(id="bond", name="", description="")
        equity_weight = strategy.equity_allocation
        assert equity_weight is not None
        snaps = unit.dataset.snapshots
        value = ctx.initial_wealth.amount
        withdrawal = value * Decimal("0.035") / Decimal(12)
        for month in range(horizon - 1):
            eq_return = (
                snaps[month + 1].index_levels[equity]
                / snaps[month].index_levels[equity]
                - 1
            )
            bd_return = (
                snaps[month + 1].index_levels[bond]
                / snaps[month].index_levels[bond]
                - 1
            )
            growth = (
                1
                + equity_weight * eq_return
                + (1 - equity_weight) * bd_return
                - fee / Decimal(12)
            )
            value = (value - withdrawal) * growth

        assert abs(actual - value) < Decimal("0.01")


class TestPercentiles:
    def test_failsafe_is_min(self) -> None:
        swrs = [Decimal("0.03"), Decimal("0.04"), Decimal("0.02")]
        p = percentile_swrs(swrs, (Decimal(0),))
        assert p[Decimal(0)] == Decimal("0.02")

    def test_order_statistic_definition(self) -> None:
        # n=100, p=0.05 → index floor(5) = 5 (0-based) = 6th smallest
        swrs = [Decimal(i) / Decimal(100) for i in range(1, 101)]
        ordered = sorted(swrs)
        got = swr_at_failure_probability(ordered, Decimal("0.05"))
        assert got == ordered[5]
        assert got == Decimal("0.06")

    def test_p1_n100(self) -> None:
        ordered = [Decimal(i) for i in range(100)]
        assert swr_at_failure_probability(ordered, Decimal("0.01")) == ordered[1]

    def test_empty_raises(self) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            swr_at_failure_probability([], Decimal(0))

    def test_invalid_p_raises(self) -> None:
        with pytest.raises(ValueError, match="in \\[0, 1\\]"):
            swr_at_failure_probability([Decimal(1)], Decimal("1.5"))

    def test_displayed_percent_rounding(self) -> None:
        assert to_displayed_percent(Decimal("0.0325")) == Decimal("3.25")
        assert to_displayed_percent(Decimal("0.03145")) == Decimal("3.14")  # ROUND_HALF_EVEN
        assert to_displayed_percent(Decimal("0.03144")) == Decimal("3.14")

    def test_failure_percent_rounding(self) -> None:
        assert to_displayed_failure_percent(Decimal("0.058")) == Decimal("5.8")
        assert to_displayed_failure_percent(Decimal("0.0335")) == Decimal("3.4")

    def test_probabilities_include_failsafe_and_p05(self) -> None:
        assert Decimal(0) in PART20_FAILURE_PROBABILITIES
        assert Decimal("0.05") in PART20_FAILURE_PROBABILITIES


class TestBisectionPerPair:
    def test_default_max_steps(self) -> None:
        # width 0.07 / precision 1e-5 = 7000 → ceil(log2)=13 → +2 = 15
        assert default_max_steps() == 15

    def test_converges_each_pair_to_its_threshold(self) -> None:
        thresholds = [Decimal("0.040"), Decimal("0.020"), Decimal("0.055")]

        def evaluate(candidates: Sequence[tuple[int, Decimal]]) -> Sequence[bool]:
            return [mid <= thresholds[i] for i, mid in candidates]

        outcome = bisect_per_pair(len(thresholds), evaluate=evaluate)
        assert outcome.steps <= default_max_steps()
        assert outcome.steps >= 13  # width requires 13 halvings
        for i, threshold in enumerate(thresholds):
            best = outcome.bests[i]
            assert best is not None
            assert abs(best - threshold) <= PART20_SWR_PRECISION * 2

    def test_mids_stay_inside_each_pair_bracket(self) -> None:
        thresholds = [Decimal("0.050"), Decimal("0.040")]
        seen: list[list[tuple[int, Decimal]]] = []

        def evaluate(candidates: Sequence[tuple[int, Decimal]]) -> Sequence[bool]:
            seen.append(list(candidates))
            return [mid <= thresholds[i] for i, mid in candidates]

        # Track brackets independently to assert mid ∈ [low, high].
        lows = [PART20_SWR_DOMAIN_MIN] * len(thresholds)
        highs = [Decimal("0.08")] * len(thresholds)
        # Re-run with bracket assertion via wrapper.
        lows = [PART20_SWR_DOMAIN_MIN] * len(thresholds)
        highs = [Decimal("0.08")] * len(thresholds)

        def evaluate_checked(
            candidates: Sequence[tuple[int, Decimal]],
        ) -> Sequence[bool]:
            for i, mid in candidates:
                assert lows[i] < mid < highs[i], (
                    f"pair {i}: mid {mid} outside [{lows[i]}, {highs[i]}]"
                )
            flags = []
            for i, mid in candidates:
                ok = mid <= thresholds[i]
                if ok:
                    lows[i] = mid
                else:
                    highs[i] = mid
                flags.append(ok)
            return flags

        outcome = bisect_per_pair(len(thresholds), evaluate=evaluate_checked)
        # Straddling regression: pair thresholds differ; both must converge.
        assert outcome.bests[0] is not None
        assert outcome.bests[1] is not None
        assert outcome.bests[0] > outcome.bests[1]

    def test_straddling_midpoint_regression(self) -> None:
        """Shared-envelope midpoint would stall diverged pairs; per-pair does not.

        After step 1, pair0 succeeds at 0.045 (threshold 0.050) and pair1
        fails (threshold 0.040).  The old shared mid
        (min(lows)+max(highs))/2 stays at 0.045 forever: pair0's low is
        already 0.045 (success leaves bracket unchanged) and pair1's high
        is already 0.045.  Per-pair mids (0.0625 and 0.0275) both progress.
        """
        thresholds = [Decimal("0.050"), Decimal("0.040")]
        call_mids: list[list[tuple[int, Decimal]]] = []

        def evaluate(candidates: Sequence[tuple[int, Decimal]]) -> Sequence[bool]:
            call_mids.append(list(candidates))
            return [mid <= thresholds[i] for i, mid in candidates]

        outcome = bisect_per_pair(2, evaluate=evaluate)

        # Both pairs found their true break-even within a tight tolerance.
        assert outcome.bests[0] is not None
        assert outcome.bests[1] is not None
        assert abs(outcome.bests[0] - thresholds[0]) <= PART20_SWR_PRECISION * 2
        assert abs(outcome.bests[1] - thresholds[1]) <= PART20_SWR_PRECISION * 2
        # Pair1 never collapsed to the domain floor (old failure mode).
        assert outcome.bests[1] > PART20_SWR_DOMAIN_MIN
        # Second step must evaluate pair-specific mids, not the shared 0.045.
        assert len(call_mids) >= 2
        second = dict(call_mids[1])
        assert second[0] != Decimal("0.045")
        assert second[1] != Decimal("0.045")

    def test_never_succeeded_yields_none(self) -> None:
        def evaluate(candidates: Sequence[tuple[int, Decimal]]) -> Sequence[bool]:
            return [False] * len(candidates)

        outcome = bisect_per_pair(3, evaluate=evaluate)
        assert outcome.bests == (None, None, None)
        # Documented fallback applies at the call site:
        assert Decimal("0.01") == PART20_SWR_DOMAIN_MIN

    def test_empty_pairs_raises(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            bisect_per_pair(0, evaluate=lambda c: [])

    def test_misaligned_flags_raise(self) -> None:
        def evaluate(candidates: Sequence[tuple[int, Decimal]]) -> Sequence[bool]:
            return [True]  # wrong length

        with pytest.raises(ValueError, match="flags"):
            bisect_per_pair(2, evaluate=evaluate)


class TestClassification:
    def test_exact_match_reproduced(self) -> None:
        c = classify_displayed_value(
            Decimal("3.25"),
            Decimal("3.25"),
            unit="percent",
            strategy_kind="static",
            strategy_is_active=False,
            calculation_path="test",
        )
        assert c.kind == "REPRODUCED"

    def test_one_ulp_explained(self) -> None:
        c = classify_displayed_value(
            Decimal("3.24"),
            Decimal("3.25"),
            unit="percent",
            strategy_kind="static",
            strategy_is_active=False,
            calculation_path="test",
        )
        assert c.kind == "EXPLAINED DIFFERENCE"
        assert "1,739" in c.evidence or "1739" in c.evidence
        assert "one display ULP" in c.evidence

    def test_ordering_evidence_cites_established_ern_order(self) -> None:
        c = classify_displayed_value(
            Decimal("3.24"),
            Decimal("3.25"),
            unit="percent",
            strategy_kind="static",
            strategy_is_active=False,
            calculation_path="test",
        )
        assert c.kind == "EXPLAINED DIFFERENCE"
        assert "ERN's actual monthly Part 19 order is established" in c.evidence
        assert "withdrawal-first" in c.evidence
        assert "Part 1" in c.evidence
        assert "Part 8" in c.evidence
        assert "Part 39" in c.evidence
        assert "historical V1's reorder was a structural no-op" in c.evidence
        assert "did not execute market-first ordering" in c.evidence
        assert "market-first counterfactual is sensitivity evidence only" in c.evidence

    def test_two_ulp_unexplained(self) -> None:
        c = classify_displayed_value(
            Decimal("3.23"),
            Decimal("3.25"),
            unit="percent",
            strategy_kind="static",
            strategy_is_active=False,
            calculation_path="percentile_swrs[failsafe](H=60)",
        )
        assert c.kind == "UNEXPLAINED DIFFERENCE"
        assert "delta=-0.02" in c.evidence
        assert "percentile_swrs[failsafe](H=60)" in c.evidence
        assert "variant isolation not run" in c.evidence

    def test_failure_rate_one_tenth_ulp_explained(self) -> None:
        c = classify_displayed_value(
            Decimal("5.9"),
            Decimal("5.8"),
            unit="percent_1dp",
            strategy_kind="static",
            strategy_is_active=False,
            calculation_path="failure_rate",
        )
        assert c.kind == "EXPLAINED DIFFERENCE"

    def test_failure_rate_two_tenths_unexplained(self) -> None:
        c = classify_displayed_value(
            Decimal("6.0"),
            Decimal("5.8"),
            unit="percent_1dp",
            strategy_kind="static",
            strategy_is_active=False,
            calculation_path="failure_rate",
        )
        assert c.kind == "UNEXPLAINED DIFFERENCE"

    def test_active_glidepath_one_ulp_includes_ath(self) -> None:
        c = classify_displayed_value(
            Decimal("3.33"),
            Decimal("3.34"),
            unit="percent",
            strategy_kind="glidepath",
            strategy_is_active=True,
            calculation_path="test",
        )
        assert c.kind == "EXPLAINED DIFFERENCE"
        assert "both take the peak of the nominal S&P 500" in c.evidence
        assert "since the retirement" in c.evidence
        assert "unverified" not in c.evidence

    def test_passive_glidepath_one_ulp_omits_ath(self) -> None:
        c = classify_displayed_value(
            Decimal("3.33"),
            Decimal("3.34"),
            unit="percent",
            strategy_kind="glidepath",
            strategy_is_active=False,
            calculation_path="test",
        )
        assert c.kind == "EXPLAINED DIFFERENCE"
        assert "ATH" not in c.evidence

    def test_none_is_capability_gap(self) -> None:
        c = classify_displayed_value(
            None,
            Decimal("3.25"),
            unit="percent",
            strategy_kind=None,
            strategy_is_active=False,
            calculation_path="n/a",
        )
        assert c.kind == "CAPABILITY GAP"

    def test_observed_without_strategy_raises(self) -> None:
        with pytest.raises(ValueError, match="strategy context"):
            classify_displayed_value(
                Decimal("3.25"),
                Decimal("3.25"),
                unit="percent",
                strategy_kind=None,
                strategy_is_active=False,
                calculation_path="test",
            )

    def test_usd_exact_reproduced(self) -> None:
        c = classify_displayed_value(
            Decimal(733314),
            Decimal(733314),
            unit="usd",
            strategy_kind="glidepath",
            strategy_is_active=False,
            calculation_path="n/a",
        )
        assert c.kind == "REPRODUCED"


class TestStructuralAndCompare:
    def test_structural_pass(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        counts = spec.structural_counts
        problems = structural_checks(
            counts,
            total_cohorts=counts.total_cohorts,
            cape_available=counts.cape_available,
            cape_high=counts.cape_high,
            strategy_count=counts.strategy_count,
            cells_a=counts.cells_a,
            cells_b=counts.cells_b,
            cells_c=counts.cells_c,
            cells_d=counts.cells_d,
            cells_e_cases=counts.cells_e_cases,
        )
        assert problems == []

    def test_structural_fail(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        problems = structural_checks(
            spec.structural_counts,
            total_cohorts=1738,
            cape_available=spec.structural_counts.cape_available,
            cape_high=spec.structural_counts.cape_high,
            strategy_count=spec.structural_counts.strategy_count,
            cells_a=spec.structural_counts.cells_a,
            cells_b=spec.structural_counts.cells_b,
            cells_c=spec.structural_counts.cells_c,
            cells_d=spec.structural_counts.cells_d,
            cells_e_cases=spec.structural_counts.cells_e_cases,
        )
        assert problems == ["total_cohorts=1738 != 1739"]

    def test_compare_anchor_capability_gap_when_unobserved(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        anchor = spec.anchors_for("E")[0]
        strategy = next(
            (s for s in part20_strategy_universe() if s.id == anchor.strategy),
            None,
        )
        comparison = compare_anchor(anchor, None, strategy, 0, "n/a")
        assert comparison.classification.kind == "CAPABILITY GAP"
        assert comparison.strategy_id == "gp_070_090_annual"

    def test_compare_anchor_reproduced(self) -> None:
        spec = load_part20_audit_spec(load_yaml(AUDIT_SPEC_PATH))
        anchor = spec.anchors_for("A")[0]
        strategy = next(
            s for s in part20_strategy_universe() if s.id == anchor.strategy
        )
        comparison = compare_anchor(
            anchor, Decimal("3.25"), strategy, 383, "percentile_swrs[failsafe]"
        )
        assert comparison.classification.kind == "REPRODUCED"
        assert comparison.calculation_path == "percentile_swrs[failsafe]"
        assert comparison.unit == "percent"
