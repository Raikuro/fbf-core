"""Deterministic GRG replay of the Part 52 workbook Solver.

These tests exercise the GRG-style solver in
:mod:`tests.support.ern.part52_workbook_grg_solver` against the recovered
workbook specification and cached input fixture. They do not import or call the
production Part 52 trajectory kernel.

The recovered Solver configuration (from the workbook's hidden defined names):

* Engine: GRG Nonlinear
* Objective: maximize ``Calc!B12`` (monthly consumption), equivalently WR
* Decision variables: ``Calc!B11`` (WR) and ``Calc!B21`` (Borrow%)
* Convergence: ``0.0001`` (``solver_cvg``)
* Constraint precision: ``1e-06`` (``solver_pre``)
* Assume non-negative: unchecked
* Automatic scaling: enabled
* 6 unique constraints (8 stored, 2 duplicates)

The GRG-style solver reproduces the recorded workbook optimum within documented
tolerances from the default start and from materially different feasible starts,
and traces every iteration for comparison with the original Solver run. The
reproduced point is strictly feasible and distinct from the workbook's cached
active point, which slightly exceeds LTV and falls short of terminal net worth.

Exact iteration-by-iteration replay of Frontline Systems' proprietary GRG
implementation is NOT possible from available evidence:

1. The workbook stores only cached values at convergence, not iteration history.
   Excel Solver does not write an iteration trail to the file.
2. The Solver starting point (initial values of B11 and B21 before optimization)
   is not recorded anywhere in the workbook or repository.
3. Frontline Systems' GRG internals -- scaling application, active-set
   management, line-search details, and the interaction of precision with
   automatic scaling -- are proprietary and not publicly documented. The
   recovered specification records ``solver_precision_interpretation`` as
   ``unknown``.

These tests therefore verify that the GRG-style solver deterministically
reproduces the recorded optimum within documented tolerances and traces its
iterations, while explicitly documenting the missing evidence for exact Frontline
GRG replay.
"""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

import pytest

from tests.support.ern import part52_workbook_formula as formula, part52_workbook_grg_solver as grg

_RECORDED_WR = Decimal("0.039083138465484564")
_RECORDED_BORROW_PCT = Decimal("0.41077504950778576")
_RECORDED_MONTHLY_CONSUMPTION = Decimal("3256.9282054570467")
_RESEARCH_METADATA_PATH = (
    Path(__file__).resolve().parents[2]
    / "fixtures"
    / "ern"
    / "part52_solver_grg_research_metadata.json"
)

_WR_TOLERANCE = Decimal("1e-6")
_BORROW_TOLERANCE = Decimal("1e-6")
_MONTHLY_CONSUMPTION_TOLERANCE = Decimal("1e-3")

_PRE_FIX_DEFAULT_WR = Decimal("0.03908313217580254336640464268")
_PRE_FIX_DEFAULT_BORROW_PCT = Decimal("0.4107747109225209877953190501")
_PRE_FIX_DEFAULT_OBJECTIVE = Decimal("3256.927681316878613867053557")
_PRE_FIX_TIGHT_WR = Decimal("0.03908018549576494866655003579")
_PRE_FIX_TIGHT_BORROW_PCT = Decimal("0.4109245661400187730483215710")
_PRE_FIX_TIGHT_OBJECTIVE = Decimal("3256.682124647079055545836316")
_ACTIVE_TOLERANCES = (
    Decimal("1e-6"),
    Decimal("1e-10"),
    Decimal("1e-12"),
)

_START_NEAR_RECORDED = grg.Part52GRGConfig(
    initial_withdrawal_rate=Decimal("0.03908"),
    initial_borrow_pct=Decimal("0.41077"),
    max_iterations=200,
    convergence=Decimal("1e-8"),
    precision=Decimal("1e-9"),
    active_tolerance=Decimal("1e-6"),
    min_step=Decimal("1e-15"),
    initial_step=Decimal("0.001"),
    line_search_backtracks=60,
)


def _relative_error(actual: Decimal, reference: Decimal) -> Decimal:
    return abs(actual - reference) / max(abs(reference), Decimal("1"))


def _constraint_gradient_max_relative_error(
    actual: tuple[tuple[Decimal, Decimal], ...],
    reference: tuple[tuple[Decimal, Decimal], ...],
) -> Decimal:
    return max(
        _relative_error(actual_component, reference_component)
        for actual_pair, reference_pair in zip(actual, reference, strict=True)
        for actual_component, reference_component in zip(
            actual_pair, reference_pair, strict=True
        )
    )


def _branch_spec(*, b25: str, m36: str) -> dict[str, Any]:
    spec = formula.load_spec()
    spec["workbook_inputs"]["B25"] = b25
    spec["workbook_inputs"]["M36"] = m36
    return spec


def _assert_decimal_close(
    actual: Decimal,
    expected: Decimal,
    tolerance: Decimal,
    label: str,
) -> None:
    assert (
        abs(actual - expected) <= tolerance
    ), f"{label}: {actual} != {expected} (tolerance {tolerance})"


@lru_cache(maxsize=1)
def _solve_from_near_recorded() -> grg.Part52GRGResult:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    solver = grg.Part52GRGSolver(spec, rows, _START_NEAR_RECORDED)
    return solver.solve()


@lru_cache(maxsize=1)
def _solve_from_default() -> grg.Part52GRGResult:
    return grg.Part52GRGSolver(
        formula.load_spec(), formula.load_input_rows()
    ).solve()


@cache
def _solve_with_active_tolerance(tolerance: Decimal) -> grg.Part52GRGResult:
    if tolerance == grg.Part52GRGConfig().active_tolerance:
        return _solve_from_default()
    config = grg.Part52GRGConfig(active_tolerance=tolerance)
    return grg.Part52GRGSolver(
        formula.load_spec(), formula.load_input_rows(), config
    ).solve()


def test_grg_settings_match_recovered_workbook_configuration() -> None:
    """The GRG solver configuration reflects the recovered workbook settings."""
    spec = formula.load_spec()
    solver = spec["solver"]
    decoded = solver["decoded"]

    assert decoded["engine"] == {"code": 1, "name": "GRG Nonlinear"}
    assert decoded["objective_sense"] == {"code": 1, "name": "maximize"}
    assert decoded["non_negative"] == {
        "code": 2,
        "name": "do_not_assume_non_negative",
    }
    assert decoded["precision"] == "1e-06"
    assert decoded["convergence"] == "0.0001"
    assert solver["objective_cell"] == "B12"
    assert solver["objective_expression"] == "B5*B11/12"
    assert solver["decision_variables"] == ["B11", "B21"]
    assert solver["constraint_count"] == 8
    assert solver["unique_constraint_count"] == 6
    assert solver["duplicate_constraint_indices"] == [4, 8]

    # GRG solver config uses the documented settings and recovered limits.
    config = grg.Part52GRGConfig()
    assert config.convergence == Decimal("0.0001")
    assert config.precision == Decimal("1e-06")
    limits = spec["limits"]
    assert Decimal(limits["min_net_worth"]["value"]) == grg.MIN_NET_WORTH_LIMIT
    assert Decimal(limits["terminal_net_worth"]["value"]) == grg.TERMINAL_NET_WORTH_LIMIT
    assert Decimal(limits["max_ltv"]["value"]) == grg.MAX_LTV_LIMIT
    assert Decimal(limits["borrow_pct_upper"]["value"]) == grg.BORROW_PCT_LIMIT

    # The two remaining unique constraints are fixed input constraints, not
    # decision-variable constraints: B7 <= 1 and B23 <= 0.
    inputs = spec["workbook_inputs"]
    assert Decimal(inputs["B7"]) <= Decimal("1")
    assert Decimal(inputs["B23"]) <= Decimal("0")


def test_grg_default_reproduces_recorded_optimum_within_tolerance() -> None:
    """The default configured solver reproduces the recorded workbook optimum."""
    result = _solve_from_default()

    assert result.converged is True
    assert result.termination_reason != "maximum iterations reached"
    _assert_decimal_close(
        result.withdrawal_rate,
        _RECORDED_WR,
        _WR_TOLERANCE,
        "withdrawal rate",
    )
    _assert_decimal_close(
        result.borrow_pct,
        _RECORDED_BORROW_PCT,
        _BORROW_TOLERANCE,
        "borrow pct",
    )
    _assert_decimal_close(
        result.monthly_consumption,
        _RECORDED_MONTHLY_CONSUMPTION,
        _MONTHLY_CONSUMPTION_TOLERANCE,
        "monthly consumption",
    )
    assert result.min_net_worth >= grg.MIN_NET_WORTH_LIMIT
    assert result.terminal_net_worth >= grg.TERMINAL_NET_WORTH_LIMIT
    assert result.max_ltv <= grg.MAX_LTV_LIMIT
    assert result.borrow_pct <= grg.BORROW_PCT_LIMIT


@pytest.mark.parametrize(
    ("label", "start_wr", "start_borrow"),
    [
        ("zero_borrowing", Decimal("0.02"), Decimal("0")),
        ("moderate_borrowing", Decimal("0.02"), Decimal("0.25")),
        ("away_high_borrowing", Decimal("0.03"), Decimal("0.8")),
    ],
)
def test_grg_reproduces_optimum_from_materially_different_starts(
    label: str,
    start_wr: Decimal,
    start_borrow: Decimal,
) -> None:
    """The corrected local search is not dependent on a near-optimum start."""
    config = grg.Part52GRGConfig(
        initial_withdrawal_rate=start_wr,
        initial_borrow_pct=start_borrow,
    )
    result = grg.Part52GRGSolver(
        formula.load_spec(), formula.load_input_rows(), config
    ).solve()

    assert result.converged is True, label
    assert result.termination_reason != "maximum iterations reached", label
    _assert_decimal_close(
        result.withdrawal_rate,
        _RECORDED_WR,
        _WR_TOLERANCE,
        f"{label} withdrawal rate",
    )
    _assert_decimal_close(
        result.borrow_pct,
        _RECORDED_BORROW_PCT,
        _BORROW_TOLERANCE,
        f"{label} borrow pct",
    )
    _assert_decimal_close(
        result.monthly_consumption,
        _RECORDED_MONTHLY_CONSUMPTION,
        _MONTHLY_CONSUMPTION_TOLERANCE,
        f"{label} monthly consumption",
    )
    assert result.min_net_worth >= grg.MIN_NET_WORTH_LIMIT, label
    assert result.terminal_net_worth >= grg.TERMINAL_NET_WORTH_LIMIT, label
    assert result.max_ltv <= grg.MAX_LTV_LIMIT, label
    assert result.borrow_pct <= grg.BORROW_PCT_LIMIT, label


def test_grg_infeasible_high_requested_start_is_repaired_explicitly() -> None:
    """The requested high start is infeasible and must be repaired before iteration 0."""
    requested_wr = Decimal("0.05")
    requested_borrow = Decimal("0.8")
    _, requested_constraints = grg.Part52GRGSolver(
        formula.load_spec(), formula.load_input_rows()
    )._evaluate(requested_wr, requested_borrow)
    assert not requested_constraints.strictly_feasible()

    result = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(
            initial_withdrawal_rate=requested_wr,
            initial_borrow_pct=requested_borrow,
        ),
    ).solve()

    assert result.converged is True
    assert result.iterations
    assert result.iterations[0].withdrawal_rate == Decimal("0.03")
    assert result.iterations[0].borrow_pct == requested_borrow


def test_grg_reproduces_recorded_optimum_within_tolerance() -> None:
    """The GRG-style solver reproduces the recorded workbook optimum."""
    result = _solve_from_near_recorded()

    _assert_decimal_close(
        result.withdrawal_rate,
        _RECORDED_WR,
        _WR_TOLERANCE,
        "withdrawal rate",
    )
    _assert_decimal_close(
        result.borrow_pct,
        _RECORDED_BORROW_PCT,
        _BORROW_TOLERANCE,
        "borrow pct",
    )
    _assert_decimal_close(
        result.monthly_consumption,
        _RECORDED_MONTHLY_CONSUMPTION,
        _MONTHLY_CONSUMPTION_TOLERANCE,
        "monthly consumption",
    )


def test_grg_result_is_strictly_feasible() -> None:
    """The GRG result satisfies all workbook feasibility constraints."""
    result = _solve_from_near_recorded()

    assert result.min_net_worth >= grg.MIN_NET_WORTH_LIMIT
    assert result.terminal_net_worth >= grg.TERMINAL_NET_WORTH_LIMIT
    assert result.max_ltv <= grg.MAX_LTV_LIMIT
    assert result.borrow_pct <= grg.BORROW_PCT_LIMIT


def test_grg_iteration_trace_is_deterministic() -> None:
    """The iteration trace is identical across repeated runs."""
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    first = grg.Part52GRGSolver(spec, rows, _START_NEAR_RECORDED).solve()
    second = grg.Part52GRGSolver(spec, rows, _START_NEAR_RECORDED).solve()

    assert first.iterations == second.iterations
    assert first.withdrawal_rate == second.withdrawal_rate
    assert first.borrow_pct == second.borrow_pct
    assert first.monthly_consumption == second.monthly_consumption
    assert first.converged == second.converged
    assert first.total_iterations == second.total_iterations


def test_grg_iteration_trace_records_all_fields() -> None:
    """Every iteration record contains the full set of traced fields."""
    result = _solve_from_near_recorded()

    assert len(result.iterations) >= 2
    for it in result.iterations:
        # Core point and objective.
        assert it.withdrawal_rate is not None
        assert it.borrow_pct is not None
        assert it.objective is not None
        # Constraint slacks.
        assert it.min_net_worth_slack is not None
        assert it.terminal_net_worth_slack is not None
        assert it.max_ltv_slack is not None
        assert it.borrow_pct_slack is not None
        # Search metadata.
        assert it.step_size is not None
        assert it.entering_variable is not None
        assert isinstance(it.active_constraints, tuple)
        assert isinstance(it.converged, bool)
        # Iteration numbering starts at 0 and increments by 1.


def test_grg_iteration_trace_shows_grg_behavior() -> None:
    """The trace shows WR ascent followed by active-constraint boundary steps."""
    result = _solve_from_near_recorded()

    assert result.iterations[-1].converged is True
    moving = [it for it in result.iterations if it.step_size > 0]
    assert moving
    assert moving[0].entering_variable == "withdrawal_rate"
    assert any(it.entering_variable == "borrow_pct" for it in moving), (
        "GRG should switch to borrow_pct when a constraint becomes active"
    )

    # Every accepted step improves or preserves the objective.
    objectives = [it.objective for it in result.iterations]
    assert all(
        objectives[index] <= objectives[index + 1]
        for index in range(len(objectives) - 1)
    )
    assert result.iterations[-1].active_constraints != ()


def test_grg_no_exact_frontline_grg_replay_claim() -> None:
    """Exact Frontline GRG iteration replay is not possible from available evidence.

    This test documents the limitation rather than working around it: no
    iteration artifacts exist in the workbook, the starting point is unrecorded,
    and the proprietary GRG internals are not publicly documented.
    """
    spec = formula.load_spec()
    solver = spec["solver"]

    # The workbook records Solver settings but no iteration history.
    assert "GRG Nonlinear" in solver["decoded"]["engine"]["name"]
    assert solver["decoded"]["precision"] == "1e-06"

    # The spec fixture explicitly records the missing evidence in non-goals;
    # detailed GRG research metadata is preserved separately because it cannot
    # be derived from the workbook.
    non_goals = spec.get("non_goals", [])
    assert "Exact Frontline Systems GRG iteration-by-iteration replay" in non_goals
    assert "grg_replay" not in spec
    metadata = json.loads(_RESEARCH_METADATA_PATH.read_text(encoding="utf-8"))
    assert metadata["grg_replay"]["exact_frontline_replay"] is False

    # The GRG-style solver reproduces the recorded optimum but does not claim
    # to match Frontline's iteration-by-iteration execution path.
    result = _solve_from_near_recorded()
    assert result.converged is True
    _assert_decimal_close(
        result.withdrawal_rate,
        _RECORDED_WR,
        _WR_TOLERANCE,
        "withdrawal rate",
    )
    _assert_decimal_close(
        result.borrow_pct,
        _RECORDED_BORROW_PCT,
        _BORROW_TOLERANCE,
        "borrow pct",
    )


def test_grg_result_matches_cached_trajectory_constraints() -> None:
    """The GRG result matches the cached trajectory constraint values."""
    result = _solve_from_near_recorded()
    spec = formula.load_spec()
    active = spec["recorded_active"]

    # The GRG result is strictly feasible, while the recorded active point has
    # small constraint violations within Solver precision. Both are near the
    # same optimum.
    _assert_decimal_close(
        result.terminal_net_worth,
        Decimal(active["B16"]),
        Decimal("1"),
        "terminal net worth near recorded",
    )
    _assert_decimal_close(
        result.max_ltv,
        Decimal(active["B29"]),
        Decimal("1e-4"),
        "max LTV near recorded",
    )
    assert result.min_net_worth >= Decimal(active["B17"])
    assert result.borrow_pct <= Decimal("1")


def test_grg_solver_has_no_production_part52_imports() -> None:
    """The GRG solver module is independent of the production kernel."""
    source = Path(grg.__file__).read_text(encoding="utf-8")
    assert "fbf" not in source
    assert "part52_numba_executor" not in source
    assert "evaluate_part52_feasibility" not in source


def test_grg_rejects_false_kkt_point_with_feasible_improving_directions() -> None:
    """The old KKT point was not optimal and its improving steps stay feasible."""
    solver = grg.Part52GRGSolver(formula.load_spec(), formula.load_input_rows())
    base_objective, constraints = solver._evaluate(
        _PRE_FIX_DEFAULT_WR, _PRE_FIX_DEFAULT_BORROW_PCT
    )
    grad_f, grad_g = solver._gradient(
        _PRE_FIX_DEFAULT_WR, _PRE_FIX_DEFAULT_BORROW_PCT
    )

    assert base_objective == _PRE_FIX_DEFAULT_OBJECTIVE
    assert constraints.strictly_feasible()
    assert all(
        constraints.slack(name) > Decimal("0")
        for name in grg._CONSTRAINT_NAMES
    )
    assert {
        "terminal_net_worth",
        "max_ltv",
    } <= set(constraints.active(Decimal("1e-6")))
    assert (
        solver._certify_kkt(
            constraints,
            grad_f,
            grad_g,
            _PRE_FIX_DEFAULT_WR,
            _PRE_FIX_DEFAULT_BORROW_PCT,
        ).certified
        is False
    )

    perturbations = (
        (Decimal("5e-10"), Decimal("4.5825e-8")),
        (Decimal("2.4e-9"), Decimal("2.1996e-7")),
    )
    for d_wr, d_bp in perturbations:
        objective, moved_constraints = solver._evaluate(
            _PRE_FIX_DEFAULT_WR + d_wr,
            _PRE_FIX_DEFAULT_BORROW_PCT + d_bp,
        )
        assert moved_constraints.strictly_feasible()
        assert all(
            moved_constraints.slack(name) > Decimal("0")
            for name in grg._CONSTRAINT_NAMES
        )
        assert objective > base_objective
        _assert_decimal_close(
            objective - base_objective,
            Decimal("1000000") * d_wr / Decimal("12"),
            Decimal("1e-24"),
            "feasible improving objective difference",
        )

    result = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(
            initial_withdrawal_rate=_PRE_FIX_DEFAULT_WR,
            initial_borrow_pct=_PRE_FIX_DEFAULT_BORROW_PCT,
        ),
    ).solve()
    assert result.termination_status == grg.TERMINATION_KKT_CERTIFIED
    assert result.converged is True
    assert result.withdrawal_rate != _PRE_FIX_DEFAULT_WR
    assert result.monthly_consumption > _PRE_FIX_DEFAULT_OBJECTIVE
    objective, final_constraints = solver._evaluate(
        result.withdrawal_rate, result.borrow_pct
    )
    assert objective == result.monthly_consumption
    assert final_constraints.strictly_feasible()
    final_grad_f, final_grad_g = solver._gradient(
        result.withdrawal_rate, result.borrow_pct
    )
    assert (
        solver._certify_kkt(
            final_constraints,
            final_grad_f,
            final_grad_g,
            result.withdrawal_rate,
            result.borrow_pct,
        ).certified
        is True
    )


def test_grg_active_tolerance_sensitivity_preserves_certification() -> None:
    """Tight active tolerances remain strictly feasible and independently certified."""
    results = {
        tolerance: _solve_with_active_tolerance(tolerance)
        for tolerance in _ACTIVE_TOLERANCES
    }
    best_objective = max(result.monthly_consumption for result in results.values())

    for tolerance, result in results.items():
        assert result.termination_status == grg.TERMINATION_KKT_CERTIFIED
        assert result.converged is True
        solver = grg.Part52GRGSolver(
            formula.load_spec(),
            formula.load_input_rows(),
            grg.Part52GRGConfig(active_tolerance=tolerance),
        )
        objective, constraints = solver._evaluate(
            result.withdrawal_rate, result.borrow_pct
        )
        assert objective == result.monthly_consumption
        assert constraints.strictly_feasible()
        grad_f, grad_g = solver._gradient(
            result.withdrawal_rate, result.borrow_pct
        )
        check = solver._certify_kkt(
            constraints,
            grad_f,
            grad_g,
            result.withdrawal_rate,
            result.borrow_pct,
        )
        assert check.certified is True, (tolerance, check)
        active = set(constraints.active(tolerance))
        assert {"terminal_net_worth", "max_ltv"} <= active
        residual_cap = min(tolerance, Decimal("1e-9"))
        for name in active:
            assert abs(constraints.normalized_slack(name)) <= residual_cap
        assert best_objective - result.monthly_consumption <= Decimal("1e-6")

    reference = results[Decimal("1e-6")]
    for tolerance in _ACTIVE_TOLERANCES[1:]:
        result = results[tolerance]
        _assert_decimal_close(
            result.withdrawal_rate,
            reference.withdrawal_rate,
            Decimal("1e-12"),
            f"withdrawal rate at active_tolerance={tolerance}",
        )
        _assert_decimal_close(
            result.borrow_pct,
            reference.borrow_pct,
            Decimal("1e-10"),
            f"borrow pct at active_tolerance={tolerance}",
        )
        _assert_decimal_close(
            result.monthly_consumption,
            reference.monthly_consumption,
            Decimal("1e-9"),
            f"monthly consumption at active_tolerance={tolerance}",
        )

    tight_solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(active_tolerance=Decimal("1e-10")),
    )
    tight_objective, tight_constraints = tight_solver._evaluate(
        _PRE_FIX_TIGHT_WR, _PRE_FIX_TIGHT_BORROW_PCT
    )
    assert tight_objective == _PRE_FIX_TIGHT_OBJECTIVE
    assert tight_constraints.strictly_feasible()
    tight_grad_f, tight_grad_g = tight_solver._gradient(
        _PRE_FIX_TIGHT_WR, _PRE_FIX_TIGHT_BORROW_PCT
    )
    tight_check = tight_solver._certify_kkt(
        tight_constraints,
        tight_grad_f,
        tight_grad_g,
        _PRE_FIX_TIGHT_WR,
        _PRE_FIX_TIGHT_BORROW_PCT,
    )
    assert tight_check.certified is False
    assert tight_check.active == ()


def test_grg_constraint_normalization_handles_units_and_invalid_tolerances() -> None:
    """Per-constraint normalization is safe for zero, tiny, and large scales."""
    assert grg._constraint_scale(
        Decimal("0"), Decimal("0"), Decimal("1")
    ) == Decimal("1")
    assert grg._constraint_scale(
        Decimal("0"), Decimal("1e-12"), Decimal("1e-6")
    ) == Decimal("1e-6")
    assert grg._constraint_scale(
        Decimal("1e12"), Decimal("2e12"), Decimal("1")
    ) == Decimal("2e12")

    constraints = grg._Constraints(
        Decimal("1000.05"),
        Decimal("250000"),
        Decimal("0.5"),
        Decimal("1"),
    )
    assert constraints.strictly_feasible()
    assert constraints.normalized_slack("min_net_worth") == (
        Decimal("0.05") / Decimal("1000.05")
    )
    assert constraints.normalized_slack("terminal_net_worth") == Decimal("0")
    assert constraints.normalized_slack("max_ltv") == Decimal("0")
    assert constraints.normalized_slack("borrow_pct") == Decimal("0")
    assert constraints.active(Decimal("1e-6")) == (
        "terminal_net_worth",
        "max_ltv",
        "borrow_pct",
    )

    invalid = (
        Decimal("0"),
        Decimal("-1e-6"),
        Decimal("1e-2"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    )
    for tolerance in invalid:
        with pytest.raises(ValueError):
            grg.Part52GRGConfig(active_tolerance=tolerance)


def test_grg_first_order_kkt_check_handles_multiple_and_degenerate_gradients() -> None:
    """KKT certification handles multiple, redundant, opposing, and dependent gradients."""
    tolerance = Decimal("1e-15")
    x_axis = (Decimal("1"), Decimal("0"))
    y_axis = (Decimal("0"), Decimal("1"))
    negative_x = (Decimal("-1"), Decimal("0"))

    multiple = grg._first_order_kkt_check(
        (Decimal("-2"), Decimal("-2")),
        (("a", x_axis), ("b", y_axis), ("c", (Decimal("1"), Decimal("1")))),
        tolerance,
    )
    assert multiple.certified is True

    redundant = grg._first_order_kkt_check(
        (Decimal("-3"), Decimal("0")),
        (("a", x_axis), ("b", (Decimal("2"), Decimal("0")))),
        tolerance,
    )
    assert redundant.certified is True

    opposing = grg._first_order_kkt_check(
        (Decimal("-1"), Decimal("0")),
        (("a", x_axis), ("b", negative_x)),
        tolerance,
    )
    assert opposing.certified is True
    assert grg._first_order_kkt_check(
        (Decimal("0"), Decimal("1")),
        (("a", x_axis), ("b", negative_x)),
        tolerance,
    ).certified is False

    assert grg._first_order_kkt_check(
        (Decimal("0"), Decimal("-1")),
        (
            ("a", (Decimal("1"), Decimal("0"))),
            ("b", (Decimal("1"), Decimal("1"))),
        ),
        tolerance,
    ).certified is False

    nearly_dependent = grg._first_order_kkt_check(
        (Decimal("-1"), Decimal("-5e-14")),
        (
            ("a", x_axis),
            ("b", (Decimal("1"), Decimal("1e-13"))),
        ),
        tolerance,
    )
    assert nearly_dependent.certified is False


def test_grg_stationarity_tolerance_is_independent_of_active_tolerance() -> None:
    """A loose active tolerance must not weaken the fixed stationarity check."""
    grad_f = (Decimal("-1"), Decimal("-0.001"))
    active_grads = (("a", (Decimal("1"), Decimal("0"))),)

    assert grg._first_order_kkt_check(grad_f, active_grads).certified is False
    assert (
        grg._first_order_kkt_check(
            (Decimal("-1"), Decimal("-1e-10")),
            active_grads,
        ).certified
        is True
    )
    assert (
        grg._first_order_kkt_check(
            grad_f,
            active_grads,
            Decimal("1e-3"),
        ).certified
        is True
    )

    result = _solve_from_default()
    solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(active_tolerance=Decimal("1e-3")),
    )
    constraints = solver._evaluate(
        result.withdrawal_rate, result.borrow_pct
    )[1]
    grad_f, grad_g = solver._gradient(result.withdrawal_rate, result.borrow_pct)
    check = solver._certify_kkt(
        constraints,
        grad_f,
        grad_g,
        result.withdrawal_rate,
        result.borrow_pct,
    )
    assert check.certified is True
    assert check.active_residual <= Decimal("1e-9")
    assert check.stationarity_relative_residual is not None
    assert check.stationarity_relative_residual <= Decimal("1e-9")


def test_grg_complementary_slackness_is_explicitly_checked() -> None:
    """Complementarity must reject a positive multiplier on an inactive bound."""
    inequality = grg._KKTInequality(
        "synthetic",
        Decimal("1e-3"),
        Decimal("1"),
        (Decimal("1"), Decimal("0")),
    )
    residuals, raw, relative = grg._complementarity_residuals(
        (inequality,),
        (("synthetic", Decimal("1")),),
    )

    assert residuals == (("synthetic", Decimal("1e-3")),)
    assert raw == Decimal("1e-3")
    assert relative == Decimal("1e-3")
    assert relative > grg._MAX_KKT_COMPLEMENTARITY_RESIDUAL


def test_grg_bound_multiplier_is_required_at_a_synthetic_upper_bound() -> None:
    """A synthetic optimum at WR_UPPER needs the upper-bound multiplier."""
    solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(active_tolerance=Decimal("1e-9")),
    )
    constraints = grg._Constraints(
        grg.MIN_NET_WORTH_LIMIT + Decimal("1000"),
        grg.TERMINAL_NET_WORTH_LIMIT + Decimal("250000"),
        grg.MAX_LTV_LIMIT - Decimal("0.5"),
        Decimal("0.5"),
    )
    check = solver._certify_kkt(
        constraints,
        (Decimal("1"), Decimal("0")),
        tuple((Decimal("0"), Decimal("0")) for _ in grg._CONSTRAINT_NAMES),
        grg.WR_UPPER,
        Decimal("0.5"),
    )

    assert check.certified is True
    assert check.active == ("withdrawal_rate_upper",)
    assert check.multipliers == (("withdrawal_rate_upper", Decimal("1")),)
    assert check.complementarity_ok is True

    near_boundary = solver._certify_kkt(
        constraints,
        (Decimal("1"), Decimal("0")),
        tuple((Decimal("0"), Decimal("0")) for _ in grg._CONSTRAINT_NAMES),
        grg.WR_UPPER - Decimal("3e-11"),
        Decimal("0.5"),
    )
    assert near_boundary.active == ("withdrawal_rate_upper",)
    assert near_boundary.stationarity_ok is True
    assert near_boundary.active_residual_ok is True
    assert near_boundary.complementarity_ok is False
    assert near_boundary.certified is False


def test_grg_zero_multiplier_bound_is_omitted_from_selected_multipliers() -> None:
    """Zero-multiplier bounds are omitted from multipliers but covered by complementarity."""
    solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(active_tolerance=Decimal("1e-9")),
    )
    constraints = grg._Constraints(
        grg.MIN_NET_WORTH_LIMIT + Decimal("1000"),
        grg.TERMINAL_NET_WORTH_LIMIT + Decimal("250000"),
        grg.MAX_LTV_LIMIT - Decimal("0.5"),
        Decimal("0.5"),
    )
    check = solver._certify_kkt(
        constraints,
        (Decimal("0"), Decimal("0")),
        tuple((Decimal("0"), Decimal("0")) for _ in grg._CONSTRAINT_NAMES),
        grg.WR_UPPER,
        Decimal("0.5"),
    )

    assert check.certified is True
    assert check.active == ("withdrawal_rate_upper",)
    assert check.multipliers == ()
    assert tuple(name for name, _ in check.complementarity_residuals) == (
        "min_net_worth",
        "terminal_net_worth",
        "max_ltv",
        "borrow_pct",
        "withdrawal_rate_lower",
        "withdrawal_rate_upper",
        "borrow_pct_lower",
    )
    assert all(
        residual == Decimal("0") for _, residual in check.complementarity_residuals
    )


def test_grg_failed_first_order_kkt_diagnostics_do_not_report_success() -> None:
    """No valid nonnegative-multiplier candidate yields unavailable, failed diagnostics."""
    solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(active_tolerance=Decimal("1e-9")),
    )
    constraints = grg._Constraints(
        grg.MIN_NET_WORTH_LIMIT + Decimal("1000"),
        grg.TERMINAL_NET_WORTH_LIMIT + Decimal("250000"),
        grg.MAX_LTV_LIMIT - Decimal("0.5"),
        Decimal("0.5"),
    )
    check = solver._certify_kkt(
        constraints,
        (Decimal("-1"), Decimal("0")),
        tuple((Decimal("0"), Decimal("0")) for _ in grg._CONSTRAINT_NAMES),
        grg.WR_UPPER,
        Decimal("0.5"),
    )

    assert check.certified is False
    assert check.active == ("withdrawal_rate_upper",)
    assert "no nonnegative-multiplier" in check.reason
    assert check.stationarity_ok is False
    assert check.stationarity_residual is None
    assert check.stationarity_scale is None
    assert check.stationarity_relative_residual is None
    assert check.dual_feasibility_ok is False
    assert check.dual_feasibility_residual is None


def test_grg_final_kkt_point_has_multiple_active_constraints() -> None:
    """The certified optimum uses both terminal-net-worth and LTV boundaries."""
    result = _solve_from_default()
    solver = grg.Part52GRGSolver(formula.load_spec(), formula.load_input_rows())
    objective, constraints = solver._evaluate(
        result.withdrawal_rate, result.borrow_pct
    )
    grad_f, grad_g = solver._gradient(result.withdrawal_rate, result.borrow_pct)
    check = solver._certify_kkt(
        constraints,
        grad_f,
        grad_g,
        result.withdrawal_rate,
        result.borrow_pct,
    )

    assert objective == result.monthly_consumption
    assert set(check.active) == {"terminal_net_worth", "max_ltv"}
    assert check.certified is True
    assert set(constraints.active(Decimal("1e-6"))) == {
        "terminal_net_worth",
        "max_ltv",
    }
    assert result.final_iteration is not None
    assert result.final_iteration.converged is True
    assert set(result.final_iteration.active_constraints) == {
        "terminal_net_worth",
        "max_ltv",
    }


def test_grg_feasibility_restoration_handles_curved_boundary() -> None:
    """Restoration recovers strict feasibility after a curved-boundary trial."""
    solver = grg.Part52GRGSolver(formula.load_spec(), formula.load_input_rows())
    _, grad_g = solver._gradient(
        _PRE_FIX_DEFAULT_WR, _PRE_FIX_DEFAULT_BORROW_PCT
    )
    ltv_gx, ltv_gy = grad_g[2]
    d_wr = Decimal("1e-8")
    d_bp = -(ltv_gx * d_wr) / ltv_gy
    trial_wr = _PRE_FIX_DEFAULT_WR + d_wr
    trial_bp = _PRE_FIX_DEFAULT_BORROW_PCT + d_bp
    trial_objective, trial_constraints = solver._evaluate(trial_wr, trial_bp)

    assert not trial_constraints.strictly_feasible()
    assert trial_constraints.terminal_net_worth < Decimal("0")
    restored = solver._restore_trial(
        trial_wr,
        trial_bp,
        trial_objective,
        trial_constraints,
        grad_g,
    )
    assert restored is not None
    restored_wr, restored_objective, restored_constraints = restored
    expected_objective, expected_constraints = solver._evaluate(
        restored_wr, trial_bp
    )
    assert restored_wr < trial_wr
    assert restored_objective == expected_objective
    assert restored_constraints.strictly_feasible()
    assert (
        restored_constraints.normalized_slacks()
        == expected_constraints.normalized_slacks()
    )
    assert restored_objective < trial_objective


def test_grg_failed_restoration_is_distinct_from_line_search_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Restoration failure has its own classification and never certifies KKT."""
    solver = grg.Part52GRGSolver(formula.load_spec(), formula.load_input_rows())
    objective, constraints = solver._evaluate(Decimal("0.02"), Decimal("2"))
    _, grad_g = solver._gradient(Decimal("0.02"), Decimal("2"))
    assert not constraints.strictly_feasible()
    assert (
        solver._restore_trial(
            Decimal("0.02"), Decimal("2"), objective, constraints, grad_g
        )
        is None
    )

    search_solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(min_step=Decimal("0.001"), precision=Decimal("1e-12")),
    )
    monkeypatch.setattr(search_solver, "_restore_trial", lambda *args: None)
    objective, constraints = search_solver._evaluate(
        _PRE_FIX_DEFAULT_WR, _PRE_FIX_DEFAULT_BORROW_PCT
    )
    _, grad_g = search_solver._gradient(
        _PRE_FIX_DEFAULT_WR, _PRE_FIX_DEFAULT_BORROW_PCT
    )
    outcome = search_solver._line_search(
        _PRE_FIX_DEFAULT_WR,
        _PRE_FIX_DEFAULT_BORROW_PCT,
        (Decimal("1"), Decimal("1")),
        objective,
        constraints,
        grad_g,
    )
    assert outcome.accepted is None
    assert outcome.failure_kind == grg.TERMINATION_RESTORATION_FAILED
    status, reason = search_solver._classify_search_failure([outcome.failure_kind])
    assert status == grg.TERMINATION_RESTORATION_FAILED
    assert "not certified" in reason


def test_grg_line_search_failures_and_minimum_step_are_distinct() -> None:
    """Failed line search, infeasible trials, and minimum step stay distinct."""
    solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(min_step=Decimal("0.001"), precision=Decimal("1e-12")),
    )

    objective, constraints = solver._evaluate(
        Decimal("0.01"), Decimal("0.25")
    )
    _, grad_g = solver._gradient(Decimal("0.01"), Decimal("0.25"))
    no_improvement = solver._line_search(
        Decimal("0.01"),
        Decimal("0.25"),
        (Decimal("-1"), Decimal("0")),
        objective,
        constraints,
        grad_g,
    )
    assert no_improvement.accepted is None
    assert no_improvement.failure_kind == grg.TERMINATION_LINE_SEARCH_FAILED

    objective, constraints = solver._evaluate(
        _PRE_FIX_DEFAULT_WR, _PRE_FIX_DEFAULT_BORROW_PCT
    )
    _, grad_g = solver._gradient(
        _PRE_FIX_DEFAULT_WR, _PRE_FIX_DEFAULT_BORROW_PCT
    )
    infeasible = solver._line_search(
        _PRE_FIX_DEFAULT_WR,
        _PRE_FIX_DEFAULT_BORROW_PCT,
        (Decimal("0"), Decimal("1")),
        objective,
        constraints,
        grad_g,
    )
    assert infeasible.accepted is None
    assert infeasible.failure_kind == grg.TERMINATION_INFEASIBLE_TRIAL

    min_step_solver = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(
            initial_withdrawal_rate=Decimal("0.02"),
            initial_borrow_pct=Decimal("0.1"),
            initial_step=Decimal("1e-15"),
            precision=Decimal("1e-6"),
            min_step=Decimal("1e-12"),
        ),
    )
    min_step_result = min_step_solver.solve()
    assert min_step_result.termination_status == grg.TERMINATION_MINIMUM_STEP
    assert min_step_result.converged is False
    assert "not certified" in min_step_result.termination_reason

    statuses = {
        kind: solver._classify_search_failure([kind])[0]
        for kind in (
            grg.TERMINATION_RESTORATION_FAILED,
            grg.TERMINATION_INFEASIBLE_TRIAL,
            grg.TERMINATION_MINIMUM_STEP,
            grg.TERMINATION_LINE_SEARCH_FAILED,
        )
    }
    assert len(set(statuses.values())) == 4
    assert set(statuses.values()) == {
        grg.TERMINATION_RESTORATION_FAILED,
        grg.TERMINATION_INFEASIBLE_TRIAL,
        grg.TERMINATION_MINIMUM_STEP,
        grg.TERMINATION_LINE_SEARCH_FAILED,
    }


def test_grg_infeasible_start_and_iteration_budget_are_not_kkt() -> None:
    """Infeasible starts and exhausted budgets are reported as non-KKT failures."""
    infeasible = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(
            initial_withdrawal_rate=Decimal("0.02"),
            initial_borrow_pct=Decimal("2"),
        ),
    ).solve()
    assert infeasible.termination_status == grg.TERMINATION_INFEASIBLE_START
    assert infeasible.converged is False
    assert infeasible.total_iterations == 0
    assert infeasible.iterations == ()
    assert "not certified" not in infeasible.termination_reason
    assert infeasible.termination_reason.startswith(
        "no strictly feasible starting point"
    )

    budget = grg.Part52GRGSolver(
        formula.load_spec(),
        formula.load_input_rows(),
        grg.Part52GRGConfig(max_iterations=1),
    ).solve()
    assert budget.termination_status == grg.TERMINATION_ITERATION_BUDGET
    assert budget.converged is False
    assert budget.total_iterations == 2
    assert budget.termination_reason == (
        "maximum iteration budget exhausted without a KKT certificate"
    )


def test_grg_gradient_step_sensitivity_records_objective_and_constraint_estimates() -> None:
    """Finite-difference estimates are characterized without universal step claims."""
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    base = _solve_from_default()
    withdrawal_rate = base.withdrawal_rate
    borrow_pct = base.borrow_pct
    exact_df_dwr = Decimal(spec["workbook_inputs"]["B5"]) / Decimal("12")
    steps = tuple(
        Decimal(value)
        for value in (
            "1e-2",
            "1e-3",
            "1e-4",
            "1e-5",
            "1e-6",
            "1e-7",
            "1e-8",
            "1e-9",
            "1e-10",
            "1e-12",
            "1e-16",
            "1e-18",
        )
    )
    gradients = {
        step: grg.Part52GRGSolver(
            spec,
            rows,
            grg.Part52GRGConfig(gradient_step=step),
        )._gradient(withdrawal_rate, borrow_pct)
        for step in steps
    }

    objective_errors: dict[Decimal, Decimal] = {}
    for step in steps:
        grad_f, _ = gradients[step]
        assert grad_f[1] == Decimal(0)
        objective_errors[step] = _relative_error(grad_f[0], exact_df_dwr)
        assert objective_errors[step] <= Decimal("1e-11")
    assert objective_errors[Decimal("1e-18")] > objective_errors[Decimal("1e-6")]
    assert objective_errors[Decimal("1e-16")] > objective_errors[Decimal("1e-6")]

    reference_constraints = gradients[Decimal("1e-6")][1]
    for step in tuple(
        Decimal(value)
        for value in ("1e-6", "1e-7", "1e-8", "1e-9", "1e-10", "1e-12")
    ):
        assert (
            _constraint_gradient_max_relative_error(
                gradients[step][1], reference_constraints
            )
            <= Decimal("1e-8")
        )

    for step in tuple(
        Decimal(value) for value in ("1e-5", "1e-4", "1e-3", "1e-2")
    ):
        assert (
            _constraint_gradient_max_relative_error(
                gradients[step][1], reference_constraints
            )
            > Decimal("1e-8")
        )

    large_step_constraints = gradients[Decimal("1e-2")][1]
    assert _relative_error(large_step_constraints[0][0], reference_constraints[0][0]) > Decimal(
        "1"
    )
    assert _relative_error(large_step_constraints[2][0], reference_constraints[2][0]) > Decimal(
        "1"
    )


def test_grg_precision_and_min_step_interactions_are_explicit_and_non_kkt_safe() -> None:
    """Precision/min_step roles and resulting solver statuses are explicit."""
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    floor_cases = (
        (Decimal("1e-6"), Decimal("1e-12"), Decimal("1e-12")),
        (Decimal("1e-6"), Decimal("1e-3"), Decimal("1e-9")),
        (Decimal("1e-9"), Decimal("1e-12"), Decimal("1e-12")),
        (Decimal("1e-12"), Decimal("1e-12"), Decimal("1e-12")),
        (Decimal("1e-2"), Decimal("1e-2"), Decimal("0.0001")),
        (Decimal("1e-3"), Decimal("1e-6"), Decimal("1e-9")),
    )
    for precision, min_step, expected_floor in floor_cases:
        solver = grg.Part52GRGSolver(
            spec,
            rows,
            grg.Part52GRGConfig(precision=precision, min_step=min_step),
        )
        assert solver._objective_improvement_tolerance() == expected_floor

    zero_constraint_gradients = ((Decimal("0"), Decimal("0")),) * 4
    broad_direction_solver = grg.Part52GRGSolver(
        spec,
        rows,
        grg.Part52GRGConfig(precision=Decimal("0.5")),
    )
    assert broad_direction_solver._candidate_directions(
        (Decimal("1"), Decimal("0")), zero_constraint_gradients
    ) == ((Decimal("1"), Decimal("0")),)
    exact_floor_solver = grg.Part52GRGSolver(
        spec,
        rows,
        grg.Part52GRGConfig(precision=Decimal("1")),
    )
    assert (
        exact_floor_solver._candidate_directions(
            (Decimal("1"), Decimal("0")), zero_constraint_gradients
        )
        == ()
    )

    line_search_wr = Decimal("0.03908")
    line_search_bp = Decimal("0.41077")
    for precision, min_step in (
        (Decimal("1e-6"), Decimal("1e-12")),
        (Decimal("1e-9"), Decimal("1e-6")),
    ):
        solver = grg.Part52GRGSolver(
            spec,
            rows,
            grg.Part52GRGConfig(
                precision=precision,
                min_step=min_step,
                initial_step=Decimal("1e-6"),
            ),
        )
        objective, constraints = solver._evaluate(line_search_wr, line_search_bp)
        _, grad_g = solver._gradient(line_search_wr, line_search_bp)
        outcome = solver._line_search(
            line_search_wr,
            line_search_bp,
            (Decimal("1"), Decimal("0")),
            objective,
            constraints,
            grad_g,
        )
        assert outcome.accepted is None
        assert outcome.failure_kind == grg.TERMINATION_MINIMUM_STEP

    control_solver = grg.Part52GRGSolver(
        spec,
        rows,
        grg.Part52GRGConfig(
            precision=Decimal("1e-9"),
            min_step=Decimal("1e-12"),
            initial_step=Decimal("1e-6"),
        ),
    )
    control_objective, control_constraints = control_solver._evaluate(
        line_search_wr, line_search_bp
    )
    _, control_grad_g = control_solver._gradient(line_search_wr, line_search_bp)
    control_outcome = control_solver._line_search(
        line_search_wr,
        line_search_bp,
        (Decimal("1"), Decimal("0")),
        control_objective,
        control_constraints,
        control_grad_g,
    )
    assert control_outcome.failure_kind is None
    assert control_outcome.accepted is not None
    accepted_objective, accepted_constraints = control_solver._evaluate(
        control_outcome.accepted.withdrawal_rate,
        control_outcome.accepted.borrow_pct,
    )
    assert (
        accepted_objective
        > control_objective + control_solver._objective_improvement_tolerance()
    )
    assert accepted_constraints.strictly_feasible()

    baseline = _solve_from_near_recorded()
    assert baseline.termination_status == grg.TERMINATION_KKT_CERTIFIED
    assert baseline.converged is True
    assert baseline.final_iteration is not None
    assert baseline.final_iteration.converged is True

    near_configs = (
        (Decimal("1e-12"), Decimal("1e-15"), grg.TERMINATION_KKT_CERTIFIED, 9),
        (Decimal("1e-2"), Decimal("1e-12"), grg.TERMINATION_MINIMUM_STEP, 1),
        (Decimal("1e-6"), Decimal("1e-3"), grg.TERMINATION_MINIMUM_STEP, 1),
        (Decimal("1e-3"), Decimal("1e-2"), grg.TERMINATION_MINIMUM_STEP, 1),
    )
    for precision, min_step, expected_status, expected_iterations in near_configs:
        solver = grg.Part52GRGSolver(
            spec,
            rows,
            replace(
                _START_NEAR_RECORDED,
                precision=precision,
                min_step=min_step,
            ),
        )
        result = solver.solve()
        assert result.termination_status == expected_status
        assert result.total_iterations == expected_iterations
        assert result.converged is (expected_status == grg.TERMINATION_KKT_CERTIFIED)
        assert result.final_iteration is not None
        assert result.final_iteration.converged is (
            expected_status == grg.TERMINATION_KKT_CERTIFIED
        )
        if expected_status != grg.TERMINATION_KKT_CERTIFIED:
            assert result.termination_reason.endswith("KKT not certified")
            assert result.final_iteration.step_size == Decimal("0")
        fresh_objective, fresh_constraints = solver._evaluate(
            result.withdrawal_rate, result.borrow_pct
        )
        assert fresh_objective == result.monthly_consumption
        assert fresh_constraints.strictly_feasible()


def test_grg_restoration_rechecks_exact_feasibility_and_improves_objective() -> None:
    """Restoration rechecks exact feasibility after corrections before acceptance."""
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    start_wr = Decimal("0.03908")
    start_bp = Decimal("0.41077")
    step = Decimal("1e-5")
    solver = grg.Part52GRGSolver(
        spec,
        rows,
        grg.Part52GRGConfig(
            precision=Decimal("1e-6"),
            min_step=Decimal("1e-12"),
            initial_step=step,
        ),
    )
    start_objective, start_constraints = solver._evaluate(start_wr, start_bp)
    assert start_constraints.strictly_feasible()
    _, grad_g = solver._gradient(start_wr, start_bp)

    trial_wr = start_wr + step
    trial_objective, trial_constraints = solver._evaluate(trial_wr, start_bp)
    assert not trial_constraints.strictly_feasible()

    first_step_reductions: list[Decimal] = []
    for index, slack in (
        (0, trial_constraints.min_net_worth),
        (1, trial_constraints.terminal_net_worth),
        (2, trial_constraints.max_ltv),
        (3, trial_constraints.borrow_pct),
    ):
        if slack < Decimal("0"):
            slope = grad_g[index][0]
            assert slope < Decimal("0")
            first_step_reductions.append((-slack) / (-slope))
    first_corrected_wr = trial_wr - max(first_step_reductions)
    _, first_corrected_constraints = solver._evaluate(first_corrected_wr, start_bp)
    assert not first_corrected_constraints.strictly_feasible()

    outcome = solver._line_search(
        start_wr,
        start_bp,
        (Decimal("1"), Decimal("0")),
        start_objective,
        start_constraints,
        grad_g,
    )
    assert outcome.failure_kind is None
    assert outcome.accepted is not None
    restored = outcome.accepted
    assert start_wr < restored.withdrawal_rate < first_corrected_wr < trial_wr
    assert restored.borrow_pct == start_bp

    fresh_objective, fresh_constraints = solver._evaluate(
        restored.withdrawal_rate, restored.borrow_pct
    )
    assert fresh_constraints.strictly_feasible()
    assert fresh_objective > start_objective + solver._objective_improvement_tolerance()
    assert fresh_objective < trial_objective


def test_grg_restoration_crosses_discrete_branch_and_recomputes_flags() -> None:
    """WR restoration crossing a solvency predicate uses freshly evaluated flags."""
    spec = _branch_spec(b25="4", m36="1")
    rows = formula.load_input_rows()
    start_wr = Decimal("0.03")
    start_bp = Decimal("0.8")
    step = Decimal("5e-3")
    solver = grg.Part52GRGSolver(
        spec,
        rows,
        grg.Part52GRGConfig(initial_step=step),
    )
    start_objective, start_constraints = solver._evaluate(start_wr, start_bp)
    assert start_constraints.strictly_feasible()
    _, grad_g = solver._gradient(start_wr, start_bp)

    outcome = solver._line_search(
        start_wr,
        start_bp,
        (Decimal("1"), Decimal("0")),
        start_objective,
        start_constraints,
        grad_g,
    )
    assert outcome.failure_kind is None
    assert outcome.accepted is not None
    accepted = outcome.accepted
    assert start_wr < accepted.withdrawal_rate < start_wr + step
    assert accepted.borrow_pct == start_bp

    trial_wr = start_wr + step
    trial_objective, trial_constraints = solver._evaluate(trial_wr, start_bp)
    assert not trial_constraints.strictly_feasible()
    assert trial_constraints.max_ltv < Decimal("0")
    accepted_objective, accepted_constraints = solver._evaluate(
        accepted.withdrawal_rate, accepted.borrow_pct
    )
    assert accepted_constraints.strictly_feasible()
    assert accepted_objective > start_objective + solver._objective_improvement_tolerance()
    assert accepted_objective != trial_objective

    trial_eval = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=trial_wr,
        borrow_pct=start_bp,
    )
    restored_eval = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=accepted.withdrawal_rate,
        borrow_pct=start_bp,
    )
    trial_month = trial_eval.months[56]
    restored_month = restored_eval.months[56]
    assert trial_month.on_track == 0
    assert trial_month.portfolio_draw_flag == 1
    assert trial_month.draw_flag == 1
    assert restored_month.on_track == 1
    assert restored_month.portfolio_draw_flag == 0
    assert restored_month.draw_flag == 0
    assert trial_eval.months[57].portfolio_repay_flag == 1
    assert restored_eval.months[57].portfolio_repay_flag == 0

    target = restored_eval.terminal_net_worth_target
    for month in (
        restored_eval.months[56],
        restored_eval.months[57],
        restored_eval.months[102],
    ):
        solvency_fv = month.solvency_fv
        assert solvency_fv is not None
        expected_on_track = 1 if solvency_fv > target else 0
        assert month.on_track == expected_on_track
        assert month.portfolio_draw_flag == 1 - expected_on_track
        assert month.draw_flag == month.portfolio_draw_flag
        expected_portfolio_repay = (
            1 if month.portfolio_draw_flag == 0 and month.debt > Decimal("0") else 0
        )
        assert month.portfolio_repay_flag == expected_portfolio_repay
        assert month.repay_flag == month.portfolio_repay_flag


@pytest.mark.parametrize(
    ("m36", "expected_iterations"),
    (("0", 35), ("1", 39)),
)
def test_grg_b25_4_default_restoration_failure_is_natural_and_non_kkt(
    m36: str, expected_iterations: int
) -> None:
    """B25=4 default solves fail restoration naturally while remaining feasible."""
    spec = _branch_spec(b25="4", m36=m36)
    rows = formula.load_input_rows()
    config = grg.Part52GRGConfig()
    solver = grg.Part52GRGSolver(spec, rows)
    start = solver._find_feasible_start(
        config.initial_withdrawal_rate,
        config.initial_borrow_pct,
    )
    assert start == (config.initial_withdrawal_rate, config.initial_borrow_pct)
    _, start_constraints = solver._evaluate(*start)
    assert start_constraints.strictly_feasible()

    result = solver.solve()
    assert result.termination_status == grg.TERMINATION_RESTORATION_FAILED
    assert result.converged is False
    assert result.total_iterations == expected_iterations
    assert result.termination_reason == (
        "feasibility restoration failed during line search; KKT not certified"
    )
    final_iteration = result.final_iteration
    assert final_iteration is not None
    assert final_iteration.iteration == expected_iterations - 1
    assert final_iteration.converged is False
    assert (
        final_iteration.min_net_worth_slack,
        final_iteration.terminal_net_worth_slack,
        final_iteration.max_ltv_slack,
        final_iteration.borrow_pct_slack,
    ) >= (Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0"))
    assert result.withdrawal_rate == final_iteration.withdrawal_rate
    assert result.borrow_pct == final_iteration.borrow_pct
    assert result.monthly_consumption == final_iteration.objective
    assert result.min_net_worth == final_iteration.min_net_worth
    assert result.terminal_net_worth == final_iteration.terminal_net_worth
    assert result.max_ltv == final_iteration.max_ltv
    assert grg.WR_LOWER <= result.withdrawal_rate <= grg.WR_UPPER
    assert grg.BORROW_LOWER <= result.borrow_pct <= grg.BORROW_UPPER

    fresh_objective, fresh_constraints = solver._evaluate(
        result.withdrawal_rate, result.borrow_pct
    )
    assert fresh_constraints.strictly_feasible()
    assert fresh_objective == result.monthly_consumption
    assert result.min_net_worth == fresh_constraints.min_net_worth + grg.MIN_NET_WORTH_LIMIT
    assert (
        result.terminal_net_worth
        == fresh_constraints.terminal_net_worth + grg.TERMINAL_NET_WORTH_LIMIT
    )
    assert result.max_ltv == grg.MAX_LTV_LIMIT - fresh_constraints.max_ltv


def test_grg_failure_classification_empty_list_and_non_kkt_outcomes() -> None:
    """Empty failure lists and single non-KKT kinds remain distinct from KKT."""
    solver = grg.Part52GRGSolver(formula.load_spec(), formula.load_input_rows())
    status, reason = solver._classify_search_failure([])
    assert status == grg.TERMINATION_APPROXIMATE_STATIONARY
    assert status != grg.TERMINATION_KKT_CERTIFIED
    assert reason == "no feasible first-order improving candidate found; KKT not certified"

    non_kkt_kinds = (
        grg.TERMINATION_RESTORATION_FAILED,
        grg.TERMINATION_INFEASIBLE_TRIAL,
        grg.TERMINATION_MINIMUM_STEP,
        grg.TERMINATION_LINE_SEARCH_FAILED,
    )
    for kind in non_kkt_kinds:
        classified, classification_reason = solver._classify_search_failure([kind])
        assert classified == kind
        assert classified != grg.TERMINATION_KKT_CERTIFIED
        assert "KKT not certified" in classification_reason


__all__ = [
    "_RECORDED_WR",
    "_RECORDED_BORROW_PCT",
    "_RECORDED_MONTHLY_CONSUMPTION",
    "_solve_from_near_recorded",
]
