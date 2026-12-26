"""Expensive Part 52 Phase D2.3 certified-optimizer validation runs."""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.support.ern import (
    part52_workbook_certified_optimizer as certified,
    part52_workbook_formula as formula,
)

D = Decimal
pytestmark = pytest.mark.research_validation

_KNOWN_FEASIBLE_WR = D("0.0390831346512")
_KNOWN_FEASIBLE_BORROW = D("0.4107749409173")


def _assert_certificate_properties(
    result: certified.CertifiedBranchAndBoundResult,
    spec: dict[str, object],
    rows: tuple[dict[str, str], ...],
    tolerance: Decimal,
) -> None:
    assert result.status in {
        certified.CertifiedResultStatus.CERTIFIED_GAP,
        certified.CertifiedResultStatus.UNRESOLVED,
        certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY,
    }
    known = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=_KNOWN_FEASIBLE_WR,
        borrow_pct=_KNOWN_FEASIBLE_BORROW,
    )
    assert known.strictly_feasible
    assert result.global_upper_bound is not None
    assert result.global_upper_bound >= _KNOWN_FEASIBLE_WR

    if result.incumbent is not None:
        incumbent = result.incumbent
        evaluation = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=incumbent.withdrawal_rate,
            borrow_pct=incumbent.borrow_pct,
        )
        assert evaluation.strictly_feasible
        assert incumbent.min_net_worth.contains(evaluation.min_net_worth)
        assert incumbent.terminal_net_worth.contains(evaluation.final_net_worth)
        assert incumbent.max_ltv is not None
        assert incumbent.max_ltv.contains(evaluation.max_ltv)
        assert incumbent.monthly_consumption.contains(evaluation.monthly_consumption)
        assert result.global_lower_bound == incumbent.withdrawal_rate
        assert result.global_upper_bound >= result.global_lower_bound
        assert result.optimality_gap is not None
        assert result.optimality_gap == (
            result.global_upper_bound - result.global_lower_bound
        )
    else:
        assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
        assert result.global_lower_bound is None
        assert result.optimality_gap is None

    if result.status is certified.CertifiedResultStatus.CERTIFIED_GAP:
        assert result.global_lower_bound is not None
        assert result.global_upper_bound is not None
        assert result.optimality_gap is not None
        assert result.optimality_gap <= tolerance
    elif result.status is certified.CertifiedResultStatus.UNRESOLVED:
        assert result.incumbent is not None
        assert result.optimality_gap is not None
        assert result.optimality_gap > tolerance
        assert (
            result.unresolved_boxes > 0
            or result.failed_evaluations > 0
            or result.inconclusive_verifications > 0
        )


def test_default_budget_certificate_bounds_known_strictly_feasible_point() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    config = certified.Part52CertifiedOptimizerConfig()

    result = certified.certify_part52_workbook(spec, rows, config)

    _assert_certificate_properties(result, spec, rows, config.tolerance)


def test_extended_budget_certificate_bounds_known_strictly_feasible_point() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.0001"),
        max_nodes=512,
        max_interval_evaluations=512,
        max_scalar_evaluations=2048,
    )

    result = certified.certify_part52_workbook(spec, rows, config)

    _assert_certificate_properties(result, spec, rows, config.tolerance)
