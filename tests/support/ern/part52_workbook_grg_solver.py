"""GRG Nonlinear solver for the Part 52 workbook problem with iteration tracing.

This module implements a deterministic GRG-style local solver using the
documented Excel Solver settings recovered from the workbook
``Timing-Leverage-Calc.xlsx``:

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

The fixed-input constraints ``B7 <= 1`` and ``B23 <= 0`` are satisfied by the
cached workbook inputs and are not functions of the decision variables. The
two decision-variable bounds used by the search (``WR in [0, 0.06]`` and
``Borrow% in [0, 1]``) include the workbook constraint ``B21 <= 1`` and an
implementation lower/upper domain for the economically non-negative WR.

The solver traces every iteration (candidate point, objective value,
constraint slacks, step size, entering variable, active constraints) to support
comparison with the original Solver run. Active constraints are detected using
scaled slack tolerances, and a backtracking line search restores feasibility
when a tangent step crosses a curved or discrete-switch constraint boundary.
These are deterministic implementation choices, not claims about Frontline
Systems' private scaling or active-set implementation.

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

The recovered Solver settings are represented in ``Part52GRGConfig``. This
implementation uses ``precision`` as a local numerical threshold, but its
stopping rule (no feasible improving direction or minimum-step failure), safety
``max_iterations`` budget, finite-difference scale, and constraint-scaling
behavior are deterministic implementation choices, not reconstructions of
Frontline Systems' ``convergence``, automatic-scaling, or unbounded-iteration
semantics. It reproduces the recorded workbook optimum within documented
tolerances from its default configuration and from tested materially different
feasible starts, returning a strictly feasible point. It traces its own
iterations but does not claim to match Frontline's iteration-by-iteration
execution path or to prove global optimality.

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

_CONSTRAINT_NAMES = (
    "min_net_worth",
    "terminal_net_worth",
    "max_ltv",
    "borrow_pct",
)
_CONSTRAINT_INDEX = {
    name: index for index, name in enumerate(_CONSTRAINT_NAMES)
}

# Floors make the per-constraint relative normalization safe for zero or
# near-zero limits/values. Monetary constraints use one dollar; dimensionless
# ratio constraints use one part per million.
_MONETARY_SCALE_FLOOR = Decimal("1")
_RATIO_SCALE_FLOOR = Decimal("1e-6")
_MAX_ACTIVE_TOLERANCE = Decimal("1e-3")
# KKT certification tolerances are deliberately separate from active-set
# classification. These are dimensionless relative residuals except for the
# raw primal slack and raw complementary-slackness diagnostics reported by
# ``_KKTCheck``.
_MAX_KKT_ACTIVE_RESIDUAL = Decimal("1e-9")
_MAX_KKT_STATIONARITY_RESIDUAL = Decimal("1e-9")
_MAX_KKT_DUAL_FEASIBILITY_RESIDUAL = Decimal("1e-12")
_MAX_KKT_COMPLEMENTARITY_RESIDUAL = Decimal("1e-12")
_KKT_LINEAR_INDEPENDENCE_TOLERANCE = Decimal("1e-12")
_OBJECTIVE_IMPROVEMENT_FLOOR = Decimal("1e-12")

TERMINATION_KKT_CERTIFIED = "kkt_certified"
TERMINATION_APPROXIMATE_STATIONARY = "approximate_stationary"
TERMINATION_LINE_SEARCH_FAILED = "line_search_failed"
TERMINATION_RESTORATION_FAILED = "restoration_failed"
TERMINATION_INFEASIBLE_TRIAL = "infeasible_trial"
TERMINATION_MINIMUM_STEP = "minimum_step"
TERMINATION_ITERATION_BUDGET = "iteration_budget_exhausted"
TERMINATION_INFEASIBLE_START = "infeasible_start"
TERMINATION_INCONCLUSIVE = "inconclusive"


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


class _LineSearchResult(NamedTuple):
    """Accepted line-search point after feasibility restoration."""

    step_size: Decimal
    withdrawal_rate: Decimal
    borrow_pct: Decimal


class _LineSearchOutcome(NamedTuple):
    """Accepted point or a failure classification for one line search."""

    accepted: _LineSearchResult | None
    failure_kind: str | None


@dataclass(frozen=True)
class _KKTCheck:
    """Result of the independent first-order optimality check.

    ``multipliers`` contains only the selected nonzero multipliers from the
    stationarity candidate; inactive or zero-multiplier inequalities are
    omitted. ``complementarity_residuals`` covers every explicit inequality in
    the certificate: the recovered workbook constraints, including
    ``borrow_pct <= 1``, plus the withdrawal-rate lower/upper bounds and Borrow%
    lower bound. The Borrow% upper bound is the ``borrow_pct`` workbook
    inequality itself. Stationarity, dual-feasibility, and complementarity
    totals are scale-aware relative residuals; the per-inequality complementary
    products and primal slack violation are raw values. Stationarity and
    dual-feasibility residual fields are ``None`` when no valid multiplier
    candidate exists, rather than presenting zero residuals as diagnostic
    evidence. ``active`` lists every approximately active inequality, including
    active variable bounds.
    """

    certified: bool
    active: tuple[str, ...]
    reason: str
    multipliers: tuple[tuple[str, Decimal], ...] = ()
    complementarity_residuals: tuple[tuple[str, Decimal], ...] = ()
    stationarity_residual: Decimal | None = None
    stationarity_scale: Decimal | None = None
    stationarity_relative_residual: Decimal | None = None
    primal_feasibility_residual: Decimal = _ZERO
    active_residual: Decimal = _ZERO
    dual_feasibility_residual: Decimal | None = None
    complementarity_residual: Decimal = _ZERO
    stationarity_ok: bool = False
    primal_feasibility_ok: bool = False
    active_residual_ok: bool = False
    dual_feasibility_ok: bool = False
    complementarity_ok: bool = False


@dataclass(frozen=True)
class Part52GRGConfig:
    """GRG solver configuration from documented workbook settings.

    ``active_tolerance`` is a dimensionless relative residual tolerance. A
    constraint is classified as approximately active when

    ``|slack| <= active_tolerance * max(|limit|, |evaluated_value|, floor)``

    where the floor is one dollar for monetary constraints and ``1e-6`` for
    dimensionless ratios. This normalizes every constraint in its own units
    and remains defined for zero or nearly zero limits. It is not a recovered
    workbook setting. Supported values are ``0 < active_tolerance <= 1e-3``;
    the implementation is exercised down to ``1e-12``.

    An approximate active classification is not an equality. KKT certification
    additionally requires active normalized residuals no larger than
    ``min(active_tolerance, 1e-9)``, unconditional strict primal feasibility,
    nonnegative-multiplier stationarity, dual feasibility, and explicit
    complementary slackness. Stationarity certification uses the separate
    fixed relative tolerance ``1e-9`` and therefore is not relaxed by a larger
    ``active_tolerance``; dual feasibility uses a separate relative tolerance
    of ``1e-12``. Complementary slackness uses raw products
    ``abs(mu_i * slack_i)`` normalized by
    ``max(1, abs(mu_i) * constraint_scale_i)`` with a fixed relative tolerance
    of ``1e-12``. Recovered ``convergence`` and ``max_iterations`` values are
    retained as configuration evidence, while ``max_iterations`` is a safety
    budget and the stopping classification is implementation-specific.
    """

    convergence: Decimal = Decimal("0.0001")
    precision: Decimal = Decimal("1e-06")
    active_tolerance: Decimal = Decimal("1e-6")
    min_step: Decimal = Decimal("1e-12")
    max_iterations: int = 500
    initial_step: Decimal = Decimal("0.05")
    gradient_step: Decimal = Decimal("1e-6")
    initial_withdrawal_rate: Decimal = Decimal("0.02")
    initial_borrow_pct: Decimal = Decimal("0.0")
    line_search_backtracks: int = 50

    def __post_init__(self) -> None:
        if not self.active_tolerance.is_finite():
            raise ValueError("active_tolerance must be finite")
        if self.active_tolerance <= _ZERO or self.active_tolerance > _MAX_ACTIVE_TOLERANCE:
            raise ValueError(
                "active_tolerance must satisfy 0 < active_tolerance <= 1e-3"
            )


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
    termination_status: str = TERMINATION_INCONCLUSIVE

    @property
    def final_iteration(self) -> _GRGIteration | None:
        if not self.iterations:
            return None
        return self.iterations[-1]


def _constraint_scale(
    limit: Decimal, value: Decimal, floor: Decimal
) -> Decimal:
    """Return a positive constraint scale in the constraint's own units."""
    return max(abs(limit), abs(value), floor)


class _Constraints:
    """Constraint slacks and normalized residuals at a point (g_i >= 0 form)."""

    __slots__ = (
        "min_net_worth",
        "terminal_net_worth",
        "max_ltv",
        "borrow_pct",
        "_scales",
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
        self._scales = {
            "min_net_worth": _constraint_scale(
                MIN_NET_WORTH_LIMIT, min_net_worth, _MONETARY_SCALE_FLOOR
            ),
            "terminal_net_worth": _constraint_scale(
                TERMINAL_NET_WORTH_LIMIT,
                terminal_net_worth,
                _MONETARY_SCALE_FLOOR,
            ),
            "max_ltv": _constraint_scale(
                MAX_LTV_LIMIT, max_ltv, _RATIO_SCALE_FLOOR
            ),
            "borrow_pct": _constraint_scale(
                BORROW_PCT_LIMIT, borrow_pct, _RATIO_SCALE_FLOOR
            ),
        }

    def slack(self, name: str) -> Decimal:
        value = getattr(self, name)
        if not isinstance(value, Decimal):
            raise KeyError(f"Unknown constraint: {name}")
        return value

    def scale(self, name: str) -> Decimal:
        value = self._scales.get(name)
        if value is None:
            raise KeyError(f"Unknown constraint: {name}")
        return value

    def normalized_slack(self, name: str) -> Decimal:
        return self.slack(name) / self.scale(name)

    def normalized_slacks(self) -> dict[str, Decimal]:
        return {name: self.normalized_slack(name) for name in _CONSTRAINT_NAMES}

    def strictly_feasible(self) -> bool:
        return all(self.slack(name) >= _ZERO for name in _CONSTRAINT_NAMES)

    def all_non_negative(self, tolerance: Decimal) -> bool:
        return all(
            self.slack(name) >= -tolerance for name in _CONSTRAINT_NAMES
        )

    def active(self, tolerance: Decimal) -> tuple[str, ...]:
        if tolerance <= _ZERO or not tolerance.is_finite():
            raise ValueError("Active-set tolerance must be positive and finite")
        return tuple(
            name
            for name in _CONSTRAINT_NAMES
            if abs(self.normalized_slack(name)) <= tolerance
        )


class _KKTInequality(NamedTuple):
    """One explicit inequality in g(x) >= 0 form for KKT certification."""

    name: str
    slack: Decimal
    scale: Decimal
    gradient: tuple[Decimal, Decimal]

    @property
    def normalized_slack(self) -> Decimal:
        return self.slack / self.scale


class _KKTStationarityCandidate(NamedTuple):
    """A nonnegative-multiplier stationarity candidate."""

    multipliers: tuple[tuple[str, Decimal], ...]
    stationarity_residual: Decimal
    stationarity_scale: Decimal
    dual_feasibility_residual: Decimal


def _gradient_norm(gradient: tuple[Decimal, Decimal]) -> Decimal:
    x, y = gradient
    return (x * x + y * y) ** Decimal("0.5")


def _stationarity_residual(
    grad_f: tuple[Decimal, Decimal],
    active_grads: tuple[tuple[Decimal, Decimal], ...],
    multipliers: tuple[Decimal, ...],
) -> tuple[tuple[Decimal, Decimal], Decimal]:
    residual_x = grad_f[0]
    residual_y = grad_f[1]
    scale = max(_ONE, _gradient_norm(grad_f))
    for multiplier, grad in zip(multipliers, active_grads, strict=True):
        residual_x += multiplier * grad[0]
        residual_y += multiplier * grad[1]
        scale += abs(multiplier) * _gradient_norm(grad)
    return (residual_x, residual_y), scale


def _stationarity_candidates(
    grad_f: tuple[Decimal, Decimal],
    active_grads: tuple[tuple[str, tuple[Decimal, Decimal]], ...],
    stationarity_tolerance: Decimal,
) -> tuple[_KKTStationarityCandidate, ...]:
    """Return nonnegative-multiplier stationarity candidates.

    Every candidate has at most two selected active gradients because the
    decision space is two-dimensional. Tiny negative multipliers are clamped to
    zero only within the separate relative dual-feasibility tolerance.
    """
    f_norm = _gradient_norm(grad_f)
    if f_norm <= stationarity_tolerance * max(_ONE, f_norm):
        residual, scale = _stationarity_residual(grad_f, (), ())
        return (
            _KKTStationarityCandidate(
                (),
                _gradient_norm(residual),
                scale,
                _ZERO,
            ),
        )

    candidates: list[_KKTStationarityCandidate] = []

    def add_candidate(
        raw_multipliers: tuple[tuple[str, Decimal], ...],
        grads: tuple[tuple[Decimal, Decimal], ...],
    ) -> None:
        dual_residual = max(
            (
                max(-multiplier, _ZERO) / max(_ONE, abs(multiplier))
                for _, multiplier in raw_multipliers
            ),
            default=_ZERO,
        )
        if any(
            multiplier
            < -_MAX_KKT_DUAL_FEASIBILITY_RESIDUAL * max(_ONE, abs(multiplier))
            for _, multiplier in raw_multipliers
        ):
            return
        effective = tuple(
            (name, max(multiplier, _ZERO))
            for name, multiplier in raw_multipliers
        )
        residual, scale = _stationarity_residual(
            grad_f,
            grads,
            tuple(multiplier for _, multiplier in effective),
        )
        candidates.append(
            _KKTStationarityCandidate(
                effective,
                _gradient_norm(residual),
                scale,
                dual_residual,
            )
        )

    for name, gradient in active_grads:
        g_norm = _gradient_norm(gradient)
        if g_norm <= stationarity_tolerance * max(_ONE, f_norm):
            continue
        dot = grad_f[0] * gradient[0] + grad_f[1] * gradient[1]
        multiplier = -dot / (g_norm * g_norm)
        add_candidate(((name, multiplier),), (gradient,))

    grad_items = tuple(
        (name, gradient)
        for name, gradient in active_grads
        if _gradient_norm(gradient) > _ZERO
    )
    for first_index in range(len(grad_items)):
        for second_index in range(first_index + 1, len(grad_items)):
            first_name, first = grad_items[first_index]
            second_name, second = grad_items[second_index]
            determinant = first[0] * second[1] - first[1] * second[0]
            norm_product = _gradient_norm(first) * _gradient_norm(second)
            if norm_product == _ZERO:
                continue
            if abs(determinant) <= _KKT_LINEAR_INDEPENDENCE_TOLERANCE * norm_product:
                continue
            rhs_x = -grad_f[0]
            rhs_y = -grad_f[1]
            first_multiplier = (
                rhs_x * second[1] - second[0] * rhs_y
            ) / determinant
            second_multiplier = (
                first[0] * rhs_y - rhs_x * first[1]
            ) / determinant
            add_candidate(
                (
                    (first_name, first_multiplier),
                    (second_name, second_multiplier),
                ),
                (first, second),
            )
    return tuple(candidates)


def _complementarity_residuals(
    inequalities: tuple[_KKTInequality, ...],
    multipliers: tuple[tuple[str, Decimal], ...],
) -> tuple[tuple[tuple[str, Decimal], ...], Decimal, Decimal]:
    """Return per-inequality raw products and scale-aware total residuals."""
    multiplier_map = dict(multipliers)
    raw_residuals = tuple(
        (
            inequality.name,
            abs(multiplier_map.get(inequality.name, _ZERO) * inequality.slack),
        )
        for inequality in inequalities
    )
    raw_max = max((residual for _, residual in raw_residuals), default=_ZERO)
    relative_max = max(
        (
            abs(multiplier_map.get(inequality.name, _ZERO) * inequality.slack)
            / max(
                _ONE,
                abs(multiplier_map.get(inequality.name, _ZERO))
                * inequality.scale,
            )
            for inequality in inequalities
        ),
        default=_ZERO,
    )
    return raw_residuals, raw_max, relative_max


def _kkt_inequalities(
    constraints: _Constraints,
    grad_g: tuple[tuple[Decimal, Decimal], ...],
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
) -> tuple[_KKTInequality, ...]:
    """Return every inequality represented by the KKT certificate.

    The four recovered workbook constraints include ``borrow_pct`` as the
    Borrow% upper bound ``1 - Borrow% >= 0``. The remaining variable bounds are
    explicit: WR lower/upper and Borrow% lower.
    """
    workbook = tuple(
        _KKTInequality(
            name,
            constraints.slack(name),
            constraints.scale(name),
            grad_g[_CONSTRAINT_INDEX[name]],
        )
        for name in _CONSTRAINT_NAMES
    )
    bounds = (
        _KKTInequality(
            "withdrawal_rate_lower",
            withdrawal_rate - WR_LOWER,
            _constraint_scale(WR_LOWER, withdrawal_rate, _RATIO_SCALE_FLOOR),
            (_ONE, _ZERO),
        ),
        _KKTInequality(
            "withdrawal_rate_upper",
            WR_UPPER - withdrawal_rate,
            _constraint_scale(WR_UPPER, withdrawal_rate, _RATIO_SCALE_FLOOR),
            (-_ONE, _ZERO),
        ),
        _KKTInequality(
            "borrow_pct_lower",
            borrow_pct - BORROW_LOWER,
            _constraint_scale(BORROW_LOWER, borrow_pct, _RATIO_SCALE_FLOOR),
            (_ZERO, _ONE),
        ),
    )
    return workbook + bounds


def _first_order_kkt_check(
    grad_f: tuple[Decimal, Decimal],
    active_grads: tuple[tuple[str, tuple[Decimal, Decimal]], ...],
    stationarity_tolerance: Decimal = _MAX_KKT_STATIONARITY_RESIDUAL,
) -> _KKTCheck:
    """Check stationarity for the supplied approximate active set.

    ``stationarity_tolerance`` is a dimensionless relative residual tolerance.
    It is independent of the solver's ``active_tolerance``; callers that need
    the full certificate use :meth:`Part52GRGSolver._certify_kkt`, which adds
    primal, active-residual, dual-feasibility, and complementary-slackness
    checks.
    """
    if stationarity_tolerance <= _ZERO or not stationarity_tolerance.is_finite():
        raise ValueError("Stationarity tolerance must be positive and finite")
    active_names = tuple(name for name, _ in active_grads)
    candidates = _stationarity_candidates(
        grad_f,
        active_grads,
        stationarity_tolerance,
    )
    if not candidates:
        reason = (
            "active set is empty while objective gradient is nonzero"
            if not active_grads
            else "no nonnegative-multiplier KKT certificate found on independent active gradients"
        )
        return _KKTCheck(
            False,
            active_names,
            reason,
            stationarity_residual=None,
            stationarity_scale=None,
            stationarity_relative_residual=None,
            dual_feasibility_residual=None,
            stationarity_ok=False,
            dual_feasibility_ok=False,
        )

    def relative(candidate: _KKTStationarityCandidate) -> Decimal:
        return candidate.stationarity_residual / candidate.stationarity_scale

    best = min(candidates, key=relative)
    for candidate in candidates:
        relative_residual = relative(candidate)
        if relative_residual <= stationarity_tolerance:
            selected = tuple(name for name, _ in candidate.multipliers)
            if selected:
                reason = (
                    "nonnegative-multiplier stationarity certified for one active constraint"
                    if len(selected) == 1
                    else "nonnegative-multiplier stationarity certified for two active constraints"
                )
            else:
                reason = "objective gradient is zero within numerical tolerance"
            return _KKTCheck(
                True,
                selected,
                reason,
                multipliers=candidate.multipliers,
                stationarity_residual=candidate.stationarity_residual,
                stationarity_scale=candidate.stationarity_scale,
                stationarity_relative_residual=relative_residual,
                stationarity_ok=True,
                dual_feasibility_residual=candidate.dual_feasibility_residual,
                dual_feasibility_ok=True,
            )

    return _KKTCheck(
        False,
        active_names,
        "no nonnegative-multiplier KKT certificate found on independent active gradients",
        multipliers=best.multipliers,
        stationarity_residual=best.stationarity_residual,
        stationarity_scale=best.stationarity_scale,
        stationarity_relative_residual=relative(best),
        dual_feasibility_residual=best.dual_feasibility_residual,
        stationarity_ok=False,
        dual_feasibility_ok=True,
    )


class Part52GRGSolver:
    """Deterministic GRG-style solver with full iteration tracing.

    Uses the independent formula evaluator in
    :mod:`tests.support.ern.part52_workbook_formula` for objective and
    constraint evaluation. Gradients are computed by central finite
    differences. Candidate search directions include the objective gradient,
    constraint-boundary tangent rays, and coordinate directions; an equality
    correction is also tried for the approximate active set. Each candidate is
    checked by a backtracking line search that re-evaluates constraints and
    restores feasibility when a trial crosses a curved or discrete-switch
    boundary.

    Termination is classified independently from line-search success. A
    ``kkt_certified`` result requires strict feasibility, normalized active
    residuals at equality within the active-residual cap, nonnegative KKT
    multipliers, dual feasibility, and complementary slackness. Stationarity is
    checked with a fixed relative tolerance independent of the active-set
    classification. Failed line searches, failed restoration, infeasible
    trials, minimum-step exits, and exhausted budgets are reported separately
    and are never labeled as KKT convergence.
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
        return self._solve_local(
            config.initial_withdrawal_rate,
            config.initial_borrow_pct,
        )

    def _make_iteration(
        self,
        *,
        iteration: int,
        wr: Decimal,
        borrow_pct: Decimal,
        objective: Decimal,
        constraints: _Constraints,
        step_size: Decimal = _ZERO,
        entering_variable: str = "",
        converged: bool = False,
    ) -> _GRGIteration:
        return _GRGIteration(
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
            step_size=step_size,
            entering_variable=entering_variable,
            active_constraints=constraints.active(self._config.active_tolerance),
            converged=converged,
        )

    def _solve_local(
        self, start_withdrawal_rate: Decimal, start_borrow_pct: Decimal
    ) -> Part52GRGResult:
        """Run one GRG-style local solve from a configured feasible start."""
        config = self._config

        start = self._find_feasible_start(start_withdrawal_rate, start_borrow_pct)
        if start is None:
            return self._failure_result(
                TERMINATION_INFEASIBLE_START,
                "no strictly feasible starting point found within the documented domain",
            )

        wr, borrow_pct = start
        iterations: list[_GRGIteration] = []
        objective, constraints = self._evaluate(wr, borrow_pct)
        termination_status = TERMINATION_ITERATION_BUDGET
        termination_reason = "maximum iteration budget exhausted without a KKT certificate"
        terminated = False

        for iteration in range(config.max_iterations):
            objective, constraints = self._evaluate(wr, borrow_pct)
            grad_f, grad_g = self._gradient(wr, borrow_pct)
            active = constraints.active(config.active_tolerance)
            kkt = self._certify_kkt(
                constraints,
                grad_f,
                grad_g,
                wr,
                borrow_pct,
            )

            if kkt.certified:
                iterations.append(
                    self._make_iteration(
                        iteration=iteration,
                        wr=wr,
                        borrow_pct=borrow_pct,
                        objective=objective,
                        constraints=constraints,
                        converged=True,
                    )
                )
                termination_status = TERMINATION_KKT_CERTIFIED
                termination_reason = kkt.reason
                terminated = True
                break

            accepted = self._equality_correction_step(
                wr,
                borrow_pct,
                objective,
                constraints,
                grad_g,
                active,
            )
            direction: tuple[Decimal, Decimal] | None = None
            failure_kinds: list[str] = []

            if accepted is not None:
                direction = (
                    accepted.withdrawal_rate - wr,
                    accepted.borrow_pct - borrow_pct,
                )
            else:
                for candidate in self._candidate_directions(grad_f, grad_g):
                    outcome = self._line_search(
                        wr,
                        borrow_pct,
                        candidate,
                        objective,
                        constraints,
                        grad_g,
                    )
                    if outcome.accepted is not None:
                        accepted = outcome.accepted
                        direction = candidate
                        break
                    if outcome.failure_kind is not None:
                        failure_kinds.append(outcome.failure_kind)

            if accepted is not None and direction is not None:
                iterations.append(
                    self._make_iteration(
                        iteration=iteration,
                        wr=wr,
                        borrow_pct=borrow_pct,
                        objective=objective,
                        constraints=constraints,
                        step_size=accepted.step_size,
                        entering_variable=self._entering_variable(direction),
                        converged=False,
                    )
                )
                wr = accepted.withdrawal_rate
                borrow_pct = accepted.borrow_pct
                continue

            iterations.append(
                self._make_iteration(
                    iteration=iteration,
                    wr=wr,
                    borrow_pct=borrow_pct,
                    objective=objective,
                    constraints=constraints,
                    converged=False,
                )
            )
            termination_status, termination_reason = self._classify_search_failure(
                failure_kinds
            )
            terminated = True
            break

        if not terminated:
            objective, constraints = self._evaluate(wr, borrow_pct)
            iterations.append(
                self._make_iteration(
                    iteration=len(iterations),
                    wr=wr,
                    borrow_pct=borrow_pct,
                    objective=objective,
                    constraints=constraints,
                    converged=False,
                )
            )

        converged = termination_status == TERMINATION_KKT_CERTIFIED
        return Part52GRGResult(
            withdrawal_rate=wr,
            borrow_pct=borrow_pct,
            monthly_consumption=objective,
            min_net_worth=constraints.min_net_worth + MIN_NET_WORTH_LIMIT,
            terminal_net_worth=constraints.terminal_net_worth + TERMINAL_NET_WORTH_LIMIT,
            max_ltv=MAX_LTV_LIMIT - constraints.max_ltv,
            iterations=tuple(iterations),
            converged=converged,
            termination_reason=termination_reason,
            total_iterations=len(iterations),
            termination_status=termination_status,
        )

    def _objective_improvement_tolerance(self) -> Decimal:
        return max(
            _OBJECTIVE_IMPROVEMENT_FLOOR,
            self._config.precision * self._config.min_step,
        )

    def _classify_search_failure(
        self, failure_kinds: list[str]
    ) -> tuple[str, str]:
        failures = set(failure_kinds)
        if TERMINATION_RESTORATION_FAILED in failures:
            return (
                TERMINATION_RESTORATION_FAILED,
                "feasibility restoration failed during line search; KKT not certified",
            )
        if TERMINATION_INFEASIBLE_TRIAL in failures:
            return (
                TERMINATION_INFEASIBLE_TRIAL,
                "line search encountered only infeasible trials; KKT not certified",
            )
        if TERMINATION_MINIMUM_STEP in failures:
            return (
                TERMINATION_MINIMUM_STEP,
                "minimum-step threshold reached during line search; KKT not certified",
            )
        if TERMINATION_LINE_SEARCH_FAILED in failures:
            return (
                TERMINATION_LINE_SEARCH_FAILED,
                "line search failed to find an improving feasible point; KKT not certified",
            )
        return (
            TERMINATION_APPROXIMATE_STATIONARY,
            "no feasible first-order improving candidate found; KKT not certified",
        )

    def _certify_kkt(
        self,
        constraints: _Constraints,
        grad_f: tuple[Decimal, Decimal],
        grad_g: tuple[tuple[Decimal, Decimal], ...],
        withdrawal_rate: Decimal,
        borrow_pct: Decimal,
    ) -> _KKTCheck:
        inequalities = _kkt_inequalities(
            constraints,
            grad_g,
            withdrawal_rate,
            borrow_pct,
        )
        active_names = tuple(
            inequality.name
            for inequality in inequalities
            if abs(inequality.normalized_slack) <= self._config.active_tolerance
        )
        primal_residual = max(
            (max(-inequality.slack, _ZERO) for inequality in inequalities),
            default=_ZERO,
        )
        if not constraints.strictly_feasible() or primal_residual > _ZERO:
            return _KKTCheck(
                False,
                active_names,
                "point is not strictly feasible; KKT conditions not certified",
                primal_feasibility_residual=primal_residual,
                primal_feasibility_ok=False,
            )
        residual_cap = min(
            self._config.active_tolerance, _MAX_KKT_ACTIVE_RESIDUAL
        )
        active_residual = max(
            (
                abs(inequality.normalized_slack)
                for inequality in inequalities
                if inequality.name in active_names
            ),
            default=_ZERO,
        )
        if active_residual > residual_cap:
            return _KKTCheck(
                False,
                active_names,
                "approximately active constraints are not close enough for KKT certification",
                primal_feasibility_residual=primal_residual,
                active_residual=active_residual,
                primal_feasibility_ok=True,
                active_residual_ok=False,
            )
        active_grads = tuple(
            (inequality.name, inequality.gradient)
            for inequality in inequalities
            if inequality.name in active_names
        )
        stationarity = _first_order_kkt_check(
            grad_f,
            active_grads,
            _MAX_KKT_STATIONARITY_RESIDUAL,
        )
        multipliers = stationarity.multipliers
        (
            complementarity_residuals,
            _complementarity_raw,
            complementarity_residual,
        ) = _complementarity_residuals(inequalities, multipliers)
        dual_residual = stationarity.dual_feasibility_residual
        stationarity_ok = stationarity.stationarity_ok
        dual_ok = stationarity.dual_feasibility_ok
        complementarity_ok = (
            complementarity_residual <= _MAX_KKT_COMPLEMENTARITY_RESIDUAL
        )
        certified = (
            stationarity.certified
            and stationarity_ok
            and dual_ok
            and complementarity_ok
        )
        if certified or not stationarity.certified or not stationarity_ok:
            reason = stationarity.reason
        elif not dual_ok:
            reason = "KKT dual feasibility residual exceeds certification tolerance"
        else:
            reason = "KKT complementary slackness residual exceeds certification tolerance"
        return _KKTCheck(
            certified,
            active_names,
            reason,
            multipliers=multipliers,
            complementarity_residuals=complementarity_residuals,
            stationarity_residual=stationarity.stationarity_residual,
            stationarity_scale=stationarity.stationarity_scale,
            stationarity_relative_residual=stationarity.stationarity_relative_residual,
            primal_feasibility_residual=primal_residual,
            active_residual=active_residual,
            dual_feasibility_residual=dual_residual,
            complementarity_residual=complementarity_residual,
            stationarity_ok=stationarity_ok,
            primal_feasibility_ok=True,
            active_residual_ok=True,
            dual_feasibility_ok=dual_ok,
            complementarity_ok=complementarity_ok,
        )

    def _equality_correction_step(
        self,
        wr: Decimal,
        borrow_pct: Decimal,
        objective: Decimal,
        constraints: _Constraints,
        grad_g: tuple[tuple[Decimal, Decimal], ...],
        active: tuple[str, ...],
    ) -> _LineSearchResult | None:
        """Try a Newton-style correction of near-boundary constraint equalities.

        The proposal may include constraints within the documented numerical
        boundary floor ``max(active_tolerance, 1e-9)`` even when they are not
        classified active for the KKT certificate. Proposed points are still
        accepted only when strictly feasible and objectively improving.
        """
        boundary_tolerance = max(
            self._config.active_tolerance, _MAX_KKT_ACTIVE_RESIDUAL
        )
        boundary_active = constraints.active(boundary_tolerance)
        if not boundary_active:
            return None
        indices = tuple(_CONSTRAINT_INDEX[name] for name in boundary_active)
        candidates: list[tuple[Decimal, Decimal]] = []
        for position, name in enumerate(boundary_active):
            index = indices[position]
            gx, gy = grad_g[index]
            norm_squared = gx * gx + gy * gy
            if norm_squared <= _ZERO:
                continue
            slack = constraints.slack(name)
            candidates.append((-slack * gx / norm_squared, -slack * gy / norm_squared))
        for first_pos in range(len(indices)):
            for second_pos in range(first_pos + 1, len(indices)):
                first_index = indices[first_pos]
                second_index = indices[second_pos]
                first = grad_g[first_index]
                second = grad_g[second_index]
                determinant = first[0] * second[1] - first[1] * second[0]
                norm_product = _gradient_norm(first) * _gradient_norm(second)
                if norm_product == _ZERO:
                    continue
                if abs(determinant) <= _KKT_LINEAR_INDEPENDENCE_TOLERANCE * norm_product:
                    continue
                first_slack = constraints.slack(boundary_active[first_pos])
                second_slack = constraints.slack(boundary_active[second_pos])
                rhs_x = -first_slack
                rhs_y = -second_slack
                d_wr = (rhs_x * second[1] - first[1] * rhs_y) / determinant
                d_bp = (first[0] * rhs_y - rhs_x * second[0]) / determinant
                candidates.append((d_wr, d_bp))

        best: _LineSearchResult | None = None
        best_objective = objective + self._objective_improvement_tolerance()
        for d_wr, d_bp in candidates:
            if _gradient_norm((d_wr, d_bp)) <= _ZERO:
                continue
            fraction = _ONE
            for _ in range(6):
                trial_wr = wr + fraction * d_wr
                trial_bp = borrow_pct + fraction * d_bp
                if not (
                    WR_LOWER <= trial_wr <= WR_UPPER
                    and BORROW_LOWER <= trial_bp <= BORROW_UPPER
                ):
                    fraction /= _TWO
                    continue
                trial_objective, trial_constraints = self._evaluate(
                    trial_wr, trial_bp
                )
                if (
                    trial_constraints.strictly_feasible()
                    and trial_objective > best_objective
                ):
                    best_objective = trial_objective
                    step_length = _gradient_norm(
                        (trial_wr - wr, trial_bp - borrow_pct)
                    )
                    best = _LineSearchResult(
                        step_length, trial_wr, trial_bp
                    )
                    break
                fraction /= _TWO
        return best

    def _candidate_directions(
        self,
        grad_f: tuple[Decimal, Decimal],
        grad_g: tuple[tuple[Decimal, Decimal], ...],
    ) -> tuple[tuple[Decimal, Decimal], ...]:
        raw_directions: list[tuple[Decimal, Decimal]] = []

        def add(direction: tuple[Decimal, Decimal]) -> None:
            norm = _gradient_norm(direction)
            if norm <= _ZERO:
                return
            normalized = (direction[0] / norm, direction[1] / norm)
            if normalized not in raw_directions:
                raw_directions.append(normalized)

        add(grad_f)
        for gx, gy in grad_g:
            norm = _gradient_norm((gx, gy))
            if norm <= _ZERO:
                continue
            add((-gy / norm, gx / norm))
            add((gy / norm, -gx / norm))
        for direction in (
            (_ONE, _ZERO),
            (-_ONE, _ZERO),
            (_ZERO, _ONE),
            (_ZERO, -_ONE),
        ):
            add(direction)

        f_norm = _gradient_norm(grad_f)
        directional_floor = self._config.precision * max(_ONE, f_norm)
        improving = [
            (grad_f[0] * direction[0] + grad_f[1] * direction[1], direction)
            for direction in raw_directions
        ]
        improving = [
            (value, direction)
            for value, direction in improving
            if value > directional_floor
        ]
        improving.sort(key=lambda item: item[0], reverse=True)
        return tuple(direction for _, direction in improving)

    # ------------------------------------------------------------------
    # Internal: feasible start
    # ------------------------------------------------------------------

    def _find_feasible_start(
        self, wr: Decimal, borrow_pct: Decimal
    ) -> tuple[Decimal, Decimal] | None:
        """Scan downward in WR for a point satisfying domain bounds and constraints."""
        candidate_wr = wr
        step = Decimal("0.002")
        if not (BORROW_LOWER <= borrow_pct <= BORROW_UPPER):
            return None
        while candidate_wr >= WR_LOWER:
            if candidate_wr <= WR_UPPER:
                objective, constraints = self._evaluate(candidate_wr, borrow_pct)
                if constraints.strictly_feasible():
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
        f_plus_wr, c_plus_wr = self._evaluate(wr + h, borrow_pct)
        f_minus_wr, c_minus_wr = self._evaluate(wr - h, borrow_pct)
        f_plus_bp, c_plus_bp = self._evaluate(wr, borrow_pct + h)
        f_minus_bp, c_minus_bp = self._evaluate(wr, borrow_pct - h)
        df_dwr = (f_plus_wr - f_minus_wr) / (_TWO * h)
        df_dborrow = (f_plus_bp - f_minus_bp) / (_TWO * h)
        grad_f = (df_dwr, df_dborrow)

        grad_g: list[tuple[Decimal, Decimal]] = []
        for name in _CONSTRAINT_NAMES:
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
        """Return the best candidate improving direction for the active set.

        This helper is a linearized directional search only. It does not prove
        local optimality; termination requires :meth:`_certify_kkt`.
        """
        candidates = self._candidate_directions(grad_f, grad_g)
        active_indices = tuple(_CONSTRAINT_INDEX[name] for name in active)
        for direction in candidates:
            feasible = True
            for index in active_indices:
                gx, gy = grad_g[index]
                norm = _gradient_norm((gx, gy))
                if norm <= _ZERO:
                    continue
                directional = (gx * direction[0] + gy * direction[1]) / norm
                if directional < -self._config.precision:
                    feasible = False
                    break
            if feasible:
                return direction
        return None

    def _entering_variable(self, direction: tuple[Decimal, Decimal]) -> str:
        if abs(direction[0]) >= abs(direction[1]):
            return "withdrawal_rate"
        return "borrow_pct"

    # ------------------------------------------------------------------
    # Internal: line search with actual feasibility re-checks
    # ------------------------------------------------------------------

    def _restore_trial(
        self,
        trial_wr: Decimal,
        trial_bp: Decimal,
        trial_objective: Decimal,
        trial_constraints: _Constraints,
        grad_g: tuple[tuple[Decimal, Decimal], ...],
    ) -> tuple[Decimal, Decimal, _Constraints] | None:
        """Restore feasibility by reducing WR at a trial Borrow% point.

        A tangent step along a nonlinear active constraint can leave the
        feasible set because of curvature or discrete workbook thresholds.
        Lowering WR is conservative for the local active constraints here:
        it increases both growth slack and LTV slack.  Use the active-set
        finite-difference derivatives to estimate the restoration correction.
        """
        names = (
            "min_net_worth",
            "terminal_net_worth",
            "max_ltv",
            "borrow_pct",
        )
        wr = trial_wr
        objective = trial_objective
        constraints = trial_constraints
        for _ in range(6):
            if constraints.all_non_negative(_ZERO):
                return wr, objective, constraints
            required_reduction = _ZERO
            for index, name in enumerate(names):
                slack = getattr(constraints, name)
                if slack < _ZERO:
                    slope_wr = grad_g[index][0]
                    if slope_wr >= _ZERO:
                        return None
                    needed = (-slack) / (-slope_wr)
                    if needed > required_reduction:
                        required_reduction = needed
            if required_reduction <= _ZERO:
                return None
            wr -= required_reduction
            if wr < WR_LOWER:
                return None
            objective, constraints = self._evaluate(wr, trial_bp)
        if constraints.all_non_negative(_ZERO):
            return wr, objective, constraints
        return None

    def _line_search(
        self,
        wr: Decimal,
        borrow_pct: Decimal,
        direction: tuple[Decimal, Decimal],
        objective_at_start: Decimal,
        constraints_at_start: _Constraints,
        grad_g: tuple[tuple[Decimal, Decimal], ...],
    ) -> _LineSearchOutcome:
        """Backtracking line search with strict feasibility restoration.

        Returns an accepted strictly feasible improving point or a distinct
        failure classification. Failure is never treated as a KKT certificate.
        """
        config = self._config
        d_wr, d_bp = direction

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

        if max_step <= config.precision or max_step <= config.min_step:
            return _LineSearchOutcome(None, TERMINATION_MINIMUM_STEP)

        saw_restoration_failure = False
        saw_infeasible_trial = False
        saw_no_improvement = False
        step = max_step
        for _ in range(config.line_search_backtracks):
            if step <= config.min_step:
                break
            trial_wr = wr + step * d_wr
            trial_bp = borrow_pct + step * d_bp

            if not (
                WR_LOWER <= trial_wr <= WR_UPPER
                and BORROW_LOWER <= trial_bp <= BORROW_UPPER
            ):
                saw_infeasible_trial = True
                step /= _TWO
                continue

            trial_objective, trial_constraints = self._evaluate(trial_wr, trial_bp)
            if not trial_constraints.strictly_feasible():
                if d_wr <= _ZERO:
                    saw_infeasible_trial = True
                    step /= _TWO
                    continue
                restored = self._restore_trial(
                    trial_wr,
                    trial_bp,
                    trial_objective,
                    trial_constraints,
                    grad_g,
                )
                if restored is None:
                    saw_restoration_failure = True
                    step /= _TWO
                    continue
                trial_wr, trial_objective, trial_constraints = restored

            if trial_objective > objective_at_start + self._objective_improvement_tolerance():
                return _LineSearchOutcome(
                    _LineSearchResult(step, trial_wr, trial_bp), None
                )
            saw_no_improvement = True
            step /= _TWO

        if saw_restoration_failure:
            return _LineSearchOutcome(None, TERMINATION_RESTORATION_FAILED)
        if saw_infeasible_trial:
            return _LineSearchOutcome(None, TERMINATION_INFEASIBLE_TRIAL)
        if saw_no_improvement:
            return _LineSearchOutcome(None, TERMINATION_LINE_SEARCH_FAILED)
        return _LineSearchOutcome(None, TERMINATION_MINIMUM_STEP)

    # ------------------------------------------------------------------
    # Internal: failure result
    # ------------------------------------------------------------------

    def _failure_result(
        self, status: str, reason: str
    ) -> Part52GRGResult:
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
            termination_status=status,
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
