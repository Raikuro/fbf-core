"""GRG Nonlinear solver for the Part 52 workbook problem with iteration tracing.

This module implements a deterministic Generalized Reduced Gradient (GRG)
solver consistent with the documented Excel Solver settings recovered from the
workbook ``Timing-Leverage-Calc.xlsx``:

* Engine: GRG Nonlinear (Frontline Systems, code 1)
* Objective: maximize ``Calc!B12`` (monthly consumption), equivalently WR
  because ``B12 = B5 * B11 / 12`` and ``B5`` is fixed
* Decision variables: ``Calc!B11`` (WR) and ``Calc!B21`` (Borrow%)
* Convergence: ``0.0001`` (``solver_cvg``)
* Constraint precision: ``1e-06`` (``solver_pre``)
* Assume non-negative: unchecked (code 2, ``do_not_assume_non_negative``)
* Automatic scaling: enabled (``solver_scl = 1``)
* Max iterations: unbounded (``solver_itr = 2147483647``)
* 6 unique constraints recorded (8 stored, 2 duplicates)

The solver traces every iteration (candidate point, objective value,
constraint slacks, step size, entering variable, active constraints) to support
comparison with the original Solver run.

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
   ``unknown`` for exactly this reason.

This module therefore implements a GRG-style solver using the documented
settings. It reproduces the recorded workbook optimum within documented
tolerances and traces its own iterations, but it does not claim to match
Frontline's iteration-by-iteration execution path.

This module is test-only research support. It does not import or call the
production Part 52 trajectory kernel.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, NamedTuple

from tests.support.ern import part52_workbook_formula as formula

_ZERO = Decimal("0")
_ONE = Decimal("1")
_TWO = Decimal("2")

# Documented Solver limits from the recovered specification.
MIN_NET_WORTH_LIMIT = Decimal("1000")
TERMINAL_NET_WORTH_LIMIT = Decimal("250000")
MAX_LTV_LIMIT = Decimal("0.5")
BORROW_PCT_LIMIT = Decimal("1")

WR_LOWER = Decimal("0")
WR_UPPER = Decimal("0.06")
BORROW_LOWER = Decimal("0")
BORROW_UPPER = Decimal("1")


class _GRGIteration(NamedTuple):
    """Single recorded GRG iteration."""

    iteration: int
    withdrawal_rate: Decimal
    borrow_pct: Decimal
    objective: Decimal
    min_net_worth: Decimal
    terminal_net_worth: Decimal
    max_ltv: Decimal
    min_net_worth_slack: Decimal
    terminal_net_worth_slack: Decimal
    max_ltv_slack: Decimal
    borrow_pct_slack: Decimal
    step_size: Decimal
    entering_variable: str
    active_constraints: tuple[str, ...]
    converged: bool


@dataclass(frozen=True)
class Part52GRGConfig:
    """GRG solver configuration from documented workbook settings."""

    convergence: Decimal = Decimal("0.0001")
    precision: Decimal = Decimal("1e-06")
    active_tolerance: Decimal = Decimal("1e-3")
    min_step: Decimal = Decimal("1e-12")
    max_iterations: int = 500
    initial_step: Decimal = Decimal("0.05")
    gradient_step: Decimal = Decimal("1e-6")
    initial_withdrawal_rate: Decimal = Decimal("0.02")
    initial_borrow_pct: Decimal = Decimal("0.0")
    line_search_backtracks: int = 50


@dataclass(frozen=True)
class Part52GRGResult:
    """Result of one deterministic GRG solve run."""

    withdrawal_rate: Decimal
    borrow_pct: Decimal
    monthly_consumption: Decimal
    min_net_worth: Decimal
    terminal_net_worth: Decimal
    max_ltv: Decimal
    iterations: tuple[_GRGIteration, ...]
    converged: bool
    termination_reason: str
    total_iterations: int

    @property
    def final_iteration(self) -> _GRGIteration | None:
        if not self.iterations:
            return None
        return self.iterations[-1]


class _Constraints:
    """Constraint slacks at a point (g_i >= 0 form)."""

    __slots__ = (
        "min_net_worth",
        "terminal_net_worth",
        "max_ltv",
        "borrow_pct",
    )

    def __init__(
        self,
        min_net_worth: Decimal,
        terminal_net_worth: Decimal,
        max_ltv: Decimal,
        borrow_pct: Decimal,
    ) -> None:
        self.min_net_worth = min_net_worth - MIN_NET_WORTH_LIMIT
        self.terminal_net_worth = terminal_net_worth - TERMINAL_NET_WORTH_LIMIT
        self.max_ltv = MAX_LTV_LIMIT - max_ltv
        self.borrow_pct = BORROW_PCT_LIMIT - borrow_pct

    def all_non_negative(self, tolerance: Decimal) -> bool:
        return all(
            value >= -tolerance
            for value in (
                self.min_net_worth,
                self.terminal_net_worth,
                self.max_ltv,
                self.borrow_pct,
            )
        )

    def active(self, tolerance: Decimal) -> tuple[str, ...]:
        names: list[str] = []
        if abs(self.min_net_worth) <= tolerance:
            names.append("min_net_worth")
        if abs(self.terminal_net_worth) <= tolerance:
            names.append("terminal_net_worth")
        if abs(self.max_ltv) <= tolerance:
            names.append("max_ltv")
        if abs(self.borrow_pct) <= tolerance:
            names.append("borrow_pct")
        return tuple(names)


class Part52GRGSolver:
    """Deterministic GRG-style solver with full iteration tracing.

    Uses the independent formula evaluator in
    :mod:`tests.support.ern.part52_workbook_formula` for objective and
    constraint evaluation. Gradients are computed by central finite
    differences. The search direction is found from the feasible cone of the
    active-constraint gradients, followed by a backtracking line search that
    re-evaluates constraints at each trial step.
    """

    def __init__(
        self,
        spec: dict[str, Any],
        rows: tuple[dict[str, str], ...],
        config: Part52GRGConfig = Part52GRGConfig(),
    ) -> None:
        self._spec = spec
        self._rows = rows
        self._config = config

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def solve(self) -> Part52GRGResult:
        """Run the GRG solve and return the result with iteration trace."""
        config = self._config

        # Find a feasible starting point.
        start = self._find_feasible_start(
            config.initial_withdrawal_rate, config.initial_borrow_pct
        )
        if start is None:
            return self._failure_result(
                "no feasible starting point found within the documented domain"
            )

        wr, borrow_pct = start
        iterations: list[_GRGIteration] = []
        converged = False
        reason = "maximum iterations reached"
        consecutive_small_steps = 0

        for iteration in range(config.max_iterations):
            objective, constraints = self._evaluate(wr, borrow_pct)
            active = constraints.active(config.active_tolerance)

            # Record this iteration before moving.
            iterations.append(
                _GRGIteration(
                    iteration=iteration,
                    withdrawal_rate=wr,
                    borrow_pct=borrow_pct,
                    objective=objective,
                    min_net_worth=constraints.min_net_worth + MIN_NET_WORTH_LIMIT,
                    terminal_net_worth=constraints.terminal_net_worth + TERMINAL_NET_WORTH_LIMIT,
                    max_ltv=MAX_LTV_LIMIT - constraints.max_ltv,
                    min_net_worth_slack=constraints.min_net_worth,
                    terminal_net_worth_slack=constraints.terminal_net_worth,
                    max_ltv_slack=constraints.max_ltv,
                    borrow_pct_slack=constraints.borrow_pct,
                    step_size=_ZERO,
                    entering_variable="",
                    active_constraints=active,
                    converged=False,
                )
            )

            # Convergence: no feasible improving direction.
            grad_f, grad_g = self._gradient(wr, borrow_pct)
            direction = self._search_direction(grad_f, grad_g, active)

            if direction is None:
                converged = True
                reason = "no feasible improving direction (KKT point)"
                iterations[-1] = iterations[-1]._replace(converged=True)
                break

            # Line search with actual feasibility re-checks.
            step = self._line_search(
                wr, borrow_pct, direction, objective, constraints
            )

            if step is None or step <= config.min_step:
                consecutive_small_steps += 1
                if consecutive_small_steps >= 3:
                    converged = True
                    reason = "step size below minimum after multiple attempts"
                    break
                # Try relaxing the active set (only when constraints are active).
                if active:
                    dropped = tuple(a for a in active if a != "borrow_pct")
                    if dropped != active:
                        alt_direction = self._search_direction(
                            grad_f, grad_g, dropped
                        )
                        if alt_direction is not None:
                            alt_step = self._line_search(
                                wr, borrow_pct, alt_direction, objective, constraints
                            )
                            if alt_step is not None and alt_step > config.min_step:
                                direction = alt_direction
                                step = alt_step
                                consecutive_small_steps = 0
                            else:
                                converged = True
                                reason = "no feasible improving step"
                                break
                        else:
                            converged = True
                            reason = "no feasible improving direction after dropping constraint"
                            break
                    else:
                        converged = True
                        reason = "no feasible improving step"
                        break
                else:
                    # No constraints active but step is tiny: objective is flat
                    # or we are at a domain bound. Converge.
                    converged = True
                    reason = "no feasible improving step"
                    break
            else:
                consecutive_small_steps = 0

            # Move.
            entering = self._entering_variable(direction)
            wr = wr + step * direction[0]
            borrow_pct = borrow_pct + step * direction[1]

            # Update last iteration record with step and entering variable.
            iterations[-1] = iterations[-1]._replace(
                step_size=step,
                entering_variable=entering,
            )

        # Final evaluation at the converged point.
        final_objective, final_constraints = self._evaluate(wr, borrow_pct)
        iterations.append(
            _GRGIteration(
                iteration=len(iterations),
                withdrawal_rate=wr,
                borrow_pct=borrow_pct,
                objective=final_objective,
                min_net_worth=final_constraints.min_net_worth + MIN_NET_WORTH_LIMIT,
                terminal_net_worth=final_constraints.terminal_net_worth + TERMINAL_NET_WORTH_LIMIT,
                max_ltv=MAX_LTV_LIMIT - final_constraints.max_ltv,
                min_net_worth_slack=final_constraints.min_net_worth,
                terminal_net_worth_slack=final_constraints.terminal_net_worth,
                max_ltv_slack=final_constraints.max_ltv,
                borrow_pct_slack=final_constraints.borrow_pct,
                step_size=_ZERO,
                entering_variable="",
                active_constraints=final_constraints.active(config.precision),
                converged=converged,
            )
        )

        return Part52GRGResult(
            withdrawal_rate=wr,
            borrow_pct=borrow_pct,
            monthly_consumption=final_objective,
            min_net_worth=final_constraints.min_net_worth + MIN_NET_WORTH_LIMIT,
            terminal_net_worth=final_constraints.terminal_net_worth + TERMINAL_NET_WORTH_LIMIT,
            max_ltv=MAX_LTV_LIMIT - final_constraints.max_ltv,
            iterations=tuple(iterations),
            converged=converged,
            termination_reason=reason,
            total_iterations=len(iterations),
        )

    # ------------------------------------------------------------------
    # Internal: feasible start
    # ------------------------------------------------------------------

    def _find_feasible_start(
        self, wr: Decimal, borrow_pct: Decimal
    ) -> tuple[Decimal, Decimal] | None:
        """Scan downward in WR from the initial guess to find a feasible point."""
        config = self._config
        candidate_wr = wr
        step = Decimal("0.002")
        while candidate_wr >= WR_LOWER:
            objective, constraints = self._evaluate(candidate_wr, borrow_pct)
            if constraints.all_non_negative(config.precision):
                return candidate_wr, borrow_pct
            candidate_wr -= step
        return None

    # ------------------------------------------------------------------
    # Internal: evaluation and gradients
    # ------------------------------------------------------------------

    def _evaluate(
        self, wr: Decimal, borrow_pct: Decimal
    ) -> tuple[Decimal, _Constraints]:
        evaluation = formula.evaluate_part52_workbook(
            self._spec,
            self._rows,
            withdrawal_rate=wr,
            borrow_pct=borrow_pct,
        )
        constraints = _Constraints(
            evaluation.min_net_worth,
            evaluation.final_net_worth,
            evaluation.max_ltv,
            evaluation.borrow_pct,
        )
        return evaluation.monthly_consumption, constraints

    def _gradient(
        self, wr: Decimal, borrow_pct: Decimal
    ) -> tuple[
        tuple[Decimal, Decimal],  # grad_f: (df_dwr, df_dborrow)
        tuple[tuple[Decimal, Decimal], ...],  # grad_g per constraint
    ]:
        h = self._config.gradient_step
        f_plus_wr, _ = self._evaluate(wr + h, borrow_pct)
        f_minus_wr, _ = self._evaluate(wr - h, borrow_pct)
        f_plus_bp, _ = self._evaluate(wr, borrow_pct + h)
        f_minus_bp, _ = self._evaluate(wr, borrow_pct - h)
        df_dwr = (f_plus_wr - f_minus_wr) / (_TWO * h)
        df_dborrow = (f_plus_bp - f_minus_bp) / (_TWO * h)
        grad_f = (df_dwr, df_dborrow)

        # Constraint gradients (g_i >= 0 form).
        constraints_order = (
            "min_net_worth",
            "terminal_net_worth",
            "max_ltv",
            "borrow_pct",
        )
        grad_g: list[tuple[Decimal, Decimal]] = []
        for name in constraints_order:
            _, c_plus_wr = self._evaluate(wr + h, borrow_pct)
            _, c_minus_wr = self._evaluate(wr - h, borrow_pct)
            _, c_plus_bp = self._evaluate(wr, borrow_pct + h)
            _, c_minus_bp = self._evaluate(wr, borrow_pct - h)
            slack_plus_wr = getattr(c_plus_wr, name)
            slack_minus_wr = getattr(c_minus_wr, name)
            slack_plus_bp = getattr(c_plus_bp, name)
            slack_minus_bp = getattr(c_minus_bp, name)
            d_dwr = (slack_plus_wr - slack_minus_wr) / (_TWO * h)
            d_dbp = (slack_plus_bp - slack_minus_bp) / (_TWO * h)
            grad_g.append((d_dwr, d_dbp))

        return grad_f, tuple(grad_g)

    # ------------------------------------------------------------------
    # Internal: search direction (GRG reduced-gradient method)
    # ------------------------------------------------------------------

    def _search_direction(
        self,
        grad_f: tuple[Decimal, Decimal],
        grad_g: tuple[tuple[Decimal, Decimal], ...],
        active: tuple[str, ...],
    ) -> tuple[Decimal, Decimal] | None:
        """Find a feasible improving direction using the GRG reduced-gradient method.

        Constraints are in g_i >= 0 form. Variables are partitioned into basic
        (determined by active constraints) and non-basic (free to move). The
        reduced gradient of the objective with respect to each non-basic
        variable, holding active constraints at equality, determines the search
        direction.

        Constraints order in grad_g:
          0: min_net_worth, 1: terminal_net_worth, 2: max_ltv, 3: borrow_pct
        """
        config = self._config
        name_to_index = {
            "min_net_worth": 0,
            "terminal_net_worth": 1,
            "max_ltv": 2,
            "borrow_pct": 3,
        }
        active_grads: list[tuple[Decimal, Decimal]] = []
        for name in active:
            active_grads.append(grad_g[name_to_index[name]])

        df_dwr, df_dborrow = grad_f

        def objective_improves(d1: Decimal, d2: Decimal) -> Decimal:
            return df_dwr * d1 + df_dborrow * d2

        # No active constraints: move in the objective gradient direction,
        # projected onto the variable bounds.
        if not active_grads:
            norm = (df_dwr * df_dwr + df_dborrow * df_dborrow) ** Decimal("0.5")
            if norm <= config.precision:
                return None
            return (df_dwr / norm, df_dborrow / norm)

        # One active constraint: one basic variable, one non-basic variable.
        # Solve grad_g · d = 0 to keep the active constraint at equality,
        # then compute the reduced gradient for the non-basic variable.
        if len(active_grads) == 1:
            a, b = active_grads[0]
            if abs(a) <= config.precision and abs(b) <= config.precision:
                return None
            # Boundary direction: d such that a*d1 + b*d2 = 0.
            # d = (-b, a) or (b, -a).
            norm = (a * a + b * b) ** Decimal("0.5")
            if norm <= config.precision:
                return None
            # Two rays along the constraint boundary.
            ray1 = (-b / norm, a / norm)
            ray2 = (b / norm, -a / norm)

            best_direction: tuple[Decimal, Decimal] | None = None
            best_value = _ZERO
            for d1, d2 in (ray1, ray2):
                improvement = objective_improves(d1, d2)
                if improvement > config.precision and improvement > best_value:
                    best_value = improvement
                    best_direction = (d1, d2)
            return best_direction

        # Two or more active constraints: the feasible cone is a vertex or
        # empty in 2D. Check KKT: is the objective gradient in the cone
        # spanned by the active constraint gradients? If no feasible improving
        # direction exists, we are at a KKT point.
        # Check coordinate and boundary directions against all active constraints.
        candidates: list[tuple[Decimal, Decimal]] = []
        norm_f = (df_dwr * df_dwr + df_dborrow * df_dborrow) ** Decimal("0.5")
        if norm_f > config.precision:
            candidates.append((df_dwr / norm_f, df_dborrow / norm_f))
        candidates.extend(
            [
                (Decimal("1"), Decimal("0")),
                (Decimal("-1"), Decimal("0")),
                (Decimal("0"), Decimal("1")),
                (Decimal("0"), Decimal("-1")),
            ]
        )
        # Boundary rays from pairs of active constraint gradients.
        for i in range(len(active_grads)):
            for j in range(i + 1, len(active_grads)):
                a1, b1 = active_grads[i]
                a2, b2 = active_grads[j]
                # Cross product in 2D gives direction perpendicular to both.
                # d such that a1*d1 + b1*d2 = 0 AND a2*d1 + b2*d2 = 0.
                # In 2D this is only the zero vector unless gradients are parallel.
                det = a1 * b2 - a2 * b1
                if abs(det) <= config.precision:
                    # Parallel gradients: same boundary ray as a single constraint.
                    norm = (a1 * a1 + b1 * b1) ** Decimal("0.5")
                    if norm > config.precision:
                        candidates.append((-b1 / norm, a1 / norm))
                        candidates.append((b1 / norm, -a1 / norm))

        best_direction = None
        best_value = _ZERO
        for d1, d2 in candidates:
            cand_norm = (d1 * d1 + d2 * d2) ** Decimal("0.5")
            if cand_norm <= config.precision:
                continue
            d1 = d1 / cand_norm
            d2 = d2 / cand_norm
            feasible = True
            for a, b in active_grads:
                if a * d1 + b * d2 < -config.precision:
                    feasible = False
                    break
            if not feasible:
                continue
            improvement = objective_improves(d1, d2)
            if improvement > config.precision and improvement > best_value:
                best_value = improvement
                best_direction = (d1, d2)
        return best_direction

    def _entering_variable(self, direction: tuple[Decimal, Decimal]) -> str:
        if abs(direction[0]) >= abs(direction[1]):
            return "withdrawal_rate"
        return "borrow_pct"

    # ------------------------------------------------------------------
    # Internal: line search with actual feasibility re-checks
    # ------------------------------------------------------------------

    def _line_search(
        self,
        wr: Decimal,
        borrow_pct: Decimal,
        direction: tuple[Decimal, Decimal],
        objective_at_start: Decimal,
        constraints_at_start: _Constraints,
    ) -> Decimal | None:
        """Largest feasible step along ``direction`` via backtracking.

        Starts from ``initial_step`` and backtracks by half until a feasible
        point is found, re-evaluating constraints at each trial step. Also
        enforces variable bounds and that the objective improves.
        """
        config = self._config
        d_wr, d_bp = direction

        # Maximum step from variable bounds.
        max_step = config.initial_step
        if d_wr > _ZERO:
            bound_step = (WR_UPPER - wr) / d_wr
            if bound_step < max_step:
                max_step = bound_step
        elif d_wr < _ZERO:
            bound_step = (WR_LOWER - wr) / d_wr
            if bound_step < max_step:
                max_step = bound_step
        if d_bp > _ZERO:
            bound_step = (BORROW_UPPER - borrow_pct) / d_bp
            if bound_step < max_step:
                max_step = bound_step
        elif d_bp < _ZERO:
            bound_step = (BORROW_LOWER - borrow_pct) / d_bp
            if bound_step < max_step:
                max_step = bound_step

        if max_step <= config.precision:
            return None

        # Backtracking line search: try decreasing step sizes.
        step = max_step
        for _ in range(config.line_search_backtracks):
            trial_wr = wr + step * d_wr
            trial_bp = borrow_pct + step * d_bp

            # Enforce variable bounds on the trial point.
            if trial_wr < WR_LOWER or trial_wr > WR_UPPER:
                step /= _TWO
                continue
            if trial_bp < BORROW_LOWER or trial_bp > BORROW_UPPER:
                step /= _TWO
                continue

            trial_objective, trial_constraints = self._evaluate(trial_wr, trial_bp)

            if trial_constraints.all_non_negative(config.precision):
                if trial_objective > objective_at_start + config.precision:
                    return step
                # Objective didn't improve enough; try smaller step.
                step /= _TWO
                continue

            step /= _TWO

        return None

    # ------------------------------------------------------------------
    # Internal: failure result
    # ------------------------------------------------------------------

    def _failure_result(self, reason: str) -> Part52GRGResult:
        return Part52GRGResult(
            withdrawal_rate=_ZERO,
            borrow_pct=_ZERO,
            monthly_consumption=_ZERO,
            min_net_worth=_ZERO,
            terminal_net_worth=_ZERO,
            max_ltv=_ZERO,
            iterations=(),
            converged=False,
            termination_reason=reason,
            total_iterations=0,
        )


__all__ = [
    "BORROW_LOWER",
    "BORROW_UPPER",
    "MAX_LTV_LIMIT",
    "MIN_NET_WORTH_LIMIT",
    "Part52GRGConfig",
    "Part52GRGResult",
    "Part52GRGSolver",
    "TERMINAL_NET_WORTH_LIMIT",
    "WR_LOWER",
    "WR_UPPER",
]
