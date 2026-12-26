"""Unit tests for the Part 52 Phase D2.2 certified branch-and-bound engine."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any, cast

import pytest

from tests.support.ern import part52_workbook_certified_optimizer as certified
from tests.support.ern.part52_workbook_interval import DecimalInterval
from tests.support.ern.part52_workbook_interval_evaluator import (
    UnsupportedPart52BranchError,
)

D = Decimal


@dataclass(frozen=True)
class _ScalarPayload:
    min_net_worth: Decimal
    final_net_worth: Decimal
    max_ltv: Decimal
    borrow_pct: Decimal
    monthly_consumption: Decimal


@dataclass(frozen=True)
class _IntervalPayload:
    min_net_worth: DecimalInterval
    terminal_net_worth: DecimalInterval
    max_ltv: DecimalInterval | None
    unresolved_reasons: tuple[str, ...] = ()
    monthly_consumption: DecimalInterval = DecimalInterval.point(Decimal("0"))
    max_ltv_lower_bound: Decimal | None = None
    max_ltv_upper_bound: Decimal | None = None


def _point(value: str) -> DecimalInterval:
    return DecimalInterval.point(D(value))


def _scalar_payload(
    min_net_worth: Decimal,
    terminal_net_worth: Decimal,
    max_ltv: Decimal,
    borrow_pct: Decimal,
    monthly_consumption: Decimal = Decimal("1"),
) -> _ScalarPayload:
    return _ScalarPayload(
        min_net_worth=min_net_worth,
        final_net_worth=terminal_net_worth,
        max_ltv=max_ltv,
        borrow_pct=borrow_pct,
        monthly_consumption=monthly_consumption,
    )


def _spec(
    *,
    b25: str = "3",
    min_net_worth: str = "1000",
    terminal_net_worth: str = "250000",
    max_ltv: str = "0.5",
    borrow_pct_upper: str = "1",
) -> dict[str, Any]:
    return {
        "schema_version": "test",
        "workbook_inputs": {"B25": b25},
        "limits": {
            "min_net_worth": {"value": min_net_worth},
            "terminal_net_worth": {"value": terminal_net_worth},
            "max_ltv": {"value": max_ltv},
            "borrow_pct_upper": {"value": borrow_pct_upper},
        },
    }


def _gapped_scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
    return _scalar_payload(
        min_net_worth=D("1000") + (D("0.04") - wr) * D("100000"),
        terminal_net_worth=D("250000"),
        max_ltv=bp,
        borrow_pct=bp,
        monthly_consumption=wr * D("100"),
    )


def _gapped_interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
    min_lower = D("1000") + (D("0.04") - wr.upper) * D("100000")
    min_upper = D("1000") + (D("0.04") - wr.lower) * D("100000")
    return _IntervalPayload(
        min_net_worth=DecimalInterval(min_lower, min_upper),
        terminal_net_worth=_point("250000"),
        max_ltv=bp,
        monthly_consumption=wr * DecimalInterval.point(D("100")),
    )


def _safe_interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
    return _IntervalPayload(
        min_net_worth=DecimalInterval(D("2000"), D("3000")),
        terminal_net_worth=DecimalInterval(D("260000"), D("270000")),
        max_ltv=DecimalInterval(D("0.1"), D("0.2")),
        monthly_consumption=wr * DecimalInterval.point(D("100")),
    )


def _infeasible_scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
    return _scalar_payload(D("0"), D("0"), D("1"), bp)


def test_synthetic_known_optimum_closes_certified_gap() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=D("0.05"),
        tolerance=D("0.002"),
        max_nodes=512,
        max_interval_evaluations=512,
        max_scalar_evaluations=2048,
    )
    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.03"), D("0.25")),),
        interval_evaluator_callback=_gapped_interval,
        scalar_evaluator_callback=_gapped_scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    assert result.incumbent is not None
    assert result.global_lower_bound == result.incumbent.withdrawal_rate
    assert result.global_upper_bound is not None
    assert result.global_upper_bound >= D("0.04")
    assert result.optimality_gap == result.global_upper_bound - result.incumbent.withdrawal_rate
    assert result.optimality_gap <= result.tolerance
    assert result.tolerance == D("0.002")
    assert result.processed_boxes >= 1
    assert result.scalar_evaluations >= 1
    assert result.active_branch == "B25=3"
    assert result.specification_identity == "schema_version=test"

    incumbent = result.incumbent
    observed = _gapped_scalar(incumbent.withdrawal_rate, incumbent.borrow_pct)
    assert incumbent.monthly_consumption.contains(observed.monthly_consumption)
    assert incumbent.min_net_worth.contains(observed.min_net_worth)
    assert incumbent.terminal_net_worth.contains(observed.final_net_worth)
    assert incumbent.max_ltv is not None
    assert incumbent.max_ltv.contains(observed.max_ltv)
    assert incumbent.min_net_worth.lower >= D("1000")
    assert incumbent.terminal_net_worth.lower >= D("250000")
    assert incumbent.max_ltv.upper <= D("0.5")
    assert incumbent.borrow_pct <= D("1")
    assert result.interval_evaluations >= 2
    assert result.containment_failures == 0


def test_initial_candidate_is_not_trusted_without_scalar_verification() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
    )
    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.05"), D("0.25")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
    assert result.incumbent is None
    assert result.global_lower_bound is None
    assert result.optimality_gap is None
    assert result.scalar_evaluations >= 1
    assert result.global_upper_bound == D("0.06")


@pytest.mark.parametrize(
    "constraint",
    ("min_net_worth", "terminal_net_worth", "max_ltv", "borrow_pct"),
)
def test_infeasible_box_pruning_uses_strict_sound_bounds(constraint: str) -> None:
    if constraint == "borrow_pct":
        spec = _spec(borrow_pct_upper="0.2")
        config = certified.Part52CertifiedOptimizerConfig(
            withdrawal_rate_upper=D("0.06"),
            borrow_pct_lower=D("0.3"),
            borrow_pct_upper=D("0.5"),
            max_nodes=1,
            max_interval_evaluations=1,
        )
    else:
        spec = _spec()
        config = certified.Part52CertifiedOptimizerConfig(
            max_nodes=1,
            max_interval_evaluations=1,
        )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        if constraint == "min_net_worth":
            return _IntervalPayload(
                min_net_worth=DecimalInterval(D("0"), D("999")),
                terminal_net_worth=_point("260000"),
                max_ltv=_point("0.2"),
            )
        if constraint == "terminal_net_worth":
            return _IntervalPayload(
                min_net_worth=DecimalInterval(D("2000"), D("3000")),
                terminal_net_worth=DecimalInterval(D("0"), D("249999")),
                max_ltv=_point("0.2"),
            )
        if constraint == "max_ltv":
            return _IntervalPayload(
                min_net_worth=DecimalInterval(D("2000"), D("3000")),
                terminal_net_worth=_point("260000"),
                max_ltv=DecimalInterval(D("0.6"), D("0.7")),
            )
        return _safe_interval(wr, bp)

    result = certified.certify_part52_workbook(
        spec,
        (),
        config,
        initial_candidates=((D("0.01"), D("0.1")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.pruned_boxes == 1
    assert result.infeasible_pruned_boxes == 1
    assert result.non_improving_pruned_boxes == 0
    assert result.failed_evaluations == 0
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 1
    assert result.unresolved_boxes == 0
    assert result.status is certified.CertifiedResultStatus.CERTIFIED_INFEASIBLE


def test_equality_at_feasibility_boundaries_is_preserved() -> None:
    spec = _spec(max_ltv="0.5", borrow_pct_upper="0.5")
    config = certified.Part52CertifiedOptimizerConfig(
        borrow_pct_lower=D("0.5"),
        borrow_pct_upper=D("0.6"),
        tolerance=D("0.0001"),
        max_nodes=1,
        max_interval_evaluations=2,
    )

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        return _scalar_payload(
            D("1000"),
            D("250000"),
            D("0.5"),
            D("0.5"),
            D("10"),
        )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        return _IntervalPayload(
            min_net_worth=DecimalInterval(D("1000"), D("1001")),
            terminal_net_worth=DecimalInterval(D("250000"), D("250001")),
            max_ltv=DecimalInterval(D("0.4"), D("0.5")),
            monthly_consumption=_point("10"),
        )

    result = certified.certify_part52_workbook(
        spec,
        (),
        config,
        initial_candidates=((D("0.01"), D("0.5")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.incumbent is not None
    assert result.incumbent.min_net_worth.lower == D("1000")
    assert result.incumbent.terminal_net_worth.lower == D("250000")
    assert result.incumbent.max_ltv is not None
    assert result.incumbent.max_ltv.upper == D("0.5")
    assert result.containment_failures == 0
    assert result.infeasible_pruned_boxes == 0
    assert result.unresolved_boxes == 2
    assert result.interval_evaluations == 2
    assert result.status is certified.CertifiedResultStatus.UNRESOLVED


def test_inconclusive_ltv_box_is_subdivided_not_pruned() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.0001"),
        max_nodes=1,
        max_interval_evaluations=2,
    )

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        feasible = wr <= D("0.02")
        return _scalar_payload(
            D("2000") if feasible else D("0"),
            D("260000") if feasible else D("0"),
            D("0.2") if feasible else D("1"),
            bp,
        )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        if wr.lower == wr.upper and bp.lower == bp.upper:
            return _IntervalPayload(
                min_net_worth=DecimalInterval(D("2000"), D("3000")),
                terminal_net_worth=DecimalInterval(D("260000"), D("270000")),
                max_ltv=_point("0.2"),
                monthly_consumption=wr * DecimalInterval.point(D("100")),
            )
        return _IntervalPayload(
            min_net_worth=DecimalInterval(D("2000"), D("3000")),
            terminal_net_worth=DecimalInterval(D("260000"), D("270000")),
            max_ltv=None,
            unresolved_reasons=("maximum LTV denominator contains zero",),
        )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.02"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.02")
    assert result.infeasible_pruned_boxes == 0
    assert result.failed_evaluations == 0
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 2
    assert result.unresolved_boxes == 2
    assert result.global_upper_bound == D("0.06")
    assert result.optimality_gap == D("0.04")
    assert result.status is certified.CertifiedResultStatus.UNRESOLVED


@pytest.mark.parametrize(
    "failure_mode",
    ("runtime", "missing_metric", "malformed_metric"),
)
def test_interval_evaluation_failures_are_retained_with_upper_bound(
    failure_mode: str,
) -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.0001"),
        max_nodes=1,
        max_interval_evaluations=2,
    )

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        feasible = wr <= D("0.02")
        return _scalar_payload(
            D("2000") if feasible else D("0"),
            D("260000") if feasible else D("0"),
            D("0.2") if feasible else D("1"),
            bp,
        )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> Any:
        if wr.lower == wr.upper and bp.lower == bp.upper:
            return _safe_interval(wr, bp)
        if failure_mode == "runtime":
            raise RuntimeError("simulated interval failure")
        if failure_mode == "missing_metric":
            return object()
        return _IntervalPayload(
            min_net_worth=cast(Any, Decimal("0")),
            terminal_net_worth=_point("260000"),
            max_ltv=_point("0.2"),
        )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.02"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.failed_evaluations == 1
    assert result.containment_failures == 1
    assert result.inconclusive_verifications == 0
    assert result.pruned_boxes == 0
    assert result.infeasible_pruned_boxes == 0
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 2
    assert result.unresolved_boxes == 1
    assert result.global_upper_bound == D("0.06")
    assert result.optimality_gap == D("0.04")
    assert result.status is certified.CertifiedResultStatus.CONTAINMENT_FAILURE
    assert result.unresolved_details
    assert result.incumbent is not None


def test_interval_evaluation_value_error_is_unsupported_and_retained() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> Any:
        raise ValueError("unsupported input")

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.02"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.status is certified.CertifiedResultStatus.UNSUPPORTED
    assert result.failed_evaluations == 1
    assert result.containment_failures == 0
    assert result.unresolved_boxes == 1
    assert result.global_upper_bound == D("0.06")
    assert "unsupported input" in result.termination_reason


def test_interval_evaluation_unsupported_branch_is_unsupported_and_retained() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> Any:
        raise UnsupportedPart52BranchError("B25=4 unsupported")

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.02"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.status is certified.CertifiedResultStatus.UNSUPPORTED
    assert result.failed_evaluations == 1
    assert result.containment_failures == 0
    assert result.unresolved_boxes == 1
    assert result.global_upper_bound == D("0.06")
    assert "B25=4 unsupported" in result.termination_reason


def test_unsupported_specification_is_rejected_before_evaluation() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        raise AssertionError("interval evaluator must not be called")

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        raise AssertionError("scalar evaluator must not be called")

    result = certified.certify_part52_workbook(
        _spec(b25="5"),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.1")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.status is certified.CertifiedResultStatus.UNSUPPORTED
    assert result.processed_boxes == 0
    assert result.interval_evaluations == 0
    assert result.scalar_evaluations == 0
    assert result.incumbent is None
    assert result.global_upper_bound == D("0.06")
    assert result.unresolved_boxes == 1
    assert "B25=5" in result.termination_reason


@pytest.mark.parametrize(
    (
        "max_nodes",
        "max_interval_evaluations",
        "expected_processed_boxes",
        "expected_unresolved_boxes",
        "expected_interval_evaluations",
    ),
    ((1, 100, 1, 2, 2), (100, 1, 0, 1, 1)),
)
def test_budget_exhaustion_retains_unresolved_upper_bound(
    max_nodes: int,
    max_interval_evaluations: int,
    expected_processed_boxes: int,
    expected_unresolved_boxes: int,
    expected_interval_evaluations: int,
) -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.0001"),
        max_nodes=max_nodes,
        max_interval_evaluations=max_interval_evaluations,
    )

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        feasible = wr <= D("0.02")
        return _scalar_payload(
            D("2000") if feasible else D("0"),
            D("260000") if feasible else D("0"),
            D("0.2") if feasible else D("1"),
            bp,
        )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.02"), D("0.25")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.processed_boxes == expected_processed_boxes
    assert result.interval_evaluations == expected_interval_evaluations
    assert result.unresolved_boxes == expected_unresolved_boxes
    assert result.global_upper_bound == D("0.06")
    assert result.optimality_gap == D("0.04")
    assert "budget exhausted" in result.termination_reason


def test_results_are_deterministic_for_deterministic_budgets() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.0001"),
        max_nodes=3,
        max_interval_evaluations=3,
    )

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        feasible = wr <= D("0.02")
        return _scalar_payload(
            D("2000") if feasible else D("0"),
            D("260000") if feasible else D("0"),
            D("0.2") if feasible else D("1"),
            bp,
        )

    first = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.02"), D("0.25")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=scalar,
    )
    second = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.02"), D("0.25")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=scalar,
    )
    assert first == second
    assert first.interval_evaluations == 3
    assert first.status is certified.CertifiedResultStatus.UNRESOLVED


def test_child_boxes_cover_parent_exactly_without_gap() -> None:
    domain_wr_span = Fraction(D("0.06"))
    domain_borrow_span = Fraction(D("1"))

    root = certified._Box(
        D("0"),
        D("0.06"),
        D("0"),
        D("1"),
    )
    children = certified._split_box(root, domain_wr_span, domain_borrow_span)
    assert len(children) == 2
    left, right = children
    assert left.wr_lower == root.wr_lower
    assert right.wr_upper == root.wr_upper
    assert left.wr_upper == right.wr_lower
    assert Fraction(left.wr_upper) == (Fraction(root.wr_lower) + Fraction(root.wr_upper)) / 2
    assert left.borrow_lower == root.borrow_lower
    assert left.borrow_upper == root.borrow_upper
    assert right.borrow_lower == root.borrow_lower
    assert right.borrow_upper == root.borrow_upper

    borrow_box = certified._Box(
        D("0.01"),
        D("0.010000000000000000000000001"),
        D("0.1"),
        D("0.9"),
    )
    borrow_children = certified._split_box(
        borrow_box,
        domain_wr_span,
        domain_borrow_span,
    )
    assert len(borrow_children) == 2
    lower_child, upper_child = borrow_children
    assert lower_child.borrow_lower == borrow_box.borrow_lower
    assert upper_child.borrow_upper == borrow_box.borrow_upper
    assert lower_child.borrow_upper == upper_child.borrow_lower
    assert Fraction(lower_child.borrow_upper) == (
        Fraction(borrow_box.borrow_lower) + Fraction(borrow_box.borrow_upper)
    ) / 2
    assert Fraction(lower_child.borrow_upper) > Fraction(borrow_box.borrow_lower)
    assert Fraction(upper_child.borrow_lower) < Fraction(borrow_box.borrow_upper)

    degenerate = certified._Box(
        D("0.01"),
        D("0.01"),
        D("0.5"),
        D("0.5"),
    )
    assert certified._split_box(degenerate, domain_wr_span, domain_borrow_span) == ()


def test_narrow_feasible_region_missed_by_grid_is_retained_by_branch_and_bound() -> None:
    region_lower = D("0.4375")
    region_upper = D("0.438")

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        min_net_worth = D("1000") + (bp - region_lower) * D("100000")
        terminal_net_worth = D("250000") + (region_upper - bp) * D("1000000")
        return _scalar_payload(
            min_net_worth,
            terminal_net_worth,
            bp,
            bp,
            wr * D("100"),
        )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        min_lower = D("1000") + (bp.lower - region_lower) * D("100000")
        min_upper = D("1000") + (bp.upper - region_lower) * D("100000")
        terminal_lower = D("250000") + (region_upper - bp.upper) * D("1000000")
        terminal_upper = D("250000") + (region_upper - bp.lower) * D("1000000")
        return _IntervalPayload(
            min_net_worth=DecimalInterval(min_lower, min_upper),
            terminal_net_worth=DecimalInterval(terminal_lower, terminal_upper),
            max_ltv=bp,
            monthly_consumption=wr * DecimalInterval.point(D("100")),
        )

    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_lower=D("0"),
        withdrawal_rate_upper=D("0.04"),
        tolerance=D("0.001"),
        max_nodes=512,
        max_interval_evaluations=512,
        max_scalar_evaluations=2048,
    )
    grid = certified._initial_grid_candidates(config)
    assert grid
    for wr, bp in grid:
        observed = scalar(wr, bp)
        assert observed.min_net_worth < D("1000") or observed.final_net_worth < D("250000")

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.04")
    assert region_lower <= result.incumbent.borrow_pct <= region_upper
    assert result.global_lower_bound == D("0.04")
    assert result.global_upper_bound is not None
    assert result.global_upper_bound - result.incumbent.withdrawal_rate <= config.tolerance
    assert result.optimality_gap is not None
    assert result.optimality_gap <= config.tolerance
    assert result.incumbent.min_net_worth.lower >= D("1000")
    assert result.incumbent.terminal_net_worth.lower >= D("250000")
    assert result.incumbent.max_ltv is not None
    assert result.incumbent.max_ltv.upper <= D("0.5")



@pytest.mark.parametrize("b25", ("1", "2", "3", "4"))
def test_recovered_branches_are_accepted_and_reported(b25: str) -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )

    result = certified.certify_part52_workbook(
        _spec(b25=b25),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.1")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
    assert result.active_branch == f"B25={b25}"
    assert result.processed_boxes == 1
    assert result.failed_evaluations == 0
    assert result.active_branch in result.assumptions[1]


def test_one_sided_ltv_lower_bound_prunes_without_finite_interval() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        return _IntervalPayload(
            min_net_worth=_point("2000"),
            terminal_net_worth=_point("260000"),
            max_ltv=None,
            unresolved_reasons=("maximum LTV denominator interval contains zero",),
            max_ltv_lower_bound=D("0.5000001"),
        )

    result = certified.certify_part52_workbook(
        _spec(max_ltv="0.5"),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.1")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_INFEASIBLE
    assert result.infeasible_pruned_boxes == 1
    assert result.unresolved_boxes == 0
    assert result.failed_evaluations == 0


@pytest.mark.parametrize("lower", ("0.5", "0.49"))
def test_one_sided_ltv_lower_bound_at_or_below_limit_does_not_prune(lower: str) -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        return _IntervalPayload(
            min_net_worth=_point("2000"),
            terminal_net_worth=_point("260000"),
            max_ltv=None,
            unresolved_reasons=("maximum LTV denominator interval contains zero",),
            max_ltv_lower_bound=D(lower),
        )

    result = certified.certify_part52_workbook(
        _spec(max_ltv="0.5"),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.1")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.infeasible_pruned_boxes == 0
    assert result.unresolved_boxes >= 1
    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY


@pytest.mark.parametrize(
    ("upper", "expected_feasible"),
    (("0.5", True), ("0.5000001", False)),
)
def test_point_verification_uses_finite_one_sided_ltv_upper_bound(
    upper: str,
    expected_feasible: bool,
) -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        return _scalar_payload(D("2000"), D("260000"), D("0.2"), bp, D("1"))

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        return _IntervalPayload(
            min_net_worth=DecimalInterval(D("2000"), D("3000")),
            terminal_net_worth=DecimalInterval(D("260000"), D("270000")),
            max_ltv=None,
            unresolved_reasons=("maximum LTV denominator interval contains zero",),
            max_ltv_upper_bound=D(upper),
        )

    result = certified.certify_part52_workbook(
        _spec(max_ltv="0.5"),
        (),
        config,
        initial_candidates=((D("0.06"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    if expected_feasible:
        assert result.incumbent is not None
        assert result.incumbent.withdrawal_rate == D("0.06")
        assert result.incumbent.max_ltv is None
        assert result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    else:
        assert result.incumbent is None
        assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY


def test_reversed_one_sided_ltv_bounds_are_containment_failure() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        return _scalar_payload(D("2000"), D("260000"), D("0.2"), bp, D("1"))

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        return _IntervalPayload(
            min_net_worth=_point("2000"),
            terminal_net_worth=_point("260000"),
            max_ltv=None,
            max_ltv_lower_bound=D("0.6"),
            max_ltv_upper_bound=D("0.5"),
        )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CONTAINMENT_FAILURE
    assert result.incumbent is None
    assert result.containment_failures >= 1


def _always_feasible_scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
    return _scalar_payload(
        D("2000"),
        D("260000"),
        D("0.2"),
        bp,
        wr * D("100"),
    )


def test_default_configuration_contract_preserves_existing_defaults() -> None:
    config = certified.DEFAULT_CONFIG
    default_wr_lower = certified.DEFAULT_WITHDRAWAL_RATE_LOWER
    default_wr_upper = certified.DEFAULT_WITHDRAWAL_RATE_UPPER
    expanded_wr_upper = certified.EXPANDED_WITHDRAWAL_RATE_UPPER
    default_borrow_lower = certified.DEFAULT_BORROW_PCT_LOWER
    default_borrow_upper = certified.DEFAULT_BORROW_PCT_UPPER
    default_tolerance = certified.DEFAULT_TOLERANCE
    tight_tolerance = certified.TIGHT_TOLERANCE
    assert certified.Part52CertifiedOptimizerConfig() == config
    assert default_wr_lower == D("0")
    assert default_wr_upper == D("0.06")
    assert expanded_wr_upper == D("0.10")
    assert default_borrow_lower == D("0")
    assert default_borrow_upper == D("1")
    assert default_tolerance == D("1e-3")
    assert tight_tolerance == D("1e-4")
    assert config.withdrawal_rate_lower == D("0")
    assert config.withdrawal_rate_upper == D("0.06")
    assert config.borrow_pct_lower == D("0")
    assert config.borrow_pct_upper == D("1")
    assert config.tolerance == D("1e-3")
    assert config.max_nodes == 256
    assert config.max_interval_evaluations == 256
    assert config.max_scalar_evaluations == 1024
    assert config.initial_withdrawal_rate_steps == 8
    assert config.initial_borrow_pct_steps == 8


def test_alternative_budgets_domains_and_tolerances_require_explicit_configuration() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=certified.EXPANDED_WITHDRAWAL_RATE_UPPER,
        borrow_pct_lower=D("0.1"),
        borrow_pct_upper=D("0.9"),
        tolerance=certified.TIGHT_TOLERANCE,
        max_nodes=17,
        max_interval_evaluations=19,
        max_scalar_evaluations=23,
        initial_withdrawal_rate_steps=3,
        initial_borrow_pct_steps=5,
    )

    assert config.withdrawal_rate_upper == D("0.10")
    assert config.borrow_pct_lower == D("0.1")
    assert config.borrow_pct_upper == D("0.9")
    assert config.tolerance == D("1e-4")
    assert config.max_nodes == 17
    assert config.max_interval_evaluations == 19
    assert config.max_scalar_evaluations == 23
    assert config.initial_withdrawal_rate_steps == 3
    assert config.initial_borrow_pct_steps == 5
    default_config = certified.DEFAULT_CONFIG
    assert default_config == certified.Part52CertifiedOptimizerConfig()
    assert default_config.withdrawal_rate_upper == D("0.06")
    assert certified.DEFAULT_CONFIG.tolerance == D("1e-3")
    assert certified.DEFAULT_CONFIG.max_nodes == 256
    assert certified.DEFAULT_CONFIG.max_interval_evaluations == 256
    assert certified.DEFAULT_CONFIG.max_scalar_evaluations == 1024


@pytest.mark.parametrize(
    "kwargs",
    (
        {"withdrawal_rate_upper": D("0.1001")},
        {"withdrawal_rate_lower": D("-0.001")},
        {"borrow_pct_upper": D("1.001")},
        {"borrow_pct_lower": D("-0.001")},
    ),
)
def test_configuration_rejects_domains_outside_approved_bounds(
    kwargs: dict[str, Any],
) -> None:
    with pytest.raises(ValueError):
        certified.Part52CertifiedOptimizerConfig(**kwargs)


def test_expanded_wr_domain_is_explicit_and_reported_in_assumptions() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=certified.EXPANDED_WITHDRAWAL_RATE_UPPER,
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
    )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.09"), D("0.25")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=_always_feasible_scalar,
    )

    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.09")
    assert result.global_upper_bound == D("0.10")
    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert "WR in [0, 0.10]" in result.assumptions[0]
    assert "Borrow% in [0, 1]" in result.assumptions[0]
    assert "0.06" not in result.assumptions[0]
    assert "not a workbook or historical canonical limit" in result.assumptions[0]


def test_default_wr_domain_is_reported_and_rejects_out_of_domain_candidates() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
    )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.09"), D("0.25")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=_always_feasible_scalar,
    )

    assert result.incumbent is None
    assert result.global_upper_bound == D("0.06")
    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
    assert "WR in [0, 0.06]" in result.assumptions[0]
    assert "0.10" not in result.assumptions[0]


def test_borrow_domain_boundaries_zero_and_one_are_optimized() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=2,
    )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.01"), D("0")), (D("0.02"), D("1"))),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=_always_feasible_scalar,
    )

    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.02")
    assert result.incumbent.borrow_pct == D("1")
    assert result.incumbent.borrow_pct <= D("1")
    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.global_upper_bound == D("0.06")
    assert "Borrow% in [0, 1]" in result.assumptions[0]


def test_explicit_borrow_subdomain_is_reported_in_assumptions() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        borrow_pct_lower=D("0.2"),
        borrow_pct_upper=D("0.8"),
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
    )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.5")),),
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=_always_feasible_scalar,
    )

    assert result.incumbent is not None
    assert result.incumbent.borrow_pct == D("0.5")
    assert "Borrow% in [0.2, 0.8]" in result.assumptions[0]


def test_default_and_tight_tolerances_control_gap_certification() -> None:
    default_tolerance_config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=D("0.041"),
        tolerance=certified.DEFAULT_TOLERANCE,
        max_nodes=1,
        max_interval_evaluations=1,
    )
    tight_tolerance_config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=D("0.041"),
        tolerance=certified.TIGHT_TOLERANCE,
        max_nodes=1,
        max_interval_evaluations=1,
    )

    def run(
        config: certified.Part52CertifiedOptimizerConfig,
    ) -> certified.CertifiedBranchAndBoundResult:
        return certified.certify_part52_workbook(
            _spec(),
            (),
            config,
            initial_candidates=((D("0.04"), D("0.25")),),
            interval_evaluator_callback=_safe_interval,
            scalar_evaluator_callback=_always_feasible_scalar,
        )

    default_result = run(default_tolerance_config)
    tight_result = run(tight_tolerance_config)

    assert default_result.tolerance == D("1e-3")
    assert default_result.optimality_gap == D("0.001")
    assert default_result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    assert tight_result.tolerance == D("1e-4")
    assert tight_result.optimality_gap == D("0.001")
    assert tight_result.status is certified.CertifiedResultStatus.UNRESOLVED
