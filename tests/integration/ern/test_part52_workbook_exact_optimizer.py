"""Integration tests for the exact-rational Part 52 global optimality certificate."""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction
from typing import Any, cast

import pytest

from tests.support.ern import (
    part52_workbook_exact_optimizer as exact,
    part52_workbook_formula as formula,
)

_ONE = Fraction(1)
_DELTA_W = Fraction(1, 10**15)
_DELTA_B = Fraction(1, 10**9)
_SCAN_W = Fraction("0.0390831346512")
_SCAN_B = Fraction("0.4107749409173")
# Computed by a separate implementation that minimizes every cell in exact arithmetic.
_REFERENCE_W = Fraction("0.0390831346739855368935675")
_REFERENCE_B = Fraction("0.4107749398103372621942772")
_RECORDED_W = Fraction("0.039083138465484564")
_SCALAR_POINTS: tuple[tuple[str, str], ...] = (
    ("0", "0"),
    ("0", "1"),
    ("0.02", "0.3"),
    ("0.0390831346512", "0.4107749409173"),
    ("0.03", "1"),
    ("0.06", "0"),
    ("0.06", "0.4107749409173"),
    ("0.06", "1"),
    ("0.03", "-0.5"),
)


class _Solved:
    def __init__(self, spec: dict[str, Any], rows: tuple[dict[str, str], ...]) -> None:
        self.spec = spec
        self.rows = rows
        self.instance = exact.load_instance(spec, rows)
        self.certificate = exact.solve(self.instance)
        self._opt_state: exact.ReplayState | None = None
        self._opt_loads: dict[exact.Constraint, Fraction] | None = None

    @property
    def opt_state(self) -> exact.ReplayState:
        if self._opt_state is None:
            self._opt_state = exact.replay(self.instance, self.certificate.b)
        return self._opt_state

    def opt_loads(self) -> dict[exact.Constraint, Fraction]:
        if self._opt_loads is None:
            state = self.opt_state
            loads: dict[exact.Constraint, Fraction] = {}
            for constraint in exact.all_constraints(self.instance):
                loads[constraint] = exact.constraint_load(self.instance, state, constraint)
            self._opt_loads = loads
        return self._opt_loads


@pytest.fixture(scope="module")
def solved() -> _Solved:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    return _Solved(spec, rows)


def test_certificate_verifies(solved: _Solved) -> None:
    exact.verify_certificate(solved.instance, solved.certificate)


def test_cell_count_and_breakpoints(solved: _Solved) -> None:
    certificate = solved.certificate
    assert 2 <= len(certificate.cells) <= 48
    points = exact.breakpoints(solved.instance)
    assert len(points) == len(certificate.cells) + 1
    assert certificate.cells[0].lo == 0
    assert certificate.cells[-1].hi == 1
    for index, cell in enumerate(certificate.cells):
        assert cell.lo == points[index]
        assert cell.hi == points[index + 1]


def test_optimum_matches_scan_point(solved: _Solved) -> None:
    certificate = solved.certificate
    assert certificate.w >= _SCAN_W
    assert abs(certificate.w - _SCAN_W) <= Fraction(1, 10**9)
    # The scan stops about 1.1e-9 from the exact Borrow%.
    assert abs(certificate.b - _SCAN_B) <= Fraction(2, 10**9)


def test_optimum_matches_independent_reference(solved: _Solved) -> None:
    certificate = solved.certificate
    assert abs(certificate.w - _REFERENCE_W) <= Fraction(1, 10**24)
    assert abs(certificate.b - _REFERENCE_B) <= Fraction(1, 10**24)


def test_recorded_workbook_wr_is_strictly_worse(solved: _Solved) -> None:
    assert solved.certificate.w < _RECORDED_W


def test_exact_active_set_scans_all_constraints(solved: _Solved) -> None:
    certificate = solved.certificate
    loads = solved.opt_loads()
    active: list[str] = []
    for constraint, load in loads.items():
        slack = _ONE - certificate.w * load
        assert slack >= 0
        if slack == 0:
            active.append(f"{constraint[0]}:{constraint[1]}")
        else:
            assert slack > 0
    assert set(active) == {"terminal_net_worth:360", "ltv:225"}
    assert len(active) == 2


def test_exact_feasibility_perturbations(solved: _Solved) -> None:
    instance = solved.instance
    certificate = solved.certificate
    loads = solved.opt_loads()
    state_at_optimum = solved.opt_state

    new_w = certificate.w + _DELTA_W
    for constraint in (("terminal_net_worth", 360), ("ltv", 225)):
        assert new_w * loads[constraint] > _ONE

    state_plus = exact.replay(instance, certificate.b + _DELTA_B)
    load_plus = exact.constraint_load(instance, state_plus, ("ltv", 225))
    assert certificate.w * load_plus > _ONE

    state_minus = exact.replay(instance, certificate.b - _DELTA_B)
    load_minus = exact.constraint_load(instance, state_minus, ("terminal_net_worth", 360))
    assert certificate.w * load_minus > _ONE

    assert exact.is_feasible_exact(instance, certificate.w - _DELTA_W, certificate.b)
    for w, b in (
        (new_w, certificate.b),
        (certificate.w, certificate.b + _DELTA_B),
        (certificate.w, certificate.b - _DELTA_B),
    ):
        assert not exact.is_feasible_exact(instance, w, b)

    for b in (Fraction(-1, 10**9), Fraction(-1, 2), Fraction(-10)):
        evaluation = exact.evaluate_exact(instance, certificate.w, b)
        assert evaluation.terminal_net_worth < instance.terminal_net_worth
    assert state_at_optimum.b == certificate.b


def test_scalar_evaluation_matches_workbook_formula(solved: _Solved) -> None:
    instance = solved.instance
    spec = solved.spec
    rows = solved.rows

    def fraction_decimal(value: Fraction) -> Decimal:
        return Decimal(value.numerator) / Decimal(value.denominator)

    def close(actual: Decimal, expected: Decimal) -> bool:
        scale = max(abs(expected), Decimal(1))
        return abs(actual - expected) <= Decimal("1e-15") * scale

    for w_text, b_text in _SCALAR_POINTS:
        w = Fraction(w_text)
        b = Fraction(b_text)
        observed = exact.evaluate_exact(instance, w, b)
        with localcontext() as context:
            context.prec = 50
            expected = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=Decimal(w_text),
                borrow_pct=Decimal(b_text),
            )
            assert close(fraction_decimal(observed.min_net_worth), expected.min_net_worth)
            assert close(
                fraction_decimal(observed.terminal_net_worth),
                expected.final_net_worth,
            )
            assert close(fraction_decimal(observed.max_ltv), expected.max_ltv)


def test_tampering_w_raises_certificate_error(solved: _Solved) -> None:
    tampered = replace(solved.certificate, w=solved.certificate.w + Fraction(1, 10**12))
    with pytest.raises(exact.CertificateError):
        exact.verify_certificate(solved.instance, tampered)


def test_tampering_b_raises_certificate_error(solved: _Solved) -> None:
    tampered = replace(solved.certificate, b=solved.certificate.b + _DELTA_B)
    with pytest.raises(exact.CertificateError):
        exact.verify_certificate(solved.instance, tampered)


def test_tampering_multiplier_raises_certificate_error(solved: _Solved) -> None:
    cells = list(solved.certificate.cells)
    cell = cells[0]
    first = cell.witnesses[0]
    bad_first = replace(first, multiplier=first.multiplier + Fraction(1, 2))
    cells[0] = replace(cell, witnesses=(bad_first,) + cell.witnesses[1:])
    tampered = replace(solved.certificate, cells=tuple(cells))
    with pytest.raises(exact.CertificateError):
        exact.verify_certificate(solved.instance, tampered)


def test_inexact_values_raise_certificate_error(solved: _Solved) -> None:
    certificate = solved.certificate
    cell = certificate.cells[0]
    inexact: Any = float(cell.hi)
    witness = replace(cell.witnesses[0], multiplier=cast(Any, 1.0))
    for tampered in (
        replace(certificate, w=cast(Any, float(certificate.w))),
        replace(certificate, b=cast(Any, float(certificate.b))),
        replace(certificate, cells=(replace(cell, hi=inexact), *certificate.cells[1:])),
        replace(certificate, cells=(replace(cell, witnesses=(witness,)), *certificate.cells[1:])),
    ):
        with pytest.raises(exact.CertificateError, match="exact fractions"):
            exact.verify_certificate(solved.instance, tampered)


def test_removing_cell_raises_certificate_error(solved: _Solved) -> None:
    cells = list(solved.certificate.cells)
    del cells[len(cells) // 2]
    tampered = replace(solved.certificate, cells=tuple(cells))
    with pytest.raises(exact.CertificateError):
        exact.verify_certificate(solved.instance, tampered)


def test_moving_breakpoint_raises_affinity_error(solved: _Solved) -> None:
    cells = list(solved.certificate.cells)
    moved = cells[0].hi + Fraction(1, 10**9)
    cells[0] = replace(cells[0], hi=moved)
    cells[1] = replace(cells[1], lo=moved)
    tampered = replace(solved.certificate, cells=tuple(cells))
    with pytest.raises(exact.CertificateError, match="affine"):
        exact.verify_certificate(solved.instance, tampered)


def test_replaced_witness_raises_certificate_error(solved: _Solved) -> None:
    cells = list(solved.certificate.cells)
    cells[0] = replace(
        cells[0],
        witnesses=(exact.Witness(constraint=("net_worth", 0), multiplier=_ONE),),
    )
    tampered = replace(solved.certificate, cells=tuple(cells))
    with pytest.raises(exact.CertificateError):
        exact.verify_certificate(solved.instance, tampered)


def test_merging_adjacent_cells_fails_affinity(solved: _Solved) -> None:
    cells = list(solved.certificate.cells)
    merged = exact.Cell(
        lo=cells[0].lo,
        hi=cells[1].hi,
        witnesses=cells[0].witnesses,
    )
    tampered = replace(
        solved.certificate,
        cells=(merged,) + tuple(cells[2:]),
    )
    with pytest.raises(exact.CertificateError, match="affine"):
        exact.verify_certificate(solved.instance, tampered)


def test_unsupported_specs_fail_closed() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()

    def rejected(
        bad_spec: dict[str, Any],
        bad_rows: Sequence[Mapping[str, str]],
    ) -> None:
        with pytest.raises(ValueError):
            exact.load_instance(bad_spec, bad_rows)

    bad = copy.deepcopy(spec)
    bad["workbook_inputs"]["B25"] = "1"
    rejected(bad, rows)

    bad = copy.deepcopy(spec)
    bad["workbook_inputs"]["M36"] = "1"
    rejected(bad, rows)

    bad = copy.deepcopy(spec)
    bad["workbook_inputs"]["B22"] = "0.5"
    rejected(bad, rows)

    bad = copy.deepcopy(spec)
    bad["limits"]["borrow_pct_upper"]["value"] = "0.5"
    rejected(bad, rows)

    rejected(spec, rows[:-1])

    bad_rows = [copy.deepcopy(dict(row)) for row in rows]
    bad_rows[5]["cpi"] = "0"
    rejected(spec, bad_rows)

    bad = copy.deepcopy(spec)
    bad["limits"]["terminal_net_worth"]["value"] = "1000000000000"
    rejected(bad, rows)


def test_envelope_proposal_endpoint_interior_and_flat() -> None:
    left_endpoint = exact.minimize_upper_envelope_float([2.0, 1.0], [3.0, 0.0])
    assert left_endpoint.x == 0.0
    assert left_endpoint.value == pytest.approx(2.0)
    assert 0 in left_endpoint.active

    right_endpoint = exact.minimize_upper_envelope_float([3.0, 0.0], [2.0, 1.0])
    assert right_endpoint.x == 1.0
    assert right_endpoint.value == pytest.approx(2.0)
    assert 0 in right_endpoint.active

    interior = exact.minimize_upper_envelope_float(
        [5.0, 0.0, 1.0, -5.0],
        [0.0, 5.0, 1.0, -4.0],
    )
    assert interior.x == pytest.approx(0.5)
    assert interior.value == pytest.approx(2.5)
    assert 0 in interior.active
    assert 1 in interior.active

    flat_at_optimum = exact.minimize_upper_envelope_float(
        [2.0, 3.0, 1.0],
        [2.0, 1.0, 3.0],
    )
    assert flat_at_optimum.x == pytest.approx(0.5)
    assert flat_at_optimum.value == pytest.approx(2.0)
    assert 0 in flat_at_optimum.active

    flat_dominating = exact.minimize_upper_envelope_float(
        [2.0, 2.0, 0.0],
        [2.0, 0.0, 2.0],
    )
    assert flat_dominating.x == 0.0
    assert flat_dominating.value == pytest.approx(2.0)
    assert 0 in flat_dominating.active
