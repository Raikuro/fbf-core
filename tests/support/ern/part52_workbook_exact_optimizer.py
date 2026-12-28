"""Exact-rational global optimality certificate for the recovered Part 52 workbook.

For the frozen cohort and branch ``B25=3`` with ``M36=0``, ``B22=1`` and
``borrow_pct_upper=1``, this module certifies the maximum withdrawal rate ``w``
over every real pair ``(w, b)`` with borrow fraction ``b <= 1``.  Like the
workbook's Solver model, it needs no lower bound on ``w`` or ``b`` and no upper
bound on ``w``.  Floats only propose witnesses; exact fractions prove them.

The proof first covers ``w > 0`` and ``0 <= b <= 1``.  With
``k = B5/12`` and the exact market factors ``alpha`` and ``beta``, the normalized
states satisfy ``p_t = B5*G_t - w*R_t(b)``, ``d_t = w*D_t(b)``, and every
inequality has the form ``w * A_i(b) <= r_i`` with ``r_i > 0``.  The load is
``A_i(b)/r_i``.  The repayment branch ``max(D_t - k, 0)`` only creates a new affine
piece where ``D_t(b) = k``; on ``[0, 1]`` exact forward propagation of the
affine pair ``(constant, slope)`` locates all such crossings.  The resulting
closed cells cover ``[0, 1]`` without gaps or overlap, and all loads are affine
on each cell.  On a cell the largest feasible ``w`` is
``1 / min_b max_i load_i(b)``.  Convex combinations of at most two loads bound
that envelope from below, so they bound ``w`` from above on the whole cell.

Certificate checking never calls the solver and is exact:

1. Cells cover ``[0, 1]`` with positive width and shared endpoints.
2. A cell is affine iff no repayment month has ``D_t(lo)-k`` and ``D_t(hi)-k``
   with strictly opposite signs.  By induction ``D_t`` and ``R_t`` are affine
   on the cell up to that month; an affine function cannot cross ``k`` inside
   an interval if its endpoint values do not have opposite signs, so
   ``max(D_t-k, 0)`` and ``k + min(D_t, k)`` choose a single affine branch on
   the whole closed cell.  This preserves affinity for the next month through
   multiplication by positive ``beta`` and ``alpha``.
3. Each cell has one or two witnesses with positive exact multipliers summing
   to one.  Their combined load is at least ``1/w*`` at both endpoints, and
   strictly above it at both endpoints for cells not containing ``b*``.
4. A cell containing ``b*`` proves uniqueness: with two witnesses both loads at
   ``b*`` equal ``1/w*`` and their slopes have strictly opposite signs; with one
   witness ``b*`` is an endpoint and the load at the other endpoint is larger.
5. The original unnormalized workbook recurrence at ``(w*, b*)`` attains all
   constraints (including the ``1.01`` LTV fallback and the repayment guard
   ``debt > 0``).
6. For ``b < 0`` and ``w > 0``, ``D_t(b) <= 0`` always because the constant
   term is zero and draw months only add a positive multiple of ``b``.  Thus
   debt never becomes positive at a repayment month, repayments are treated as
   inactive, and ``D`` and ``R`` are affine in ``b`` on ``(-inf, 0]``.  The
   verifier propagates those constant/slope pairs, checks that the terminal
   net-worth load has negative slope in ``b`` and exceeds ``1/w*`` at ``b=0``,
   so every ``b < 0`` only admits a strictly smaller ``w``.  Rates ``w <= 0``
   are trivially smaller than the positive certified ``w*``.

LTV division is safe on ``0 <= b <= 1``: debt is nonnegative, net-worth
constraints at ``t=1..359`` and the terminal net-worth constraint force positive
portfolios there (hence positive post-action portfolios via
``p_{t+1} = alpha_{t+1} * p'_t``), and the terminal portfolio is positive too.
The workbook's ``1.01`` fallback is therefore unreachable on the feasible set
and is infeasible anyway because ``1.01 > max_ltv``; clearing the positive LTV
limit turns each LTV inequality into the linear load used below.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

ZERO = Fraction(0)
ONE = Fraction(1)
FALLBACK_LTV = Fraction(101, 100)
Constraint = tuple[str, int]


class CertificateError(ValueError):
    """Raised when an exact-rational global optimality certificate fails."""


@dataclass(frozen=True)
class ExactInstance:
    """Frozen exact-rational inputs of the Part 52 workbook recurrence."""

    b5: Fraction
    k: Fraction
    b22: Fraction
    min_net_worth: Fraction
    terminal_net_worth: Fraction
    max_ltv: Fraction
    borrow_pct_upper: Fraction
    alpha: tuple[Fraction, ...]
    beta: tuple[Fraction, ...]
    action: tuple[str, ...]
    growth: tuple[Fraction, ...]


@dataclass(frozen=True)
class ReplayState:
    """Exact normalized states at one borrow fraction ``b``."""

    b: Fraction
    D: tuple[Fraction, ...]
    R: tuple[Fraction, ...]
    D_after: tuple[Fraction, ...]
    C: tuple[Fraction, ...]


@dataclass(frozen=True)
class ExactEvaluation:
    """Original unnormalized workbook metrics at one ``(w, b)`` pair."""

    min_net_worth: Fraction
    terminal_net_worth: Fraction
    max_ltv: Fraction


@dataclass(frozen=True)
class Witness:
    """A constraint and its positive exact support multiplier."""

    constraint: Constraint
    multiplier: Fraction


@dataclass(frozen=True)
class Cell:
    """Closed borrow-fraction cell with its support witnesses."""

    lo: Fraction
    hi: Fraction
    witnesses: tuple[Witness, ...]


@dataclass(frozen=True)
class Certificate:
    """Exact certificate of the global maximum withdrawal rate and borrow fraction."""

    w: Fraction
    b: Fraction
    cells: tuple[Cell, ...]


@dataclass(frozen=True)
class EnvelopeProposal:
    """Float proposal for a one-dimensional upper-envelope minimizer."""

    x: float
    value: float
    active: tuple[int, ...]


def _mapping(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"Part 52 specification is missing object {name!r}")
    return value


def _exact(value: object, name: str) -> Fraction:
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"Part 52 value {name!r} is not an exact decimal") from exc


def _required_input(inputs: Mapping[str, Any], cell: str) -> Fraction:
    if cell not in inputs:
        raise ValueError(f"Part 52 workbook inputs are missing {cell!r}")
    return _exact(inputs[cell], cell)


def _required_limit(limits: Mapping[str, Any], key: str) -> Fraction:
    entry = limits.get(key)
    if not isinstance(entry, Mapping) or "value" not in entry:
        raise ValueError(f"Part 52 limits are missing {key!r}")
    return _exact(entry["value"], key)


def load_instance(spec: Mapping[str, Any], rows: Sequence[Mapping[str, str]]) -> ExactInstance:
    """Build and validate the frozen exact instance, failing closed with ValueError."""
    cohort = _mapping(spec.get("cohort"), "cohort")
    if "observation_count" not in cohort or "withdrawal_months" not in cohort:
        raise ValueError("Part 52 cohort dimensions are missing")
    observation_count = int(str(cohort["observation_count"]))
    months = int(str(cohort["withdrawal_months"]))
    if observation_count != 361 or months != 360:
        raise ValueError("unsupported Part 52 cohort dimensions")
    if len(rows) != observation_count:
        raise ValueError("Part 52 input row count does not match cohort")
    inputs = _mapping(spec.get("workbook_inputs"), "workbook_inputs")
    limits = _mapping(spec.get("limits"), "limits")
    b5 = _required_input(inputs, "B5")
    b7 = _required_input(inputs, "B7")
    b8 = _required_input(inputs, "B8")
    b9 = _required_input(inputs, "B9")
    b20 = _required_input(inputs, "B20")
    b22 = _required_input(inputs, "B22")
    b23 = _required_input(inputs, "B23")
    b24 = _required_input(inputs, "B24")
    b25 = _required_input(inputs, "B25")
    m36 = _required_input(inputs, "M36")
    if b25 != 3:
        raise ValueError("unsupported Part 52 B25 branch")
    if m36 != 0:
        raise ValueError("unsupported Part 52 M36 debt model")
    if b22 != 1:
        raise ValueError("unsupported Part 52 B22 repayment cap")
    if b5 <= ZERO:
        raise ValueError("Part 52 B5 must be positive")
    min_net_worth = _required_limit(limits, "min_net_worth")
    terminal_net_worth = _required_limit(limits, "terminal_net_worth")
    max_ltv = _required_limit(limits, "max_ltv")
    borrow_pct_upper = _required_limit(limits, "borrow_pct_upper")
    if borrow_pct_upper != ONE:
        raise ValueError("unsupported Part 52 borrow_pct_upper")
    if min_net_worth <= ZERO or terminal_net_worth <= ZERO or max_ltv <= ZERO:
        raise ValueError("unsupported nonpositive Part 52 limit")
    required_columns = ("cpi", "spx_tr", "bond_10y", "ffr", "spx")
    series: dict[str, list[Fraction]] = {column: [] for column in required_columns}
    for row in rows:
        for column in required_columns:
            if column not in row:
                raise ValueError(f"Part 52 input rows are missing {column!r}")
            value = _exact(row[column], column)
            if column == "cpi" and value <= ZERO:
                raise ValueError("Part 52 cpi must be positive")
            if column in ("spx_tr", "bond_10y", "spx") and value <= ZERO:
                raise ValueError(f"Part 52 {column} must be positive")
            series[column].append(value)
    cpi = series["cpi"]
    spx_tr = series["spx_tr"]
    bond_10y = series["bond_10y"]
    ffr = series["ffr"]
    alpha: list[Fraction] = []
    beta: list[Fraction] = []
    for t in range(1, observation_count):
        q = cpi[t] / cpi[t - 1]
        spx_ratio = spx_tr[t] / spx_tr[t - 1] / q
        bond_ratio = bond_10y[t] / bond_10y[t - 1] / q
        alpha_t = ONE + b7 * (spx_ratio - ONE) + b8 * (bond_ratio - ONE) - b9 / 12
        beta_t = (ONE + ffr[t - 1] / 12 + b20 / 12) / q
        if alpha_t <= ZERO or beta_t <= ZERO:
            raise ValueError("Part 52 market factor must be positive")
        alpha.append(alpha_t)
        beta.append(beta_t)
    growth: list[Fraction] = [ONE]
    for factor in alpha:
        growth.append(growth[-1] * factor)
    for t in range(months + 1):
        if b5 * growth[t] - min_net_worth <= ZERO:
            raise ValueError("nonpositive net-worth constraint denominator")
    if b5 * growth[months] - terminal_net_worth <= ZERO:
        raise ValueError("nonpositive terminal net-worth constraint denominator")
    delta = ZERO
    actions: list[str] = []
    for t in range(months):
        if t > 0:
            q = cpi[t] / cpi[t - 1]
            ratio = spx_tr[t] / spx_tr[t - 1] / q
            delta = min(ZERO, (ONE + delta) * ratio - ONE)
        if delta <= b23:
            actions.append("draw")
        elif delta >= b24:
            actions.append("repay")
        else:
            actions.append("inactive")
    return ExactInstance(
        b5=b5,
        k=b5 / 12,
        b22=b22,
        min_net_worth=min_net_worth,
        terminal_net_worth=terminal_net_worth,
        max_ltv=max_ltv,
        borrow_pct_upper=borrow_pct_upper,
        alpha=tuple(alpha),
        beta=tuple(beta),
        action=tuple(actions),
        growth=tuple(growth),
    )


def replay(instance: ExactInstance, b: Fraction) -> ReplayState:
    """Replay the normalized recurrence exactly at one borrow fraction ``b``."""
    k = instance.k
    D = ZERO
    R = ZERO
    D_list: list[Fraction] = []
    R_list: list[Fraction] = []
    D_after_list: list[Fraction] = []
    C_list: list[Fraction] = []
    for t in range(len(instance.action)):
        D_list.append(D)
        R_list.append(R)
        action = instance.action[t]
        if action == "draw":
            D_after = D + k * b
            C = k * (ONE - b)
        elif action == "inactive":
            D_after = D
            C = k
        else:
            if k < D:
                D_after = D - k
                C = 2 * k
            else:
                D_after = ZERO
                C = k + D
        D_after_list.append(D_after)
        C_list.append(C)
        R = instance.alpha[t] * (R + C)
        D = instance.beta[t] * D_after
    D_list.append(D)
    R_list.append(R)
    return ReplayState(
        b=b,
        D=tuple(D_list),
        R=tuple(R_list),
        D_after=tuple(D_after_list),
        C=tuple(C_list),
    )


def all_constraints(instance: ExactInstance) -> tuple[Constraint, ...]:
    """Return every normalized constraint identity in canonical order."""
    months = len(instance.action)
    items: list[Constraint] = [("net_worth", t) for t in range(months + 1)]
    items.append(("terminal_net_worth", months))
    items.extend(("ltv", t) for t in range(months))
    items.append(("terminal_ltv", months))
    return tuple(items)


def constraint_load(
    instance: ExactInstance,
    state: ReplayState,
    constraint: Constraint,
) -> Fraction:
    """Evaluate the exact normalized load ``A_i(b)/r_i`` on demand."""
    kind, t = constraint
    months = len(instance.action)
    if kind == "net_worth":
        if not 0 <= t <= months:
            raise ValueError("net-worth constraint index out of range")
        denominator = instance.b5 * instance.growth[t] - instance.min_net_worth
        return (state.R[t] + state.D[t]) / denominator
    if kind == "terminal_net_worth":
        if t != months:
            raise ValueError("terminal net-worth constraint index out of range")
        denominator = instance.b5 * instance.growth[months] - instance.terminal_net_worth
        return (state.R[months] + state.D[months]) / denominator
    if kind == "ltv":
        if not 0 <= t < months:
            raise ValueError("LTV constraint index out of range")
        numerator = state.R[t] + state.C[t] + state.D_after[t] / instance.max_ltv
        return numerator / (instance.b5 * instance.growth[t])
    if kind == "terminal_ltv":
        if t != months:
            raise ValueError("terminal LTV constraint index out of range")
        numerator = state.R[months] + state.D[months] / instance.max_ltv
        return numerator / (instance.b5 * instance.growth[months])
    raise ValueError("unknown Part 52 constraint kind")


def evaluate_exact(instance: ExactInstance, w: Fraction, b: Fraction) -> ExactEvaluation:
    """Evaluate the original unnormalized workbook recurrence exactly."""
    consumption = instance.b5 * w / 12
    portfolio = instance.b5
    debt = ZERO
    min_net_worth = portfolio - debt
    max_ltv = ZERO
    months = len(instance.action)
    for t in range(months):
        net_worth = portfolio - debt
        if net_worth < min_net_worth:
            min_net_worth = net_worth
        action = instance.action[t]
        loan_draw = ZERO
        if action == "draw":
            loan_draw = consumption * b
        elif action == "repay" and debt > ZERO:
            cap = consumption * instance.b22
            loan_draw = -(debt if debt < cap else cap)
        withdraw = consumption - loan_draw
        debt_after = debt + loan_draw
        portfolio_after = portfolio - withdraw
        ltv = debt_after / portfolio_after if portfolio_after > ZERO else FALLBACK_LTV
        if ltv > max_ltv:
            max_ltv = ltv
        portfolio = portfolio_after * instance.alpha[t]
        debt = debt_after * instance.beta[t]
    terminal_net_worth = portfolio - debt
    if terminal_net_worth < min_net_worth:
        min_net_worth = terminal_net_worth
    terminal_ltv = debt / portfolio if portfolio > ZERO else FALLBACK_LTV
    if terminal_ltv > max_ltv:
        max_ltv = terminal_ltv
    return ExactEvaluation(
        min_net_worth=min_net_worth,
        terminal_net_worth=terminal_net_worth,
        max_ltv=max_ltv,
    )


def is_feasible_exact(instance: ExactInstance, w: Fraction, b: Fraction) -> bool:
    """Exact feasibility of ``(w, b)`` in the closed workbook domain."""
    if w < ZERO or b < ZERO or b > instance.borrow_pct_upper:
        return False
    evaluation = evaluate_exact(instance, w, b)
    return (
        evaluation.min_net_worth >= instance.min_net_worth
        and evaluation.terminal_net_worth >= instance.terminal_net_worth
        and evaluation.max_ltv <= instance.max_ltv
    )


def breakpoints(instance: ExactInstance) -> tuple[Fraction, ...]:
    """Locate all exact repayment kinks on ``[0, 1]`` from affine D propagation."""
    k = instance.k
    pieces: list[tuple[Fraction, Fraction, Fraction, Fraction]] = [
        (ZERO, ONE, ZERO, ZERO)
    ]
    for t in range(len(instance.action)):
        action = instance.action[t]
        if action == "draw":
            pieces = [(lo, hi, c, s + k) for lo, hi, c, s in pieces]
        elif action == "repay":
            refined: list[tuple[Fraction, Fraction, Fraction, Fraction]] = []
            for lo, hi, c, s in pieces:
                low_gap = c + s * lo - k
                high_gap = c + s * hi - k
                if (low_gap > ZERO and high_gap < ZERO) or (
                    low_gap < ZERO and high_gap > ZERO
                ):
                    crossing = (k - c) / s
                    if not lo < crossing < hi:
                        raise ValueError("repayment crossing outside affine piece")
                    subpieces = [(lo, crossing), (crossing, hi)]
                else:
                    subpieces = [(lo, hi)]
                for sub_lo, sub_hi in subpieces:
                    sub_low = c + s * sub_lo - k
                    sub_high = c + s * sub_hi - k
                    if max(sub_low, sub_high) <= ZERO:
                        refined.append((sub_lo, sub_hi, ZERO, ZERO))
                    else:
                        refined.append((sub_lo, sub_hi, c - k, s))
            pieces = refined
        factor = instance.beta[t]
        pieces = [(lo, hi, c * factor, s * factor) for lo, hi, c, s in pieces]
    points = {lo for lo, _, _, _ in pieces} | {hi for _, hi, _, _ in pieces}
    ordered = sorted(points)
    if not ordered or ordered[0] != ZERO or ordered[-1] != ONE:
        raise ValueError("breakpoints do not cover the unit interval")
    return tuple(ordered)


def minimize_upper_envelope_float(
    lo_loads: Sequence[float],
    hi_loads: Sequence[float],
) -> EnvelopeProposal:
    """Float proposal for minimizing a max of affine loads on ``[0, 1]``.

    The envelope is convex piecewise linear.  Cutting-plane steps intersect a
    decreasing and an increasing active line until the active slopes straddle
    zero, or an endpoint derivative certifies an endpoint minimizer.
    """
    if not lo_loads or len(lo_loads) != len(hi_loads):
        raise ValueError("envelope endpoints must be nonempty and aligned")
    count = len(lo_loads)
    slopes = [hi_loads[i] - lo_loads[i] for i in range(count)]

    def active_at(x: float) -> tuple[float, tuple[int, ...]]:
        values = [lo_loads[i] + slopes[i] * x for i in range(count)]
        maximum = max(values)
        tolerance = 1e-12 * max(1.0, abs(maximum))
        active = tuple(i for i, value in enumerate(values) if value >= maximum - tolerance)
        return maximum, active

    value0, active0 = active_at(0.0)
    if max(slopes[i] for i in active0) >= 0.0:
        return EnvelopeProposal(x=0.0, value=value0, active=active0)
    value1, active1 = active_at(1.0)
    if min(slopes[i] for i in active1) <= 0.0:
        return EnvelopeProposal(x=1.0, value=value1, active=active1)
    decreasing = max(active0, key=lambda i: slopes[i])
    increasing = min(active1, key=lambda i: slopes[i])
    last_x = 0.0
    last_value = value0
    last_active = active0
    for _ in range(2 * count + 10):
        denominator = slopes[decreasing] - slopes[increasing]
        if denominator == 0.0:
            break
        x = (lo_loads[increasing] - lo_loads[decreasing]) / denominator
        if not 0.0 < x < 1.0:
            break
        value, active = active_at(x)
        last_x = x
        last_value = value
        last_active = active
        active_slopes = [slopes[i] for i in active]
        if min(active_slopes) <= 0.0 <= max(active_slopes):
            return EnvelopeProposal(x=x, value=value, active=active)
        if max(active_slopes) < 0.0:
            decreasing = max(active, key=lambda i: slopes[i])
        else:
            increasing = min(active, key=lambda i: slopes[i])
    return EnvelopeProposal(x=last_x, value=last_value, active=last_active)


@dataclass(frozen=True)
class _FloatContext:
    nw_den: tuple[float, ...]
    ltv_den: tuple[float, ...]
    terminal_nw_den: float
    terminal_ltv_den: float
    inv_ltv: float


def _float_context(instance: ExactInstance) -> _FloatContext:
    nw_den = tuple(
        float(instance.b5 * instance.growth[t] - instance.min_net_worth)
        for t in range(len(instance.growth))
    )
    ltv_den = tuple(float(instance.b5 * instance.growth[t]) for t in range(len(instance.growth)))
    months = len(instance.action)
    return _FloatContext(
        nw_den=nw_den,
        ltv_den=ltv_den,
        terminal_nw_den=float(instance.b5 * instance.growth[months] - instance.terminal_net_worth),
        terminal_ltv_den=float(instance.b5 * instance.growth[months]),
        inv_ltv=1.0 / float(instance.max_ltv),
    )


def _float_loads(
    context: _FloatContext,
    state: ReplayState,
    constraints: tuple[Constraint, ...],
) -> list[float]:
    D = tuple(float(value) for value in state.D)
    R = tuple(float(value) for value in state.R)
    D_after = tuple(float(value) for value in state.D_after)
    C = tuple(float(value) for value in state.C)
    loads: list[float] = []
    for kind, t in constraints:
        if kind == "net_worth":
            loads.append((R[t] + D[t]) / context.nw_den[t])
        elif kind == "terminal_net_worth":
            loads.append((R[t] + D[t]) / context.terminal_nw_den)
        elif kind == "ltv":
            loads.append((R[t] + C[t] + D_after[t] * context.inv_ltv) / context.ltv_den[t])
        else:
            loads.append((R[t] + D[t] * context.inv_ltv) / context.terminal_ltv_den)
    return loads


def _validate_constraint(instance: ExactInstance, constraint: Constraint) -> None:
    if not isinstance(constraint, tuple) or len(constraint) != 2:
        raise CertificateError("invalid witness constraint")
    kind, t = constraint
    months = len(instance.action)
    if not isinstance(kind, str) or not isinstance(t, int):
        raise CertificateError("invalid witness constraint")
    if kind == "net_worth" and 0 <= t <= months:
        return
    if kind == "terminal_net_worth" and t == months:
        return
    if kind == "ltv" and 0 <= t < months:
        return
    if kind == "terminal_ltv" and t == months:
        return
    raise CertificateError("invalid witness constraint")


def _check_cells(certificate: Certificate) -> None:
    cells = certificate.cells
    if not cells:
        raise CertificateError("certificate has no cells")
    if cells[0].lo != ZERO or cells[-1].hi != ONE:
        raise CertificateError("cells do not cover the closed unit interval")
    previous_hi: Fraction | None = None
    for cell in cells:
        if not cell.lo < cell.hi:
            raise CertificateError("cell does not have positive width")
        if previous_hi is not None and cell.lo != previous_hi:
            raise CertificateError("cells have a gap or overlap")
        previous_hi = cell.hi


def _affine_check(
    instance: ExactInstance,
    cell: Cell,
    state_lo: ReplayState,
    state_hi: ReplayState,
) -> None:
    k = instance.k
    for t, action in enumerate(instance.action):
        if action != "repay":
            continue
        low_gap = state_lo.D[t] - k
        high_gap = state_hi.D[t] - k
        if (low_gap > ZERO and high_gap < ZERO) or (low_gap < ZERO and high_gap > ZERO):
            raise CertificateError("cell is not affine at a repayment month")


def _load_at_interior_b(
    load_lo: Fraction,
    load_hi: Fraction,
    lo: Fraction,
    hi: Fraction,
    b: Fraction,
) -> Fraction:
    if b == lo:
        return load_lo
    if b == hi:
        return load_hi
    return load_lo + (load_hi - load_lo) * (b - lo) / (hi - lo)


def _negative_borrow_check(instance: ExactInstance, w: Fraction) -> None:
    k = instance.k
    d_const = ZERO
    d_slope = ZERO
    r_const = ZERO
    r_slope = ZERO
    for t, action in enumerate(instance.action):
        if action == "draw":
            d_after_const = d_const
            d_after_slope = d_slope + k
            c_const = k
            c_slope = -k
        else:
            d_after_const = d_const
            d_after_slope = d_slope
            c_const = k
            c_slope = ZERO
        r_const = instance.alpha[t] * (r_const + c_const)
        r_slope = instance.alpha[t] * (r_slope + c_slope)
        d_const = instance.beta[t] * d_after_const
        d_slope = instance.beta[t] * d_after_slope
    months = len(instance.action)
    denominator = instance.b5 * instance.growth[months] - instance.terminal_net_worth
    load_const = (r_const + d_const) / denominator
    load_slope = (r_slope + d_slope) / denominator
    threshold = ONE / w
    if not load_slope < ZERO:
        raise CertificateError("negative-borrow terminal load is not decreasing")
    if not load_const > threshold:
        raise CertificateError("negative-borrow terminal load at zero is not above threshold")


def _check_exact_types(certificate: Certificate) -> None:
    values: list[object] = [certificate.w, certificate.b]
    for cell in certificate.cells:
        values += [cell.lo, cell.hi, *(witness.multiplier for witness in cell.witnesses)]
    if not all(isinstance(value, Fraction) for value in values):
        raise CertificateError("certificate values must be exact fractions")


def verify_certificate(instance: ExactInstance, certificate: Certificate) -> None:
    """Verify an exact global optimality certificate, never calling the solver.

    Every state is replayed here; nothing computed by the solver is trusted.
    """
    _check_exact_types(certificate)
    if certificate.w <= ZERO:
        raise CertificateError("withdrawal rate must be positive")
    if not ZERO <= certificate.b <= ONE:
        raise CertificateError("optimal borrow fraction must lie in [0, 1]")
    _check_cells(certificate)
    if not is_feasible_exact(instance, certificate.w, certificate.b):
        raise CertificateError("claimed optimum violates an original workbook constraint")
    states: dict[Fraction, ReplayState] = {}

    def state_at(b: Fraction) -> ReplayState:
        state = states.get(b)
        if state is None:
            state = replay(instance, b)
            states[b] = state
        return state

    threshold = ONE / certificate.w
    for cell in certificate.cells:
        witnesses = cell.witnesses
        if len(witnesses) not in (1, 2):
            raise CertificateError("cell must have one or two witnesses")
        multiplier_sum = ZERO
        for witness in witnesses:
            _validate_constraint(instance, witness.constraint)
            if witness.multiplier <= ZERO:
                raise CertificateError("witness multiplier must be positive")
            multiplier_sum += witness.multiplier
        if multiplier_sum != ONE:
            raise CertificateError("witness multipliers must sum to one")
        state_lo = state_at(cell.lo)
        state_hi = state_at(cell.hi)
        _affine_check(instance, cell, state_lo, state_hi)
        loads_lo: list[Fraction] = []
        loads_hi: list[Fraction] = []
        for witness in witnesses:
            try:
                loads_lo.append(constraint_load(instance, state_lo, witness.constraint))
                loads_hi.append(constraint_load(instance, state_hi, witness.constraint))
            except ValueError as exc:
                raise CertificateError("invalid witness constraint") from exc
        combined_lo = sum(
            (witness.multiplier * load for witness, load in zip(witnesses, loads_lo, strict=True)),
            ZERO,
        )
        combined_hi = sum(
            (witness.multiplier * load for witness, load in zip(witnesses, loads_hi, strict=True)),
            ZERO,
        )
        if combined_lo < threshold or combined_hi < threshold:
            raise CertificateError("combined witness load is below threshold")
        contains_optimum = cell.lo <= certificate.b <= cell.hi
        if not contains_optimum:
            if not (combined_lo > threshold and combined_hi > threshold):
                raise CertificateError("non-optimal cell lacks strict endpoint bounds")
            continue
        at_optimum = [
            _load_at_interior_b(load_lo, load_hi, cell.lo, cell.hi, certificate.b)
            for load_lo, load_hi in zip(loads_lo, loads_hi, strict=True)
        ]
        if len(witnesses) == 2:
            if at_optimum[0] != threshold or at_optimum[1] != threshold:
                raise CertificateError("optimal cell witness loads do not meet threshold")
            delta0 = loads_hi[0] - loads_lo[0]
            delta1 = loads_hi[1] - loads_lo[1]
            if not (
                (delta0 > ZERO and delta1 < ZERO) or (delta0 < ZERO and delta1 > ZERO)
            ):
                raise CertificateError("optimal cell witness slopes are not opposite")
        else:
            if certificate.b != cell.lo and certificate.b != cell.hi:
                raise CertificateError("single witness requires optimum at endpoint")
            if at_optimum[0] != threshold:
                raise CertificateError("single witness load at optimum is not threshold")
            if certificate.b == cell.lo:
                if not loads_hi[0] > threshold:
                    raise CertificateError("single witness does not increase into cell")
            elif not loads_lo[0] > threshold:
                raise CertificateError("single witness does not increase into cell")
    _negative_borrow_check(instance, certificate.w)


def _zero_slope_weights(
    decreasing_delta: Fraction,
    increasing_delta: Fraction,
) -> tuple[Fraction, Fraction]:
    denominator = increasing_delta - decreasing_delta
    return increasing_delta / denominator, -decreasing_delta / denominator


def _select_single_witness(
    instance: ExactInstance,
    constraints: tuple[Constraint, ...],
    state_lo: ReplayState,
    state_hi: ReplayState,
    float_lo: list[float],
    float_hi: list[float],
    threshold: Fraction,
    float_threshold: float,
    load_cache: dict[tuple[Fraction, Constraint], Fraction],
) -> Witness | None:
    count = len(constraints)

    def cached_load(state: ReplayState, constraint: Constraint) -> Fraction:
        key = (state.b, constraint)
        if key not in load_cache:
            load_cache[key] = constraint_load(instance, state, constraint)
        return load_cache[key]

    order = sorted(
        range(count),
        key=lambda i: min(float_lo[i], float_hi[i]),
        reverse=True,
    )
    for i in order:
        if min(float_lo[i], float_hi[i]) < float_threshold - 1e-9 * max(1.0, abs(float_threshold)):
            break
        constraint = constraints[i]
        load_lo = cached_load(state_lo, constraint)
        load_hi = cached_load(state_hi, constraint)
        if load_lo > threshold and load_hi > threshold:
            return Witness(constraint=constraint, multiplier=ONE)
    return None


def _select_two_witnesses(
    instance: ExactInstance,
    constraints: tuple[Constraint, ...],
    state_lo: ReplayState,
    state_hi: ReplayState,
    float_lo: list[float],
    float_hi: list[float],
    proposal: EnvelopeProposal | None,
    threshold: Fraction,
    load_cache: dict[tuple[Fraction, Constraint], Fraction],
) -> tuple[Witness, Witness] | None:
    count = len(constraints)
    candidates: set[int] = set()
    if proposal is not None:
        candidates.update(proposal.active[:32])
    top_lo = sorted(range(count), key=lambda i: float_lo[i], reverse=True)[:8]
    top_hi = sorted(range(count), key=lambda i: float_hi[i], reverse=True)[:8]
    candidates.update(top_lo)
    candidates.update(top_hi)

    def cached_load(state: ReplayState, constraint: Constraint) -> Fraction:
        key = (state.b, constraint)
        if key not in load_cache:
            load_cache[key] = constraint_load(instance, state, constraint)
        return load_cache[key]

    entries: list[tuple[Constraint, Fraction, Fraction, Fraction]] = []
    for i in sorted(candidates):
        constraint = constraints[i]
        load_lo = cached_load(state_lo, constraint)
        load_hi = cached_load(state_hi, constraint)
        entries.append((constraint, load_lo, load_hi, load_hi - load_lo))
    for first in entries:
        if first[3] >= ZERO:
            continue
        for second in entries:
            if second[3] <= ZERO or second[0] == first[0]:
                continue
            weight_first, weight_second = _zero_slope_weights(first[3], second[3])
            combined = weight_first * first[1] + weight_second * second[1]
            if combined > threshold:
                return (
                    Witness(constraint=first[0], multiplier=weight_first),
                    Witness(constraint=second[0], multiplier=weight_second),
                )
    return None


def _build_non_optimal_cell(
    instance: ExactInstance,
    constraints: tuple[Constraint, ...],
    cell_lo: Fraction,
    cell_hi: Fraction,
    state_lo: ReplayState,
    state_hi: ReplayState,
    float_lo: list[float],
    float_hi: list[float],
    proposal: EnvelopeProposal,
    threshold: Fraction,
    load_cache: dict[tuple[Fraction, Constraint], Fraction],
) -> tuple[Witness, ...]:
    float_threshold = float(threshold)
    single = _select_single_witness(
        instance,
        constraints,
        state_lo,
        state_hi,
        float_lo,
        float_hi,
        threshold,
        float_threshold,
        load_cache,
    )
    if single is not None:
        return (single,)
    pair = _select_two_witnesses(
        instance,
        constraints,
        state_lo,
        state_hi,
        float_lo,
        float_hi,
        proposal,
        threshold,
        load_cache,
    )
    if pair is None:
        raise RuntimeError("could not build witnesses for a non-optimal cell")
    return pair


def solve(instance: ExactInstance) -> Certificate:
    """Solve exactly for the global maximum withdrawal rate and borrow fraction."""
    constraints = all_constraints(instance)
    points = breakpoints(instance)
    states: dict[Fraction, ReplayState] = {}
    context = _float_context(instance)
    float_by_point: list[list[float]] = []
    for point in points:
        state = replay(instance, point)
        states[point] = state
        float_by_point.append(_float_loads(context, state, constraints))
    proposals: list[EnvelopeProposal] = []
    for k in range(len(points) - 1):
        proposals.append(
            minimize_upper_envelope_float(float_by_point[k], float_by_point[k + 1])
        )
    best = min(range(len(proposals)), key=lambda k: proposals[k].value)
    best_lo = points[best]
    best_hi = points[best + 1]
    best_state_lo = states[best_lo]
    best_state_hi = states[best_hi]
    best_float_lo = float_by_point[best]
    best_float_hi = float_by_point[best + 1]
    best_proposal = proposals[best]
    load_cache: dict[tuple[Fraction, Constraint], Fraction] = {}

    def cached_load(state: ReplayState, constraint: Constraint) -> Fraction:
        key = (state.b, constraint)
        if key not in load_cache:
            load_cache[key] = constraint_load(instance, state, constraint)
        return load_cache[key]

    primary_witnesses: tuple[Witness, ...]
    active_constraints: list[Constraint] = []
    if best_proposal.x <= 0.0 or best_proposal.x >= 1.0:
        at_hi = best_proposal.x >= 1.0
        b_star = best_hi if at_hi else best_lo
        point_state = best_state_hi if at_hi else best_state_lo
        point_floats = best_float_hi if at_hi else best_float_lo
        max_float = max(point_floats)
        tolerance = 1e-12 * max(1.0, abs(max_float))
        near = [
            i
            for i, value in enumerate(point_floats)
            if value >= max_float - tolerance
        ]
        if not near:
            near = [max(range(len(point_floats)), key=lambda i: point_floats[i])]
        exact_values = {i: cached_load(point_state, constraints[i]) for i in near}
        best_index = max(exact_values, key=lambda i: exact_values[i])
        best_value = exact_values[best_index]
        if best_value <= ZERO:
            raise RuntimeError("nonpositive optimal envelope value")
        w_star = ONE / best_value
        threshold = best_value
        active_indices = [i for i, value in exact_values.items() if value == threshold]
        active_constraints = [constraints[i] for i in active_indices]
        primary_witnesses = ()
    else:
        slopes_float = [
            best_float_hi[i] - best_float_lo[i] for i in range(len(constraints))
        ]
        dec_candidates = [i for i in best_proposal.active if slopes_float[i] < 0.0]
        inc_candidates = [i for i in best_proposal.active if slopes_float[i] > 0.0]
        if not dec_candidates or not inc_candidates:
            raise RuntimeError("float envelope proposal lacks opposite active slopes")
        dec_candidates.sort(key=lambda i: slopes_float[i])
        inc_candidates.sort(key=lambda i: slopes_float[i], reverse=True)
        exact_dec: int | None = None
        exact_inc: int | None = None
        b_star_value: Fraction | None = None
        value_star: Fraction | None = None
        for dec_index in dec_candidates:
            dec_lo = cached_load(best_state_lo, constraints[dec_index])
            dec_hi = cached_load(best_state_hi, constraints[dec_index])
            dec_delta = dec_hi - dec_lo
            if dec_delta >= ZERO:
                continue
            for inc_index in inc_candidates:
                inc_lo = cached_load(best_state_lo, constraints[inc_index])
                inc_hi = cached_load(best_state_hi, constraints[inc_index])
                inc_delta = inc_hi - inc_lo
                if inc_delta <= ZERO:
                    continue
                t_star = (inc_lo - dec_lo) / (dec_delta - inc_delta)
                if not ZERO < t_star < ONE:
                    continue
                candidate_b = best_lo + (best_hi - best_lo) * t_star
                candidate_value = dec_lo + dec_delta * t_star
                if candidate_value <= ZERO:
                    continue
                if value_star is None or candidate_value > value_star:
                    b_star_value = candidate_b
                    value_star = candidate_value
                    exact_dec = dec_index
                    exact_inc = inc_index
        if (
            exact_dec is None
            or exact_inc is None
            or b_star_value is None
            or value_star is None
        ):
            raise RuntimeError("could not intersect the active exact lines")
        b_star = b_star_value
        w_star = ONE / value_star
        threshold = value_star
        dec_lo = cached_load(best_state_lo, constraints[exact_dec])
        dec_hi = cached_load(best_state_hi, constraints[exact_dec])
        inc_lo = cached_load(best_state_lo, constraints[exact_inc])
        inc_hi = cached_load(best_state_hi, constraints[exact_inc])
        weight_dec, weight_inc = _zero_slope_weights(dec_hi - dec_lo, inc_hi - inc_lo)
        primary_witnesses = (
            Witness(constraint=constraints[exact_dec], multiplier=weight_dec),
            Witness(constraint=constraints[exact_inc], multiplier=weight_inc),
        )
    if w_star <= ZERO:
        raise RuntimeError("optimal withdrawal rate must be positive")

    cells: list[Cell] = []
    for k in range(len(points) - 1):
        lo = points[k]
        hi = points[k + 1]
        state_lo = states[lo]
        state_hi = states[hi]
        float_lo = float_by_point[k]
        float_hi = float_by_point[k + 1]
        witnesses: tuple[Witness, ...]
        if lo <= b_star <= hi:
            if lo < b_star < hi:
                if k == best and len(primary_witnesses) == 2:
                    witnesses = primary_witnesses
                else:
                    raise RuntimeError("unexpected interior optimum cell")
            else:
                active_cell = active_constraints
                chosen_single: Witness | None = None
                other_state = state_hi if b_star == lo else state_lo
                for constraint in active_cell:
                    other_load = cached_load(other_state, constraint)
                    if other_load > threshold:
                        chosen_single = Witness(constraint=constraint, multiplier=ONE)
                        break
                if chosen_single is not None:
                    witnesses = (chosen_single,)
                else:
                    entries: list[tuple[Constraint, Fraction, Fraction, Fraction]] = []
                    for constraint in active_cell:
                        load_lo = cached_load(state_lo, constraint)
                        load_hi = cached_load(state_hi, constraint)
                        entries.append((constraint, load_lo, load_hi, load_hi - load_lo))
                    chosen_pair: tuple[Witness, Witness] | None = None
                    for first in entries:
                        if first[3] >= ZERO:
                            continue
                        for second in entries:
                            if second[3] <= ZERO or second[0] == first[0]:
                                continue
                            weight_first, weight_second = _zero_slope_weights(
                                first[3], second[3]
                            )
                            chosen_pair = (
                                Witness(constraint=first[0], multiplier=weight_first),
                                Witness(constraint=second[0], multiplier=weight_second),
                            )
                            break
                        if chosen_pair is not None:
                            break
                    if chosen_pair is None:
                        raise RuntimeError("could not build endpoint optimum witnesses")
                    witnesses = chosen_pair
        else:
            witnesses = _build_non_optimal_cell(
                instance,
                constraints,
                lo,
                hi,
                state_lo,
                state_hi,
                float_lo,
                float_hi,
                proposals[k],
                threshold,
                load_cache,
            )
        cells.append(Cell(lo=lo, hi=hi, witnesses=witnesses))
    certificate = Certificate(w=w_star, b=b_star, cells=tuple(cells))
    verify_certificate(instance, certificate)
    return certificate


__all__ = [
    "Certificate",
    "CertificateError",
    "Cell",
    "Constraint",
    "EnvelopeProposal",
    "ExactEvaluation",
    "ExactInstance",
    "ReplayState",
    "Witness",
    "all_constraints",
    "breakpoints",
    "constraint_load",
    "evaluate_exact",
    "is_feasible_exact",
    "load_instance",
    "minimize_upper_envelope_float",
    "replay",
    "solve",
    "verify_certificate",
]
