"""Certified branch-and-bound optimizer for the Part 52 recovered workbook.

This module is test-only research support for Part 52 Phase D2.2. It uses the
outward-rounded Decimal intervals and active ``B25=3`` interval evaluator from
D2.1 to certify a global upper bound on the withdrawal-rate objective and a
verified feasible lower bound from scalar re-evaluation.

The search domain ``WR in [0, 0.06]`` and ``Borrow% in [0, 1]`` is an explicit
implementation assumption, not a workbook constraint. The modeled feasibility
constraints are ``min_net_worth >= limit``, ``terminal_net_worth >= limit``,
``max_ltv <= limit``, and ``borrow_pct <= limit``.

Certificate semantics
---------------------
* A box is pruned as infeasible only when an interval metric enclosure proves
  one feasibility constraint fails for every point in the box, using strict
  comparisons (for example ``min_net_worth.upper < limit``).
* A box is pruned as non-improving only when an existing verified incumbent
  has ``box.wr.upper <= incumbent.withdrawal_rate``.
* Interval uncertainty, LTV denominator intervals containing zero, and interval
  evaluation failures are never converted into infeasibility proofs. Uncertain
  boxes are subdivided; failed evaluations are retained with their withdrawal
  upper bound in the certificate.
* The global upper bound is the maximum withdrawal-rate upper bound over all
  unresolved boxes and the verified incumbent. The global lower bound is the
  maximum scalar-verified feasible withdrawal rate. The gap is ``upper - lower``.
* ``CERTIFIED_GAP`` requires a verified incumbent and ``upper - lower <=
  tolerance``. ``CERTIFIED_UPPER_ONLY`` reports a sound upper bound without a
  verified incumbent. ``UNRESOLVED`` reports an incumbent whose gap could not be
  closed within budget. ``UNSUPPORTED`` reports an unsupported specification or
  model request.

No time budget is implemented so results remain deterministic for deterministic
node, interval-evaluation, and scalar-evaluation budgets. A certificate covers
only the active ``B25=3`` model and the configured search domain, and relies on
the D2.1 exact-real interval guarantee rather than containment of the scalar
evaluator's precision-28 rounded monthly-rate result over the full domain.
"""

from __future__ import annotations

import heapq
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from fractions import Fraction
from typing import Any, cast

from tests.support.ern import (
    part52_workbook_formula as formula,
    part52_workbook_interval_evaluator as interval_evaluator,
)
from tests.support.ern.part52_workbook_interval import DecimalInterval
from tests.support.ern.part52_workbook_interval_evaluator import UnsupportedPart52BranchError

IntervalEvaluatorCallback = Callable[[DecimalInterval, DecimalInterval], Any]
ScalarEvaluatorCallback = Callable[[Decimal, Decimal], Any]

DEFAULT_WITHDRAWAL_RATE_LOWER = Decimal("0")
DEFAULT_WITHDRAWAL_RATE_UPPER = Decimal("0.06")
DEFAULT_BORROW_PCT_LOWER = Decimal("0")
DEFAULT_BORROW_PCT_UPPER = Decimal("1")
DEFAULT_TOLERANCE = Decimal("1e-3")
DEFAULT_MAX_NODES = 256
DEFAULT_MAX_INTERVAL_EVALUATIONS = 256
DEFAULT_MAX_SCALAR_EVALUATIONS = 1024
DEFAULT_INITIAL_WITHDRAWAL_RATE_STEPS = 8
DEFAULT_INITIAL_BORROW_PCT_STEPS = 8

_ZERO = Decimal("0")
_TWO = Decimal("2")


class CertifiedResultStatus(StrEnum):
    """Explicit certificate statuses returned by the branch-and-bound search."""

    CERTIFIED_GAP = "CERTIFIED_GAP"
    CERTIFIED_UPPER_ONLY = "CERTIFIED_UPPER_ONLY"
    UNRESOLVED = "UNRESOLVED"
    UNSUPPORTED = "UNSUPPORTED"


@dataclass(frozen=True, slots=True)
class Part52CertifiedOptimizerConfig:
    """Deterministic domain, tolerance, and budget configuration."""

    withdrawal_rate_lower: Decimal = DEFAULT_WITHDRAWAL_RATE_LOWER
    withdrawal_rate_upper: Decimal = DEFAULT_WITHDRAWAL_RATE_UPPER
    borrow_pct_lower: Decimal = DEFAULT_BORROW_PCT_LOWER
    borrow_pct_upper: Decimal = DEFAULT_BORROW_PCT_UPPER
    tolerance: Decimal = DEFAULT_TOLERANCE
    max_nodes: int = DEFAULT_MAX_NODES
    max_interval_evaluations: int = DEFAULT_MAX_INTERVAL_EVALUATIONS
    max_scalar_evaluations: int = DEFAULT_MAX_SCALAR_EVALUATIONS
    initial_withdrawal_rate_steps: int = DEFAULT_INITIAL_WITHDRAWAL_RATE_STEPS
    initial_borrow_pct_steps: int = DEFAULT_INITIAL_BORROW_PCT_STEPS

    def __post_init__(self) -> None:
        values = (
            self.withdrawal_rate_lower,
            self.withdrawal_rate_upper,
            self.borrow_pct_lower,
            self.borrow_pct_upper,
            self.tolerance,
        )
        if not all(value.is_finite() for value in values):
            raise ValueError("Part 52 certified optimizer numeric configuration must be finite")
        if self.withdrawal_rate_lower < _ZERO:
            raise ValueError("withdrawal_rate_lower must be non-negative")
        if self.withdrawal_rate_upper > DEFAULT_WITHDRAWAL_RATE_UPPER:
            raise ValueError("withdrawal_rate_upper must not exceed 0.06")
        if self.withdrawal_rate_lower >= self.withdrawal_rate_upper:
            raise ValueError("withdrawal_rate_lower must be less than withdrawal_rate_upper")
        if self.borrow_pct_lower < _ZERO:
            raise ValueError("borrow_pct_lower must be non-negative")
        if self.borrow_pct_upper > DEFAULT_BORROW_PCT_UPPER:
            raise ValueError("borrow_pct_upper must not exceed 1")
        if self.borrow_pct_lower >= self.borrow_pct_upper:
            raise ValueError("borrow_pct_lower must be less than borrow_pct_upper")
        if self.tolerance <= _ZERO:
            raise ValueError("tolerance must be positive")
        if self.max_nodes <= 0:
            raise ValueError("max_nodes must be positive")
        if self.max_interval_evaluations <= 0:
            raise ValueError("max_interval_evaluations must be positive")
        if self.max_scalar_evaluations <= 0:
            raise ValueError("max_scalar_evaluations must be positive")
        if self.initial_withdrawal_rate_steps <= 0:
            raise ValueError("initial_withdrawal_rate_steps must be positive")
        if self.initial_borrow_pct_steps <= 0:
            raise ValueError("initial_borrow_pct_steps must be positive")


DEFAULT_CONFIG = Part52CertifiedOptimizerConfig()


@dataclass(frozen=True, slots=True)
class CertifiedIncumbent:
    """Scalar-verified feasible point and its workbook metrics."""

    withdrawal_rate: Decimal
    borrow_pct: Decimal
    monthly_consumption: Decimal
    min_net_worth: Decimal
    terminal_net_worth: Decimal
    max_ltv: Decimal


@dataclass(frozen=True, slots=True)
class CertifiedBranchAndBoundResult:
    """Result and certificate information from one bounded search."""

    status: CertifiedResultStatus
    incumbent: CertifiedIncumbent | None
    global_lower_bound: Decimal | None
    global_upper_bound: Decimal | None
    optimality_gap: Decimal | None
    tolerance: Decimal
    processed_boxes: int
    pruned_boxes: int
    infeasible_pruned_boxes: int
    non_improving_pruned_boxes: int
    unresolved_boxes: int
    failed_evaluations: int
    interval_evaluations: int
    scalar_evaluations: int
    termination_reason: str
    active_branch: str
    specification_identity: str
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    unresolved_details: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Limits:
    min_net_worth: Decimal
    terminal_net_worth: Decimal
    max_ltv: Decimal
    borrow_pct_upper: Decimal


@dataclass(frozen=True, slots=True)
class _Box:
    wr_lower: Decimal
    wr_upper: Decimal
    borrow_lower: Decimal
    borrow_upper: Decimal

    def __post_init__(self) -> None:
        if self.wr_lower > self.wr_upper or self.borrow_lower > self.borrow_upper:
            raise ValueError("internal branch-and-bound box has reversed bounds")


@dataclass(frozen=True, slots=True)
class _IntervalObservation:
    min_net_worth: DecimalInterval
    terminal_net_worth: DecimalInterval
    max_ltv: DecimalInterval | None
    unresolved_reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _ScalarObservation:
    withdrawal_rate: Decimal
    borrow_pct: Decimal
    monthly_consumption: Decimal
    min_net_worth: Decimal
    terminal_net_worth: Decimal
    max_ltv: Decimal


@dataclass(frozen=True, slots=True)
class _IntervalAttempt:
    observation: _IntervalObservation | None
    unsupported: bool
    reason: str


@dataclass(slots=True)
class _SearchState:
    processed_boxes: int = 0
    pruned_boxes: int = 0
    infeasible_pruned_boxes: int = 0
    non_improving_pruned_boxes: int = 0
    failed_evaluations: int = 0
    interval_evaluations: int = 0
    scalar_evaluations: int = 0
    serial: int = 0


def _as_decimal(value: object) -> Decimal:
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"invalid Decimal value: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"Decimal value must be finite: {value!r}")
    return result


def _load_limits(spec: dict[str, Any]) -> _Limits:
    limits = spec.get("limits")
    if not isinstance(limits, dict):
        raise ValueError("Part 52 specification is missing the limits object")

    def read(name: str) -> Decimal:
        if name not in limits:
            raise ValueError(f"Part 52 limits are missing required entry {name!r}")
        entry = limits[name]
        if isinstance(entry, dict):
            if "value" not in entry:
                raise ValueError(f"Part 52 limit {name!r} is missing its value")
            raw = entry["value"]
        else:
            raw = entry
        return _as_decimal(raw)

    return _Limits(
        min_net_worth=read("min_net_worth"),
        terminal_net_worth=read("terminal_net_worth"),
        max_ltv=read("max_ltv"),
        borrow_pct_upper=read("borrow_pct_upper"),
    )


def _validate_active_branch(spec: dict[str, Any]) -> None:
    inputs = spec.get("workbook_inputs")
    if not isinstance(inputs, dict):
        raise ValueError("Part 52 specification is missing workbook_inputs")
    if "B25" not in inputs:
        raise ValueError("Part 52 workbook inputs are missing B25")
    b25 = _as_decimal(inputs["B25"])
    if b25 != b25.to_integral_value():
        raise ValueError(f"Part 52 B25 must be an integer, got {b25}")
    if int(b25) != 3:
        raise UnsupportedPart52BranchError(
            f"Part 52 certified optimizer supports only active B25=3; B25={int(b25)} is unsupported"
        )


def _specification_identity(spec: dict[str, Any]) -> str:
    workbook = spec.get("workbook")
    sha = None
    if isinstance(workbook, dict):
        sha = workbook.get("expected_sha256") or workbook.get("sha256")
    schema = spec.get("schema_version")
    pieces: list[str] = []
    if schema is not None:
        pieces.append(f"schema_version={schema}")
    if isinstance(sha, str) and sha:
        pieces.append(f"workbook_sha256={sha}")
    return "; ".join(pieces) if pieces else "provided Part 52 specification"


def _valid_interval(value: object) -> DecimalInterval:
    if not isinstance(value, DecimalInterval):
        raise ValueError("interval metric is not a DecimalInterval")
    return value


def _extract_interval_observation(raw: object) -> _IntervalObservation:
    item = cast(Any, raw)
    try:
        min_net_worth = _valid_interval(item.min_net_worth)
        terminal_net_worth = _valid_interval(item.terminal_net_worth)
        max_ltv_raw = item.max_ltv
        max_ltv = None if max_ltv_raw is None else _valid_interval(max_ltv_raw)
        try:
            reasons_raw = item.unresolved_reasons
        except AttributeError:
            reasons_raw = ()
        if reasons_raw is None:
            reasons_raw = ()
        if not isinstance(reasons_raw, (tuple, list)):
            raise ValueError("unresolved_reasons is not a sequence")
        reasons = tuple(str(reason) for reason in reasons_raw)
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"malformed interval evaluation result: {exc}") from exc
    return _IntervalObservation(
        min_net_worth=min_net_worth,
        terminal_net_worth=terminal_net_worth,
        max_ltv=max_ltv,
        unresolved_reasons=reasons,
    )


def _extract_scalar_observation(raw: object, wr: Decimal, bp: Decimal) -> _ScalarObservation | None:
    item = cast(Any, raw)
    try:
        min_net_worth = _as_decimal(item.min_net_worth)
        terminal_net_worth = _as_decimal(item.final_net_worth)
        max_ltv = _as_decimal(item.max_ltv)
        monthly_consumption = _as_decimal(item.monthly_consumption)
        observed_borrow = _as_decimal(item.borrow_pct)
    except (AttributeError, TypeError, ValueError):
        return None
    return _ScalarObservation(
        withdrawal_rate=wr,
        borrow_pct=observed_borrow,
        monthly_consumption=monthly_consumption,
        min_net_worth=min_net_worth,
        terminal_net_worth=terminal_net_worth,
        max_ltv=max_ltv,
    )


def _scalar_is_feasible(observation: _ScalarObservation, limits: _Limits) -> bool:
    return (
        observation.min_net_worth >= limits.min_net_worth
        and observation.terminal_net_worth >= limits.terminal_net_worth
        and observation.max_ltv <= limits.max_ltv
        and observation.borrow_pct <= limits.borrow_pct_upper
    )


def _initial_grid_values(lower: Decimal, upper: Decimal, steps: int) -> tuple[Decimal, ...]:
    span = upper - lower
    values: list[Decimal] = []
    for index in range(steps + 1):
        if index == 0:
            value = lower
        elif index == steps:
            value = upper
        else:
            value = lower + span * Decimal(index) / Decimal(steps)
        values.append(value)
    return tuple(values)


def _initial_grid_candidates(
    config: Part52CertifiedOptimizerConfig,
) -> tuple[tuple[Decimal, Decimal], ...]:
    withdrawal_rates = _initial_grid_values(
        config.withdrawal_rate_lower,
        config.withdrawal_rate_upper,
        config.initial_withdrawal_rate_steps,
    )
    borrow_pcts = _initial_grid_values(
        config.borrow_pct_lower,
        config.borrow_pct_upper,
        config.initial_borrow_pct_steps,
    )
    candidates: list[tuple[Decimal, Decimal]] = []
    for withdrawal_rate in reversed(withdrawal_rates):
        center = borrow_pcts[len(borrow_pcts) // 2]
        ordered_borrows = (center,) + tuple(
            value for value in reversed(borrow_pcts) if value != center
        )
        for borrow_pct in ordered_borrows:
            candidates.append((withdrawal_rate, borrow_pct))
    return tuple(candidates)


def _exact_midpoint(lower: Decimal, upper: Decimal) -> Decimal:
    if lower == upper:
        return lower
    value = (Fraction(lower) + Fraction(upper)) / 2
    numerator = value.numerator
    denominator = value.denominator
    remaining = denominator
    twos = 0
    while remaining % 2 == 0:
        remaining //= 2
        twos += 1
    fives = 0
    while remaining % 5 == 0:
        remaining //= 5
        fives += 1
    if remaining != 1:
        raise RuntimeError("exact midpoint denominator is not decimal-terminating")
    places = max(twos, fives)
    scale = 10**places
    scaled = numerator * (scale // denominator)
    sign = 0 if scaled >= 0 else 1
    digits = tuple(int(character) for character in str(abs(scaled)))
    return Decimal((sign, digits, -places))


def _split_box(
    box: _Box,
    domain_wr_span: Fraction,
    domain_borrow_span: Fraction,
) -> tuple[_Box, ...]:
    wr_width = Fraction(box.wr_upper) - Fraction(box.wr_lower)
    borrow_width = Fraction(box.borrow_upper) - Fraction(box.borrow_lower)
    if wr_width == 0 and borrow_width == 0:
        return ()
    if borrow_width == 0 or (
        wr_width > 0 and wr_width / domain_wr_span >= borrow_width / domain_borrow_span
    ):
        midpoint = _exact_midpoint(box.wr_lower, box.wr_upper)
        return (
            _Box(box.wr_lower, midpoint, box.borrow_lower, box.borrow_upper),
            _Box(midpoint, box.wr_upper, box.borrow_lower, box.borrow_upper),
        )
    midpoint = _exact_midpoint(box.borrow_lower, box.borrow_upper)
    return (
        _Box(box.wr_lower, box.wr_upper, box.borrow_lower, midpoint),
        _Box(box.wr_lower, box.wr_upper, midpoint, box.borrow_upper),
    )


def _box_probe_points(
    box: _Box,
    incumbent_wr: Decimal | None,
) -> tuple[tuple[Decimal, Decimal], ...]:
    borrow_mid = _exact_midpoint(box.borrow_lower, box.borrow_upper)
    wr_mid = _exact_midpoint(box.wr_lower, box.wr_upper)
    points: list[tuple[Decimal, Decimal]] = []
    if incumbent_wr is None or box.wr_upper > incumbent_wr:
        points.append((box.wr_upper, borrow_mid))
        if incumbent_wr is None:
            points.append((box.wr_upper, box.borrow_lower))
            points.append((box.wr_upper, box.borrow_upper))
            points.append((wr_mid, borrow_mid))
    if incumbent_wr is None or wr_mid > incumbent_wr:
        candidate = (wr_mid, borrow_mid)
        if candidate not in points:
            points.append(candidate)
    return tuple(points)


def _infeasibility_prune_reason(
    box: _Box,
    observation: _IntervalObservation,
    limits: _Limits,
) -> str | None:
    if box.borrow_lower > limits.borrow_pct_upper:
        return "borrow_pct lower bound exceeds limit"
    if observation.min_net_worth.upper < limits.min_net_worth:
        return "min_net_worth upper bound below limit"
    if observation.terminal_net_worth.upper < limits.terminal_net_worth:
        return "terminal_net_worth upper bound below limit"
    if (
        observation.max_ltv is not None
        and not observation.unresolved_reasons
        and observation.max_ltv.lower > limits.max_ltv
    ):
        return "max_ltv lower bound above limit"
    return None


def _box_unresolved_reasons(box: _Box, observation: _IntervalObservation) -> tuple[str, ...]:
    reasons: list[str] = list(observation.unresolved_reasons)
    if observation.max_ltv is None:
        reasons.append(
            "max_ltv interval unresolved (denominator contains zero or no finite enclosure)"
        )
    prefix = (
        f"WR [{box.wr_lower}, {box.wr_upper}] Borrow ["
        f"{box.borrow_lower}, {box.borrow_upper}]"
    )
    return tuple(f"{prefix}: {reason}" for reason in reasons)


class Part52CertifiedBranchAndBoundOptimizer:
    """Bounded test-only certified branch-and-bound over the active B25=3 model."""

    def __init__(
        self,
        spec: dict[str, Any],
        rows: tuple[dict[str, str], ...],
        config: Part52CertifiedOptimizerConfig = DEFAULT_CONFIG,
        *,
        initial_candidates: Iterable[tuple[Decimal, Decimal]] = (),
        interval_evaluator_callback: IntervalEvaluatorCallback | None = None,
        scalar_evaluator_callback: ScalarEvaluatorCallback | None = None,
    ) -> None:
        self._spec = spec
        self._rows = rows
        self._config = config
        self._initial_candidates = tuple(initial_candidates)
        self._interval_evaluator_callback = interval_evaluator_callback
        self._scalar_evaluator_callback = scalar_evaluator_callback

    def _interval_evaluate(
        self,
        withdrawal_rate: DecimalInterval,
        borrow_pct: DecimalInterval,
    ) -> Any:
        if self._interval_evaluator_callback is not None:
            return self._interval_evaluator_callback(withdrawal_rate, borrow_pct)
        return interval_evaluator.evaluate_part52_workbook_interval(
            self._spec,
            self._rows,
            withdrawal_rate=withdrawal_rate,
            borrow_pct=borrow_pct,
        )

    def _scalar_evaluate(self, withdrawal_rate: Decimal, borrow_pct: Decimal) -> Any:
        if self._scalar_evaluator_callback is not None:
            return self._scalar_evaluator_callback(withdrawal_rate, borrow_pct)
        return formula.evaluate_part52_workbook(
            self._spec,
            self._rows,
            withdrawal_rate=withdrawal_rate,
            borrow_pct=borrow_pct,
        )

    def certify(self) -> CertifiedBranchAndBoundResult:
        config = self._config
        state = _SearchState()
        try:
            limits = _load_limits(self._spec)
            _validate_active_branch(self._spec)
            specification_identity = _specification_identity(self._spec)
        except UnsupportedPart52BranchError as exc:
            return self._result(
                status=CertifiedResultStatus.UNSUPPORTED,
                incumbent=None,
                global_upper=config.withdrawal_rate_upper,
                state=state,
                termination_reason=str(exc),
                specification_identity=_specification_identity(self._spec),
                unresolved_boxes=1,
                unresolved_details=(str(exc),),
            )
        except (TypeError, ValueError) as exc:
            return self._result(
                status=CertifiedResultStatus.UNSUPPORTED,
                incumbent=None,
                global_upper=config.withdrawal_rate_upper,
                state=state,
                termination_reason=f"specification could not be certified: {exc}",
                specification_identity=_specification_identity(self._spec),
                unresolved_boxes=1,
                unresolved_details=(f"specification error: {exc}",),
            )

        scalar_cache: dict[tuple[Decimal, Decimal], _ScalarObservation | None] = {}
        scalar_budget_exhausted = False

        def in_domain(wr: Decimal, bp: Decimal) -> bool:
            return (
                config.withdrawal_rate_lower <= wr <= config.withdrawal_rate_upper
                and config.borrow_pct_lower <= bp <= config.borrow_pct_upper
            )

        def consider_candidate(
            wr: Decimal,
            bp: Decimal,
            incumbent: CertifiedIncumbent | None,
        ) -> CertifiedIncumbent | None:
            nonlocal scalar_budget_exhausted
            if not in_domain(wr, bp):
                return incumbent
            if incumbent is not None and wr <= incumbent.withdrawal_rate:
                return incumbent
            if state.scalar_evaluations >= config.max_scalar_evaluations:
                scalar_budget_exhausted = True
                return incumbent
            key = (wr, bp)
            if key in scalar_cache:
                observation = scalar_cache[key]
            else:
                if bp > limits.borrow_pct_upper:
                    return incumbent
                state.scalar_evaluations += 1
                try:
                    raw = self._scalar_evaluate(wr, bp)
                except Exception:
                    observation = None
                else:
                    observation = _extract_scalar_observation(raw, wr, bp)
                scalar_cache[key] = observation
            if observation is None or not _scalar_is_feasible(observation, limits):
                return incumbent
            candidate = CertifiedIncumbent(
                withdrawal_rate=wr,
                borrow_pct=bp,
                monthly_consumption=observation.monthly_consumption,
                min_net_worth=observation.min_net_worth,
                terminal_net_worth=observation.terminal_net_worth,
                max_ltv=observation.max_ltv,
            )
            if incumbent is None or (wr, bp) > (incumbent.withdrawal_rate, incumbent.borrow_pct):
                return candidate
            return incumbent

        incumbent: CertifiedIncumbent | None = None
        supplied_candidates = self._initial_candidates or _initial_grid_candidates(config)
        for wr, bp in supplied_candidates:
            if scalar_budget_exhausted:
                break
            incumbent = consider_candidate(wr, bp, incumbent)

        domain_wr_span = Fraction(config.withdrawal_rate_upper) - Fraction(
            config.withdrawal_rate_lower
        )
        domain_borrow_span = Fraction(config.borrow_pct_upper) - Fraction(
            config.borrow_pct_lower
        )

        root = _Box(
            config.withdrawal_rate_lower,
            config.withdrawal_rate_upper,
            config.borrow_pct_lower,
            config.borrow_pct_upper,
        )
        heap: list[tuple[Decimal, Decimal, int, _Box]] = []
        failed_boxes: list[_Box] = []
        retained_unresolved: list[_Box] = []
        unresolved_details: list[str] = []
        unsupported_reason: str | None = None

        def push_box(box: _Box) -> None:
            state.serial += 1
            key = (
                box.wr_upper.copy_negate(),
                box.borrow_upper.copy_negate(),
                state.serial,
                box,
            )
            heapq.heappush(heap, key)

        def prune_nonimproving_open() -> None:
            nonlocal heap
            if incumbent is None:
                return
            remaining: list[tuple[Decimal, Decimal, int, _Box]] = []
            for entry in heap:
                box = entry[3]
                if box.wr_upper <= incumbent.withdrawal_rate:
                    state.pruned_boxes += 1
                    state.non_improving_pruned_boxes += 1
                else:
                    remaining.append(entry)
            if len(remaining) != len(heap):
                heapq.heapify(remaining)
                heap = remaining

        push_box(root)
        termination_reason = "search completed"

        while heap:
            prune_nonimproving_open()
            unresolved_upper_candidates = [entry[3].wr_upper for entry in heap]
            unresolved_upper_candidates.extend(box.wr_upper for box in failed_boxes)
            unresolved_upper_candidates.extend(box.wr_upper for box in retained_unresolved)
            if incumbent is not None:
                unresolved_upper_candidates.append(incumbent.withdrawal_rate)
            if incumbent is not None and unresolved_upper_candidates:
                current_upper = max(unresolved_upper_candidates)
                if current_upper - incumbent.withdrawal_rate <= config.tolerance:
                    termination_reason = "verified optimality gap within requested tolerance"
                    break
            if (
                state.processed_boxes >= config.max_nodes
                or state.interval_evaluations >= config.max_interval_evaluations
            ):
                termination_reason = "deterministic node or interval-evaluation budget exhausted"
                break

            entry = heapq.heappop(heap)
            box = entry[3]
            state.processed_boxes += 1

            if incumbent is not None and box.wr_upper <= incumbent.withdrawal_rate:
                state.pruned_boxes += 1
                state.non_improving_pruned_boxes += 1
                continue

            interval_withdrawal = DecimalInterval(box.wr_lower, box.wr_upper)
            interval_borrow = DecimalInterval(box.borrow_lower, box.borrow_upper)
            state.interval_evaluations += 1
            try:
                raw_interval = self._interval_evaluate(interval_withdrawal, interval_borrow)
            except UnsupportedPart52BranchError as exc:
                state.failed_evaluations += 1
                failed_boxes.append(box)
                unsupported_reason = str(exc)
                unresolved_details.append(
                    f"unsupported interval evaluation for WR [{box.wr_lower}, {box.wr_upper}] "
                    f"Borrow [{box.borrow_lower}, {box.borrow_upper}]: {exc}"
                )
                break
            except ValueError as exc:
                state.failed_evaluations += 1
                failed_boxes.append(box)
                unsupported_reason = f"interval evaluation rejected inputs: {exc}"
                unresolved_details.append(
                    f"unsupported interval evaluation for WR [{box.wr_lower}, {box.wr_upper}] "
                    f"Borrow [{box.borrow_lower}, {box.borrow_upper}]: {exc}"
                )
                break
            except Exception as exc:
                state.failed_evaluations += 1
                failed_boxes.append(box)
                unresolved_details.append(
                    f"interval evaluation failed for WR [{box.wr_lower}, {box.wr_upper}] "
                    f"Borrow [{box.borrow_lower}, {box.borrow_upper}]: "
                    f"{type(exc).__name__}: {exc}"
                )
                continue

            try:
                observation = _extract_interval_observation(raw_interval)
            except ValueError as exc:
                state.failed_evaluations += 1
                failed_boxes.append(box)
                unresolved_details.append(
                    f"invalid interval enclosure for WR [{box.wr_lower}, {box.wr_upper}] "
                    f"Borrow [{box.borrow_lower}, {box.borrow_upper}]: {exc}"
                )
                continue

            prune_reason = _infeasibility_prune_reason(box, observation, limits)
            if prune_reason is not None:
                state.pruned_boxes += 1
                state.infeasible_pruned_boxes += 1
                continue

            for wr, bp in _box_probe_points(box, incumbent.withdrawal_rate if incumbent else None):
                incumbent = consider_candidate(wr, bp, incumbent)

            if incumbent is not None and box.wr_upper <= incumbent.withdrawal_rate:
                state.pruned_boxes += 1
                state.non_improving_pruned_boxes += 1
                continue

            unresolved = _box_unresolved_reasons(box, observation)
            children = _split_box(box, domain_wr_span, domain_borrow_span)
            if not children:
                retained_unresolved.append(box)
                details = unresolved or (
                    f"degenerate box WR [{box.wr_lower}, {box.wr_upper}] "
                    f"Borrow [{box.borrow_lower}, {box.borrow_upper}] remained unresolved",
                )
                unresolved_details.extend(details)
                continue
            for child in children:
                push_box(child)

        prune_nonimproving_open()
        unresolved_upper_candidates = [entry[3].wr_upper for entry in heap]
        unresolved_upper_candidates.extend(box.wr_upper for box in failed_boxes)
        unresolved_upper_candidates.extend(box.wr_upper for box in retained_unresolved)
        if incumbent is not None:
            unresolved_upper_candidates.append(incumbent.withdrawal_rate)
        global_upper: Decimal | None = (
            max(unresolved_upper_candidates)
            if unresolved_upper_candidates
            else config.withdrawal_rate_upper
        )
        unresolved_boxes = len(heap) + len(failed_boxes) + len(retained_unresolved)
        if incumbent is None and heap:
            unresolved_details.append(
                f"{len(heap)} unresolved open boxes remain after termination: {termination_reason}"
            )

        if unsupported_reason is not None:
            status = CertifiedResultStatus.UNSUPPORTED
            termination_reason = unsupported_reason
        elif incumbent is not None:
            if (
                global_upper is not None
                and global_upper - incumbent.withdrawal_rate <= config.tolerance
            ):
                status = CertifiedResultStatus.CERTIFIED_GAP
            else:
                status = CertifiedResultStatus.UNRESOLVED
        else:
            status = CertifiedResultStatus.CERTIFIED_UPPER_ONLY

        return self._result(
            status=status,
            incumbent=incumbent,
            global_upper=global_upper,
            state=state,
            termination_reason=termination_reason,
            specification_identity=specification_identity,
            unresolved_boxes=unresolved_boxes,
            unresolved_details=tuple(unresolved_details),
        )

    def _result(
        self,
        *,
        status: CertifiedResultStatus,
        incumbent: CertifiedIncumbent | None,
        global_upper: Decimal | None,
        state: _SearchState,
        termination_reason: str,
        specification_identity: str,
        unresolved_boxes: int,
        unresolved_details: tuple[str, ...],
    ) -> CertifiedBranchAndBoundResult:
        config = self._config
        global_lower = incumbent.withdrawal_rate if incumbent is not None else None
        gap = (
            global_upper - incumbent.withdrawal_rate
            if incumbent is not None and global_upper is not None
            else None
        )
        assumptions = (
            (
                "The search domain WR in [0, 0.06] and Borrow% in [0, 1] is an "
                "implementation assumption, not a workbook constraint."
            ),
            "Only the active B25=3 recovered workbook model is certified.",
            (
                "Feasibility requires min_net_worth >= limit, terminal_net_worth >= "
                "limit, max_ltv <= limit, and borrow_pct <= limit."
            ),
            (
                "A lower bound is established only by scalar re-evaluation verifying "
                "every feasibility constraint."
            ),
            (
                "Each box upper WR bound accounts for every unresolved, uncertain, "
                "failed, or budget-retained box."
            ),
        )
        limitations = (
            (
                "Interval enclosures rely on D2.1 outward-rounded Decimal arithmetic "
                "and its exact-real 1/12-root guarantee."
            ),
            (
                "Branch over-approximation, LTV denominator intervals crossing zero, "
                "and evaluation failures can keep boxes unresolved and widen the gap."
            ),
            (
                "The certificate covers only the implemented B25=3 model and the "
                "configured search domain."
            ),
            (
                "No time budget is implemented; termination uses deterministic node, "
                "interval-evaluation, and scalar-evaluation budgets."
            ),
            (
                "Global optimality is not claimed beyond the reported certificate "
                "and its requested tolerance."
            ),
        )
        return CertifiedBranchAndBoundResult(
            status=status,
            incumbent=incumbent,
            global_lower_bound=global_lower,
            global_upper_bound=global_upper,
            optimality_gap=gap,
            tolerance=config.tolerance,
            processed_boxes=state.processed_boxes,
            pruned_boxes=state.pruned_boxes,
            infeasible_pruned_boxes=state.infeasible_pruned_boxes,
            non_improving_pruned_boxes=state.non_improving_pruned_boxes,
            unresolved_boxes=unresolved_boxes,
            failed_evaluations=state.failed_evaluations,
            interval_evaluations=state.interval_evaluations,
            scalar_evaluations=state.scalar_evaluations,
            termination_reason=termination_reason,
            active_branch="B25=3",
            specification_identity=specification_identity,
            assumptions=assumptions,
            limitations=limitations,
            unresolved_details=unresolved_details,
        )


def certify_part52_workbook(
    spec: dict[str, Any],
    rows: tuple[dict[str, str], ...],
    config: Part52CertifiedOptimizerConfig = DEFAULT_CONFIG,
    *,
    initial_candidates: Iterable[tuple[Decimal, Decimal]] = (),
    interval_evaluator_callback: IntervalEvaluatorCallback | None = None,
    scalar_evaluator_callback: ScalarEvaluatorCallback | None = None,
) -> CertifiedBranchAndBoundResult:
    """Run one deterministic certified branch-and-bound search."""
    optimizer = Part52CertifiedBranchAndBoundOptimizer(
        spec,
        rows,
        config,
        initial_candidates=initial_candidates,
        interval_evaluator_callback=interval_evaluator_callback,
        scalar_evaluator_callback=scalar_evaluator_callback,
    )
    return optimizer.certify()


__all__ = [
    "DEFAULT_BORROW_PCT_LOWER",
    "DEFAULT_BORROW_PCT_UPPER",
    "DEFAULT_CONFIG",
    "DEFAULT_INITIAL_BORROW_PCT_STEPS",
    "DEFAULT_INITIAL_WITHDRAWAL_RATE_STEPS",
    "DEFAULT_MAX_INTERVAL_EVALUATIONS",
    "DEFAULT_MAX_NODES",
    "DEFAULT_MAX_SCALAR_EVALUATIONS",
    "DEFAULT_TOLERANCE",
    "DEFAULT_WITHDRAWAL_RATE_LOWER",
    "DEFAULT_WITHDRAWAL_RATE_UPPER",
    "CertifiedBranchAndBoundResult",
    "CertifiedIncumbent",
    "CertifiedResultStatus",
    "IntervalEvaluatorCallback",
    "Part52CertifiedBranchAndBoundOptimizer",
    "Part52CertifiedOptimizerConfig",
    "ScalarEvaluatorCallback",
    "certify_part52_workbook",
]
