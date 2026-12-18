"""Adversarial and regression tests for the D2.2 certified optimizer."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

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


def _point(value: str) -> DecimalInterval:
    return DecimalInterval.point(D(value))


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


def _safe_interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
    return _IntervalPayload(
        min_net_worth=DecimalInterval(D("2000"), D("3000")),
        terminal_net_worth=DecimalInterval(D("260000"), D("270000")),
        max_ltv=DecimalInterval(D("0.1"), D("0.2")),
    )


def _infeasible_scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
    return _ScalarPayload(
        min_net_worth=D("0"),
        final_net_worth=D("0"),
        max_ltv=D("1"),
        borrow_pct=bp,
        monthly_consumption=D("1"),
    )


class _RegionModel:
    """Union of closed WR/Borrow rectangles with sound interval hulls."""

    def __init__(
        self,
        regions: tuple[tuple[Decimal, Decimal, Decimal, Decimal], ...],
    ) -> None:
        self._regions = regions

    def contains(self, wr: Decimal, bp: Decimal) -> bool:
        return any(
            wr_lower <= wr <= wr_upper and bp_lower <= bp <= bp_upper
            for wr_lower, wr_upper, bp_lower, bp_upper in self._regions
        )

    def scalar(self, wr: Decimal, bp: Decimal) -> _ScalarPayload:
        if self.contains(wr, bp):
            return _ScalarPayload(
                min_net_worth=D("2000"),
                final_net_worth=D("260000"),
                max_ltv=D("0.2"),
                borrow_pct=bp,
                monthly_consumption=wr * D("100"),
            )
        return _ScalarPayload(
            min_net_worth=D("0"),
            final_net_worth=D("0"),
            max_ltv=D("1"),
            borrow_pct=bp,
            monthly_consumption=wr * D("100"),
        )

    def interval(
        self,
        wr: DecimalInterval,
        bp: DecimalInterval,
    ) -> _IntervalPayload:
        if any(
            wr_lower <= wr.lower
            and wr.upper <= wr_upper
            and bp_lower <= bp.lower
            and bp.upper <= bp_upper
            for wr_lower, wr_upper, bp_lower, bp_upper in self._regions
        ):
            return _IntervalPayload(
                min_net_worth=_point("2000"),
                terminal_net_worth=_point("260000"),
                max_ltv=_point("0.2"),
            )
        if all(
            wr.upper < wr_lower
            or wr.lower > wr_upper
            or bp.upper < bp_lower
            or bp.lower > bp_upper
            for wr_lower, wr_upper, bp_lower, bp_upper in self._regions
        ):
            return _IntervalPayload(
                min_net_worth=_point("0"),
                terminal_net_worth=_point("0"),
                max_ltv=_point("1"),
            )
        return _IntervalPayload(
            min_net_worth=DecimalInterval(D("0"), D("2000")),
            terminal_net_worth=DecimalInterval(D("0"), D("260000")),
            max_ltv=DecimalInterval(D("0.2"), D("1")),
        )


def test_disconnected_grid_missed_regions_are_found_and_certified() -> None:
    model = _RegionModel(
        (
            (D("0"), D("0.01"), D("0.4"), D("0.41")),
            (D("0"), D("0.04"), D("0.7"), D("0.7005")),
        )
    )
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=D("0.04"),
        tolerance=D("0.001"),
        max_nodes=2048,
        max_interval_evaluations=2048,
        max_scalar_evaluations=4096,
    )
    grid = certified._initial_grid_candidates(config)
    assert all(not model.contains(wr, bp) for wr, bp in grid)

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        interval_evaluator_callback=model.interval,
        scalar_evaluator_callback=model.scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.04")
    assert model.contains(
        result.incumbent.withdrawal_rate,
        result.incumbent.borrow_pct,
    )
    assert result.global_lower_bound == D("0.04")
    assert result.global_upper_bound == D("0.04")
    assert result.optimality_gap == D("0")


def test_unresolved_high_pocket_is_retained_in_global_upper_bound() -> None:
    model = _RegionModel(
        (
            (D("0"), D("0.01"), D("0.4"), D("0.45")),
            (D("0.05"), D("0.06"), D("0.7"), D("0.7005")),
        )
    )
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.0001"),
        max_nodes=1,
        max_interval_evaluations=1,
        max_scalar_evaluations=16,
    )
    assert model.contains(D("0.01"), D("0.425"))

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.425")),),
        interval_evaluator_callback=model.interval,
        scalar_evaluator_callback=model.scalar,
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.01")
    assert result.global_lower_bound == D("0.01")
    assert result.global_upper_bound is not None
    assert result.global_upper_bound >= D("0.05")
    assert result.optimality_gap is not None
    assert result.optimality_gap > result.tolerance
    assert result.unresolved_boxes >= 1
    assert result.infeasible_pruned_boxes == 0


def test_high_borrow_nonmonotonic_pocket_is_found_without_monotonicity() -> None:
    model = _RegionModel(
        (
            (D("0"), D("0.02"), D("0.4"), D("0.6")),
            (D("0.04"), D("0.05"), D("0.9"), D("0.9005")),
        )
    )
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=D("0.05"),
        tolerance=D("0.0005"),
        max_nodes=2048,
        max_interval_evaluations=2048,
        max_scalar_evaluations=4096,
    )
    grid = certified._initial_grid_candidates(config)
    assert any(model.contains(wr, bp) for wr, bp in grid)
    assert not any(
        model.contains(wr, bp)
        for wr, bp in grid
        if bp >= D("0.9") and wr > D("0.02")
    )

    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        interval_evaluator_callback=model.interval,
        scalar_evaluator_callback=model.scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.05")
    assert result.incumbent.borrow_pct >= D("0.9")
    assert model.contains(
        result.incumbent.withdrawal_rate,
        result.incumbent.borrow_pct,
    )
    assert result.global_upper_bound == D("0.05")


@pytest.mark.parametrize(
    ("constraint", "position", "delta", "expected_feasible"),
    [
        (constraint, position, delta, expected)
        for constraint in (
            "min_net_worth",
            "terminal_net_worth",
            "max_ltv",
            "borrow_pct",
        )
        for position, delta, expected in (
            ("below", D("-0.0000001"), True),
            ("exact", D("0"), True),
            ("above", D("0.0000001"), False),
        )
    ],
)
def test_scalar_feasibility_boundary_values(
    constraint: str,
    position: str,
    delta: Decimal,
    expected_feasible: bool,
) -> None:
    del position
    withdrawal_rate = D("0.02") + (delta if constraint != "borrow_pct" else D("0"))
    borrow_pct = D("0.5") + (delta if constraint == "borrow_pct" else D("0"))
    spec = _spec(borrow_pct_upper="0.5" if constraint == "borrow_pct" else "1")

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        if constraint == "min_net_worth":
            return _ScalarPayload(
                1000 + (D("0.02") - wr) * D("1000"),
                D("260000"),
                D("0.2"),
                bp,
                D("1"),
            )
        if constraint == "terminal_net_worth":
            return _ScalarPayload(
                D("2000"),
                250000 + (D("0.02") - wr) * D("1000"),
                D("0.2"),
                bp,
                D("1"),
            )
        if constraint == "max_ltv":
            return _ScalarPayload(
                D("2000"),
                D("260000"),
                D("0.5") + (wr - D("0.02")) * D("1000"),
                bp,
                D("1"),
            )
        return _ScalarPayload(D("2000"), D("260000"), D("0.2"), bp, D("1"))

    def infeasible_interval(
        wr: DecimalInterval,
        bp: DecimalInterval,
    ) -> _IntervalPayload:
        return _IntervalPayload(
            min_net_worth=_point("0"),
            terminal_net_worth=_point("0"),
            max_ltv=_point("1"),
        )

    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
        max_scalar_evaluations=8,
    )
    result = certified.certify_part52_workbook(
        spec,
        (),
        config,
        initial_candidates=((withdrawal_rate, borrow_pct),),
        interval_evaluator_callback=infeasible_interval,
        scalar_evaluator_callback=scalar,
    )

    assert (result.incumbent is not None) is expected_feasible
    if expected_feasible:
        assert result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
        assert result.incumbent is not None
        assert result.incumbent.withdrawal_rate == withdrawal_rate
        assert result.incumbent.borrow_pct == borrow_pct
        if constraint == "min_net_worth":
            assert result.incumbent.min_net_worth >= D("1000")
            assert (result.incumbent.min_net_worth == D("1000")) is (delta == 0)
        elif constraint == "terminal_net_worth":
            assert result.incumbent.terminal_net_worth >= D("250000")
            assert (result.incumbent.terminal_net_worth == D("250000")) is (
                delta == 0
            )
        elif constraint == "max_ltv":
            assert result.incumbent.max_ltv <= D("0.5")
            assert (result.incumbent.max_ltv == D("0.5")) is (delta == 0)
        else:
            assert result.incumbent.borrow_pct <= D("0.5")
            assert (result.incumbent.borrow_pct == D("0.5")) is (delta == 0)
    else:
        assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
        assert result.global_lower_bound is None
        assert result.optimality_gap is None


@pytest.mark.parametrize(
    "constraint",
    ("min_net_worth", "terminal_net_worth", "max_ltv", "borrow_pct"),
)
def test_interval_equality_bounds_do_not_prune_but_strict_violations_do(
    constraint: str,
) -> None:
    if constraint == "borrow_pct":
        spec = _spec(borrow_pct_upper="0.2")
        equality_config = certified.Part52CertifiedOptimizerConfig(
            borrow_pct_lower=D("0.2"),
            borrow_pct_upper=D("0.5"),
            max_nodes=1,
            max_interval_evaluations=1,
        )
        violation_config = certified.Part52CertifiedOptimizerConfig(
            borrow_pct_lower=D("0.2000001"),
            borrow_pct_upper=D("0.5"),
            max_nodes=1,
            max_interval_evaluations=1,
        )
    else:
        spec = _spec()
        equality_config = certified.Part52CertifiedOptimizerConfig(
            max_nodes=1,
            max_interval_evaluations=1,
        )
        violation_config = certified.Part52CertifiedOptimizerConfig(
            max_nodes=1,
            max_interval_evaluations=1,
        )

    def equality_interval(
        wr: DecimalInterval,
        bp: DecimalInterval,
    ) -> _IntervalPayload:
        if constraint == "min_net_worth":
            return _IntervalPayload(
                DecimalInterval(D("1000"), D("1000")),
                _point("260000"),
                _point("0.2"),
            )
        if constraint == "terminal_net_worth":
            return _IntervalPayload(
                _point("2000"),
                DecimalInterval(D("250000"), D("250000")),
                _point("0.2"),
            )
        if constraint == "max_ltv":
            return _IntervalPayload(
                _point("2000"),
                _point("260000"),
                DecimalInterval(D("0.5"), D("0.5")),
            )
        return _safe_interval(wr, bp)

    def violation_interval(
        wr: DecimalInterval,
        bp: DecimalInterval,
    ) -> _IntervalPayload:
        if constraint == "min_net_worth":
            return _IntervalPayload(
                DecimalInterval(D("0"), D("999.999999")),
                _point("260000"),
                _point("0.2"),
            )
        if constraint == "terminal_net_worth":
            return _IntervalPayload(
                _point("2000"),
                DecimalInterval(D("0"), D("249999.999999")),
                _point("0.2"),
            )
        if constraint == "max_ltv":
            return _IntervalPayload(
                _point("2000"),
                _point("260000"),
                DecimalInterval(D("0.5000001"), D("0.6")),
            )
        return _safe_interval(wr, bp)

    equality_result = certified.certify_part52_workbook(
        spec,
        (),
        equality_config,
        interval_evaluator_callback=equality_interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )
    violation_result = certified.certify_part52_workbook(
        spec,
        (),
        violation_config,
        interval_evaluator_callback=violation_interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert equality_result.infeasible_pruned_boxes == 0
    assert equality_result.unresolved_boxes >= 1
    assert equality_result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
    assert violation_result.infeasible_pruned_boxes == 1
    assert violation_result.unresolved_boxes == 0
    assert violation_result.global_upper_bound == D("0.06")


def test_unresolved_ltv_reason_prevents_false_infeasibility_prune() -> None:
    def uncertain_interval(
        wr: DecimalInterval,
        bp: DecimalInterval,
    ) -> _IntervalPayload:
        return _IntervalPayload(
            _point("2000"),
            _point("260000"),
            DecimalInterval(D("0.6"), D("0.7")),
            ("maximum LTV denominator contains zero",),
        )

    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )
    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        interval_evaluator_callback=uncertain_interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.infeasible_pruned_boxes == 0
    assert result.failed_evaluations == 0
    assert result.unresolved_boxes >= 1
    assert result.global_upper_bound == D("0.06")
    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY


def test_scalar_budget_exhaustion_retains_unresolved_upper_bound() -> None:
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
        max_scalar_evaluations=1,
    )
    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        interval_evaluator_callback=_safe_interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.scalar_evaluations == 1
    assert result.incumbent is None
    assert result.unresolved_boxes >= 1
    assert result.global_upper_bound == D("0.06")
    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY


def test_early_gap_termination_keeps_unprocessed_root_in_upper_bound() -> None:
    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        return _ScalarPayload(
            D("2000"),
            D("260000"),
            D("0.2"),
            bp,
            D("1"),
        )

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        raise AssertionError("interval evaluator must not run after early gap closure")

    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=D("0.05"),
        tolerance=D("0.0105"),
        max_nodes=1,
        max_interval_evaluations=1,
    )
    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.04"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    assert result.processed_boxes == 0
    assert result.interval_evaluations == 0
    assert result.unresolved_boxes == 1
    assert result.global_lower_bound == D("0.04")
    assert result.global_upper_bound == D("0.05")
    assert result.optimality_gap == D("0.01")


def test_failed_child_evaluation_keeps_failed_upper_bound() -> None:
    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        if wr <= D("0.01"):
            return _ScalarPayload(
                D("2000"),
                D("260000"),
                D("0.2"),
                bp,
                D("1"),
            )
        return _infeasible_scalar(wr, bp)

    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        if wr.lower == D("0") and wr.upper == D("0.04"):
            return _safe_interval(wr, bp)
        if wr.lower == D("0") and wr.upper == D("0.02"):
            return _IntervalPayload(
                DecimalInterval(D("0"), D("999")),
                _point("260000"),
                _point("0.2"),
            )
        if wr.lower == D("0.02") and wr.upper == D("0.04"):
            raise RuntimeError("adversarial child failure")
        raise AssertionError(f"unexpected box WR [{wr.lower}, {wr.upper}]")

    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=D("0.04"),
        tolerance=D("0.0001"),
        max_nodes=10,
        max_interval_evaluations=10,
        max_scalar_evaluations=32,
    )
    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        initial_candidates=((D("0.01"), D("0.25")),),
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.failed_evaluations == 1
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.01")
    assert result.global_lower_bound == D("0.01")
    assert result.global_upper_bound == D("0.04")
    assert result.optimality_gap == D("0.03")
    assert result.unresolved_boxes >= 1
    assert any("adversarial child failure" in detail for detail in result.unresolved_details)
    assert result.status is certified.CertifiedResultStatus.UNRESOLVED


def test_unsupported_specification_failure_is_reported_without_evaluation() -> None:
    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        raise AssertionError("interval evaluator must not run for an invalid spec")

    def scalar(wr: Decimal, bp: Decimal) -> _ScalarPayload:
        raise AssertionError("scalar evaluator must not run for an invalid spec")

    spec = _spec()
    del spec["limits"]
    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )
    result = certified.certify_part52_workbook(
        spec,
        (),
        config,
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=scalar,
    )

    assert result.status is certified.CertifiedResultStatus.UNSUPPORTED
    assert result.processed_boxes == 0
    assert result.interval_evaluations == 0
    assert result.scalar_evaluations == 0
    assert result.global_upper_bound == D("0.06")
    assert result.unresolved_boxes == 1
    assert result.unresolved_details


def test_unsupported_interval_branch_is_never_an_infeasibility_proof() -> None:
    def interval(wr: DecimalInterval, bp: DecimalInterval) -> _IntervalPayload:
        raise UnsupportedPart52BranchError("adversarial unsupported box")

    config = certified.Part52CertifiedOptimizerConfig(
        max_nodes=1,
        max_interval_evaluations=1,
    )
    result = certified.certify_part52_workbook(
        _spec(),
        (),
        config,
        interval_evaluator_callback=interval,
        scalar_evaluator_callback=_infeasible_scalar,
    )

    assert result.status is certified.CertifiedResultStatus.UNSUPPORTED
    assert result.failed_evaluations == 1
    assert result.infeasible_pruned_boxes == 0
    assert result.global_upper_bound == D("0.06")
    assert result.unresolved_boxes == 1
    assert "adversarial unsupported box" in result.termination_reason
