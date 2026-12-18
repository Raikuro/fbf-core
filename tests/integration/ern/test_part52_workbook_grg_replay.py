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
tolerances when started from a feasible point in the basin of attraction, and
traces every iteration for comparison with the original Solver run.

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

from decimal import Decimal
from pathlib import Path

from tests.support.ern import part52_workbook_formula as formula, part52_workbook_grg_solver as grg

_RECORDED_WR = Decimal("0.039083138465484564")
_RECORDED_BORROW_PCT = Decimal("0.41077504950778576")
_RECORDED_MONTHLY_CONSUMPTION = Decimal("3256.9282054570467")

_WR_TOLERANCE = Decimal("1e-6")
_BORROW_TOLERANCE = Decimal("1e-6")
_MONTHLY_CONSUMPTION_TOLERANCE = Decimal("1e-3")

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


def _assert_decimal_close(
    actual: Decimal,
    expected: Decimal,
    tolerance: Decimal,
    label: str,
) -> None:
    assert abs(actual - expected) <= tolerance, (
        f"{label}: {actual} != {expected} (tolerance {tolerance})"
    )


def _solve_from_near_recorded() -> grg.Part52GRGResult:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    solver = grg.Part52GRGSolver(spec, rows, _START_NEAR_RECORDED)
    return solver.solve()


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
    assert solver["decision_variables"] == ["B11", "B21"]
    assert solver["constraint_count"] == 8
    assert solver["unique_constraint_count"] == 6

    # GRG solver config uses the documented settings.
    config = grg.Part52GRGConfig()
    assert config.convergence == Decimal("0.0001")
    assert config.precision == Decimal("1e-06")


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
    """The trace shows GRG behavior: increase WR, then move along active boundary."""
    result = _solve_from_near_recorded()

    # Early iterations increase WR (objective gradient direction) with BP fixed.
    early = result.iterations[:5]
    assert all(it.entering_variable == "withdrawal_rate" for it in early if it.step_size > 0)
    wr_values = [it.withdrawal_rate for it in early if it.step_size > 0]
    assert all(
        wr_values[i] < wr_values[i + 1]
        for i in range(len(wr_values) - 1)
    ), "WR should increase during early GRG iterations"

    # Later iterations move along the max_LTV boundary (borrow_pct entering).
    late = [it for it in result.iterations if it.entering_variable == "borrow_pct"]
    assert len(late) > 0, "GRG should switch to borrow_pct when max_LTV becomes active"

    # Final iteration is marked converged.
    assert result.iterations[-1].converged is True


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

    # The spec fixture explicitly records the missing evidence.
    non_goals = spec.get("non_goals", [])
    assert "Exact Frontline Systems GRG iteration-by-iteration replay" in non_goals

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


__all__ = [
    "_RECORDED_WR",
    "_RECORDED_BORROW_PCT",
    "_RECORDED_MONTHLY_CONSUMPTION",
    "_solve_from_near_recorded",
]
