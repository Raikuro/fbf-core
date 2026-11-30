from dataclasses import dataclass
from decimal import Decimal, DecimalException, localcontext
from fractions import Fraction
from typing import Any, Protocol, TypeVar

T = TypeVar("T")

_DECIMAL_CHUNK = 10**9
_DECIMAL_CHUNK_DIGITS = 9
_LARGE_INTERVAL_RATIO = 1 << 20


def _integer_digits(value: int) -> tuple[int, ...]:
    if value == 0:
        return (0,)

    chunks: list[int] = []
    while value:
        value, chunk = divmod(value, _DECIMAL_CHUNK)
        chunks.append(chunk)

    digits: list[int] = []
    for index in range(len(chunks) - 1, -1, -1):
        chunk = chunks[index]
        block = [0] * _DECIMAL_CHUNK_DIGITS
        for position in range(_DECIMAL_CHUNK_DIGITS - 1, -1, -1):
            block[position] = chunk % 10
            chunk //= 10
        if index == len(chunks) - 1:
            first = 0
            while block[first] == 0:
                first += 1
            digits.extend(block[first:])
        else:
            digits.extend(block)
    return tuple(digits)


def _decimal_from_fraction(value: Fraction) -> Decimal:
    if value == 0:
        return Decimal(0)

    numerator = abs(value.numerator)
    denominator = value.denominator
    twos = 0
    fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        raise ArithmeticError(
            "Cannot represent a candidate with a non-terminating decimal expansion"
        )

    scale = max(twos, fives)
    numerator *= 2 ** (scale - twos) * 5 ** (scale - fives)
    sign = 1 if value < 0 else 0
    digits = _integer_digits(numerator)
    try:
        return Decimal((sign, digits, -scale))
    except (ValueError, OverflowError) as exc:
        raise ArithmeticError(
            "Cannot represent an exact candidate within the supported Decimal range"
        ) from exc


def _context_candidates(low: Decimal, high: Decimal) -> list[Decimal]:
    candidates: list[Decimal] = []
    if low < 0 < high:
        candidates.append(Decimal(0))

    with localcontext() as context:
        try:
            candidate = low.next_plus(context)
        except DecimalException:
            pass
        else:
            if candidate.is_finite() and low < candidate < high:
                candidates.append(candidate)

        try:
            candidate = high.next_minus(context)
        except DecimalException:
            pass
        else:
            if candidate.is_finite() and low < candidate < high:
                candidates.append(candidate)

    unique: list[Decimal] = []
    for candidate in candidates:
        if candidate not in unique:
            unique.append(candidate)
    return unique


def _context_midpoint_is_strict(low: Decimal, high: Decimal) -> bool:
    with localcontext():
        try:
            midpoint = (low + high) / 2
        except DecimalException:
            return False
    return midpoint.is_finite() and low < midpoint < high


def _interval_width(low: Decimal, high: Decimal) -> Fraction:
    return Fraction(high) - Fraction(low)


def _interval_exceeds_precision(
    low: Decimal, high: Decimal, required: Decimal
) -> bool:
    return _interval_width(low, high) > Fraction(required)


@dataclass(frozen=True)
class EvaluationOutcome:
    success: bool
    provenance: dict[str, Any]


@dataclass(frozen=True)
class OptimizerOutcome:
    candidate_value: Decimal | None
    provenance: dict[str, Any]
    diagnostic: str


class Evaluator(Protocol):
    def evaluate(self, candidate: Any) -> EvaluationOutcome:
        ...


class SWROptimizer:
    """
    Stateless analytical solver for finding safe withdrawal rates.
    """

    def optimize(
        self,
        evaluator: Evaluator,
        domain_min: Decimal,
        domain_max: Decimal,
        precision: Decimal = Decimal("0.0001")
    ) -> OptimizerOutcome:
        """
        Determines the maximum candidate value that satisfies the evaluator.
        """
        if domain_min > domain_max:
            raise ValueError(
                f"Invalid domain: domain_min ({domain_min}) > domain_max ({domain_max})"
            )
        if not precision.is_finite() or precision <= Decimal("0"):
            raise ValueError(
                f"Invalid precision: precision ({precision}) must be positive and finite"
            )

        upper_outcome = evaluator.evaluate(domain_max)
        if upper_outcome.success:
            return OptimizerOutcome(
                domain_max,
                upper_outcome.provenance,
                f"Successfully found SWR: {domain_max}",
            )

        lower_outcome = evaluator.evaluate(domain_min)
        if not lower_outcome.success:
            return OptimizerOutcome(
                None, {}, "No candidate satisfied success criteria."
            )

        low = domain_min
        high = domain_max
        best_candidate = domain_min
        best_provenance = lower_outcome.provenance

        if not _interval_exceeds_precision(low, high, precision):
            return OptimizerOutcome(
                best_candidate,
                best_provenance,
                f"Successfully found SWR: {best_candidate}",
            )

        width = _interval_width(low, high)
        required = Fraction(precision)
        if width > required * _LARGE_INTERVAL_RATIO:
            midpoint = (Fraction(low) + Fraction(high)) / 2
            candidate = _decimal_from_fraction(midpoint)
            outcome = evaluator.evaluate(candidate)
            if outcome.success:
                low = candidate
                best_candidate = candidate
                best_provenance = outcome.provenance
            else:
                high = candidate
            use_exponential = True
        else:
            use_exponential = not _context_midpoint_is_strict(low, high)

        if use_exponential:
            step = required
            while _interval_exceeds_precision(low, high, precision):
                candidate_value = Fraction(low) + step
                if candidate_value >= Fraction(high):
                    break
                candidate = _decimal_from_fraction(candidate_value)
                outcome = evaluator.evaluate(candidate)
                if not outcome.success:
                    high = candidate
                    break
                low = candidate
                best_candidate = candidate
                best_provenance = outcome.provenance
                step *= 2

        while _interval_exceeds_precision(low, high, precision):
            midpoint = (Fraction(low) + Fraction(high)) / 2
            candidate = _decimal_from_fraction(midpoint)
            if not low < candidate < high:
                raise ArithmeticError(
                    "Cannot represent an exact candidate within the requested precision"
                )
            outcome = evaluator.evaluate(candidate)
            if outcome.success:
                low = candidate
                best_candidate = candidate
                best_provenance = outcome.provenance
            else:
                high = candidate

        for candidate in sorted(_context_candidates(low, high), reverse=True):
            outcome = evaluator.evaluate(candidate)
            if outcome.success:
                best_candidate = candidate
                best_provenance = outcome.provenance
                break

        return OptimizerOutcome(
            best_candidate,
            best_provenance,
            f"Successfully found SWR: {best_candidate}",
        )


SWROptimizationResult = OptimizerOutcome
