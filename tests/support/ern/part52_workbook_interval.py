"""Outward-rounded Decimal intervals for the Part 52 workbook certificate.

This module is test-only research support for the Part 52 Phase D2 certified
interval model. It does not import production Part 52 code.

Arithmetic model
----------------
Every endpoint is a finite :class:`decimal.Decimal`. Interval operations use
fixed-precision :class:`decimal.Context` objects with directed rounding:
lower endpoints are rounded toward negative infinity (``ROUND_FLOOR``) and
upper endpoints toward positive infinity (``ROUND_CEILING``). Each operation
therefore returns an interval that contains the exact real result for every
real value in its input intervals.

The arithmetic precision is ``INTERVAL_PRECISION`` significant digits. Lower
precision would merely produce wider intervals; it would not weaken
soundness. Values are not converted through binary floating point.

Twelfth-root enclosures
-----------------------
Monthly rates are ``(1 + annual_rate) ** (1/12) - 1``. The root is isolated
with exact rational bisection on the decimal growth factor, then converted to
Decimal outward at the interval precision. The resulting interval contains the
exact real twelfth root of the specified Decimal growth factor. The API
guarantees only this exact-real enclosure; it does not guarantee containment of
the precision-28 Decimal point evaluator's rounded monthly-rate result over the
full accepted input domain.

``ROOT_TOLERANCE`` is an absolute width on the exact rational bisection
bracket, not a relative tolerance and not guaranteed padding around the scalar
point result. The supported domain is bounded by ``ROOT_MAX_ITERATIONS``: a
positive growth factor can be enclosed only when
``max(1, target) <= ROOT_TOLERANCE * 2 ** (ROOT_MAX_ITERATIONS - 1)``. Larger
growth factors raise ``RuntimeError`` instead of returning an enclosure.
:func:`monthly_rate_interval` additionally supports the exact boundary
``annual_rate == -1`` by returning ``[-1, -1]``; growth factors below zero are
rejected.

Division by an interval containing zero is not assigned a finite result.
Instead, the operation raises :class:`IntervalDivisionByZeroError`. Callers
that can encounter an unresolved denominator (for example the workbook LTV
fallback boundary) must report the result as unresolved rather than invent a
finite enclosure.

Precision limitation
--------------------
The interval endpoints are finite Decimal approximations. Outward rounding
guarantees containment of the exact real-arithmetic result at the modeled
decimal inputs, not that the interval endpoints are exact real numbers or
that the interval width is infinitesimal.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal
from fractions import Fraction
from functools import lru_cache

INTERVAL_PRECISION = 28
ROOT_TOLERANCE = Decimal("1e-24")
ROOT_MAX_ITERATIONS = 256

_FLOOR_CONTEXT = Context(prec=INTERVAL_PRECISION, rounding=ROUND_FLOOR)
_CEIL_CONTEXT = Context(prec=INTERVAL_PRECISION, rounding=ROUND_CEILING)

_ZERO = Decimal("0")
_ONE = Decimal("1")
_NEG_ONE = Decimal("-1")
_TWELVE = Decimal("12")
_ROOT_TOLERANCE_FRACTION = Fraction(*ROOT_TOLERANCE.as_integer_ratio())


class IntervalDivisionByZeroError(ZeroDivisionError):
    """Raised when an interval denominator contains zero."""


def _finite_decimal(value: Decimal, name: str) -> Decimal:
    if not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal, got {value!r}")
    return value


def _fraction_to_decimal(value: Fraction, *, lower: bool) -> Decimal:
    context = _FLOOR_CONTEXT if lower else _CEIL_CONTEXT
    return context.divide(Decimal(value.numerator), Decimal(value.denominator))


def _fraction_from_decimal(value: Decimal) -> Fraction:
    numerator, denominator = value.as_integer_ratio()
    return Fraction(numerator, denominator)


def _nonnegative_power_bound(
    value: Decimal,
    exponent: int,
    context: Context,
) -> Decimal:
    """Return a directed power bound for a non-negative Decimal."""
    result = _ONE
    base = value
    remaining = exponent
    while remaining:
        if remaining & 1:
            result = context.multiply(result, base)
        remaining >>= 1
        if remaining:
            base = context.multiply(base, base)
    return result


def _nonnegative_power_interval(
    lower: Decimal,
    upper: Decimal,
    exponent: int,
) -> DecimalInterval:
    return DecimalInterval(
        _nonnegative_power_bound(lower, exponent, _FLOOR_CONTEXT),
        _nonnegative_power_bound(upper, exponent, _CEIL_CONTEXT),
    )


def _same_sign_power(interval: DecimalInterval, exponent: int) -> DecimalInterval:
    """Raise a same-sign interval to a positive integer power.

    Negation uses :meth:`Decimal.copy_negate`, which is exact and does not
    consult the process-global Decimal context.
    """
    if interval.lower >= _ZERO:
        return _nonnegative_power_interval(interval.lower, interval.upper, exponent)

    absolute = _nonnegative_power_interval(
        interval.upper.copy_negate(),
        interval.lower.copy_negate(),
        exponent,
    )
    if exponent % 2 == 0:
        return absolute
    return DecimalInterval(
        absolute.upper.copy_negate(),
        absolute.lower.copy_negate(),
    )


def _twelfth_root_bounds(value: Decimal) -> tuple[Decimal, Decimal]:
    """Enclose ``value ** (1/12)`` using exact rational bisection.

    The returned Decimal endpoints are outward conversions of an exact rational
    bracket whose endpoints satisfy ``lower ** 12 <= target <= upper ** 12``.
    The bracket is refined until its absolute width is at most
    :data:`ROOT_TOLERANCE`, within :data:`ROOT_MAX_ITERATIONS` bisections.
    Inputs whose initial bracket cannot be reduced within that limit raise
    :class:`RuntimeError`.
    """
    _finite_decimal(value, "twelfth-root value")
    target = _fraction_from_decimal(value)
    if target <= 0:
        raise ValueError("twelfth-root value must be positive")
    if target == 1:
        return _ONE, _ONE

    lower = Fraction(0)
    upper = max(Fraction(1), target)
    for _ in range(ROOT_MAX_ITERATIONS):
        if upper - lower <= _ROOT_TOLERANCE_FRACTION:
            break
        midpoint = (lower + upper) / 2
        if midpoint**12 <= target:
            lower = midpoint
        else:
            upper = midpoint
    else:
        raise RuntimeError("twelfth-root bisection failed to converge")

    return (
        _fraction_to_decimal(lower, lower=True),
        _fraction_to_decimal(upper, lower=False),
    )


@lru_cache(maxsize=256)
def twelfth_root_interval(value: DecimalInterval) -> DecimalInterval:
    """Return a sound enclosure of ``x ** (1/12)`` for positive ``x``.

    The enclosure is with respect to exact real arithmetic. It does not
    guarantee containment of a separately rounded Decimal point result.
    """
    if value.lower <= _ZERO:
        raise ValueError("twelfth-root interval must be strictly positive")
    lower, _ = _twelfth_root_bounds(value.lower)
    _, upper = _twelfth_root_bounds(value.upper)
    return DecimalInterval(lower, upper)


@lru_cache(maxsize=256)
def monthly_rate_interval(annual_rate: Decimal) -> DecimalInterval:
    """Enclose ``(1 + annual_rate) ** (1/12) - 1`` for a Decimal annual rate.

    The guarantee is containment of the exact real monthly rate for
    ``annual_rate >= -1``. The boundary ``annual_rate == -1`` returns the exact
    degenerate interval ``[-1, -1]``. Containment of the precision-28 scalar
    evaluator's rounded value is not guaranteed over the full domain.
    """
    _finite_decimal(annual_rate, "annual_rate")
    if annual_rate == _NEG_ONE:
        return DecimalInterval.point(_NEG_ONE)
    growth = DecimalInterval.point(_ONE) + DecimalInterval.point(annual_rate)
    if growth.lower <= _ZERO:
        raise ValueError("annual_rate must be at least -1")
    root = twelfth_root_interval(growth)
    return root - DecimalInterval.point(_ONE)


@dataclass(frozen=True, slots=True)
class DecimalInterval:
    """A closed finite Decimal interval ``[lower, upper]``."""

    lower: Decimal
    upper: Decimal

    def __post_init__(self) -> None:
        _finite_decimal(self.lower, "interval lower endpoint")
        _finite_decimal(self.upper, "interval upper endpoint")
        if self.lower > self.upper:
            raise ValueError(
                f"interval lower endpoint {self.lower} exceeds upper endpoint {self.upper}"
            )

    @classmethod
    def point(cls, value: Decimal) -> DecimalInterval:
        """Create the degenerate interval ``[value, value]``."""
        return cls(value, value)

    @property
    def width(self) -> Decimal:
        """Return an upper bound on the interval width."""
        return _CEIL_CONTEXT.subtract(self.upper, self.lower)

    def contains(self, value: Decimal) -> bool:
        """Return whether ``value`` lies inside this interval."""
        return self.lower <= value <= self.upper

    def hull(self, other: DecimalInterval) -> DecimalInterval:
        """Return the smallest represented interval containing both intervals."""
        return DecimalInterval(
            min(self.lower, other.lower),
            max(self.upper, other.upper),
        )

    def __add__(self, other: DecimalInterval) -> DecimalInterval:
        return DecimalInterval(
            _FLOOR_CONTEXT.add(self.lower, other.lower),
            _CEIL_CONTEXT.add(self.upper, other.upper),
        )

    def __sub__(self, other: DecimalInterval) -> DecimalInterval:
        return DecimalInterval(
            _FLOOR_CONTEXT.subtract(self.lower, other.upper),
            _CEIL_CONTEXT.subtract(self.upper, other.lower),
        )

    def __mul__(self, other: DecimalInterval) -> DecimalInterval:
        lower_candidates = tuple(
            _FLOOR_CONTEXT.multiply(left, right)
            for left in (self.lower, self.upper)
            for right in (other.lower, other.upper)
        )
        upper_candidates = tuple(
            _CEIL_CONTEXT.multiply(left, right)
            for left in (self.lower, self.upper)
            for right in (other.lower, other.upper)
        )
        return DecimalInterval(min(lower_candidates), max(upper_candidates))

    def __truediv__(self, other: DecimalInterval) -> DecimalInterval:
        if other.lower <= _ZERO <= other.upper:
            raise IntervalDivisionByZeroError(
                "interval denominator contains zero: "
                f"[{other.lower}, {other.upper}]"
            )
        lower_candidates = tuple(
            _FLOOR_CONTEXT.divide(left, right)
            for left in (self.lower, self.upper)
            for right in (other.lower, other.upper)
        )
        upper_candidates = tuple(
            _CEIL_CONTEXT.divide(left, right)
            for left in (self.lower, self.upper)
            for right in (other.lower, other.upper)
        )
        return DecimalInterval(min(lower_candidates), max(upper_candidates))

    def min(self, other: DecimalInterval) -> DecimalInterval:
        """Return an interval enclosure of ``min(x, y)``."""
        return DecimalInterval(
            min(self.lower, other.lower),
            min(self.upper, other.upper),
        )

    def max(self, other: DecimalInterval) -> DecimalInterval:
        """Return an interval enclosure of ``max(x, y)``."""
        return DecimalInterval(
            max(self.lower, other.lower),
            max(self.upper, other.upper),
        )

    def pow_int(self, exponent: int) -> DecimalInterval:
        """Return an interval enclosure of an integer power."""
        if not isinstance(exponent, int):
            raise TypeError("DecimalInterval supports integer powers only")
        if exponent == 0:
            return DecimalInterval.point(_ONE)
        if exponent < 0:
            if self.lower <= _ZERO <= self.upper:
                raise IntervalDivisionByZeroError(
                    "negative power base interval contains zero: "
                    f"[{self.lower}, {self.upper}]"
                )
            return DecimalInterval.point(_ONE) / self.pow_int(-exponent)

        if self.lower >= _ZERO or self.upper <= _ZERO:
            return _same_sign_power(self, exponent)

        parts: list[DecimalInterval] = []
        if self.lower < _ZERO:
            negative = DecimalInterval(self.lower, _ZERO)
            parts.append(_same_sign_power(negative, exponent))
        if self.upper > _ZERO:
            positive = DecimalInterval(_ZERO, self.upper)
            parts.append(_same_sign_power(positive, exponent))
        result = parts[0]
        for part in parts[1:]:
            result = result.hull(part)
        return result

    def __pow__(self, exponent: int) -> DecimalInterval:
        return self.pow_int(exponent)


__all__ = [
    "INTERVAL_PRECISION",
    "ROOT_TOLERANCE",
    "DecimalInterval",
    "IntervalDivisionByZeroError",
    "monthly_rate_interval",
    "twelfth_root_interval",
]
