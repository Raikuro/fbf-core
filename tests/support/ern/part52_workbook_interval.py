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
Monthly rates are ``(1 + annual_rate) ** (1/12) - 1``. For a positive finite
Decimal value ``v = c * 10**e`` with integer coefficient ``c`` and integer
exponent ``e``, the exact twelfth root is bounded by decimal-scaled integers.
Let ``a`` be the nearest grid integer below the root and let
``scale_exp = floor(log10(root)) - (ROOT_PRECISION_DIGITS - 1)``. The exact
integer search maintains the invariant

    a**12 * multiplier <= rhs < (a + 1)**12 * multiplier,

where ``multiplier`` and ``rhs`` are non-negative integers derived from
``c * 10**e * 10**(-12 * scale_exp)`` without constructing a power of ten
larger than the scaled significand. The endpoints
``a * 10**scale_exp`` and ``(a + 1) * 10**scale_exp`` are converted to
Decimal exactly by coefficient/exponent tuple construction, so the conversion
cannot round either endpoint across the exact real root. The resulting interval
has precision-controlled relative width at the configured significant-digit
scale for all supported finite magnitudes, not a fixed absolute-width or
fixed-iteration domain.

The API guarantees only this exact-real enclosure; it does not guarantee
containment of the precision-28 Decimal point evaluator's rounded monthly-rate
result over the full accepted input domain. :func:`monthly_rate_interval`
additionally supports the exact boundary ``annual_rate == -1`` by returning
``[-1, -1]``; annual rates below ``-1`` are unsupported.

Failure distinction
-------------------
* :class:`UnsupportedIntervalInputError` (a ``ValueError``) marks mathematical
  inputs outside the real domain, such as non-positive root values or annual
  rates below ``-1``.
* :class:`IntervalPrecisionExhaustionError` marks configured resource or
  precision limits that prevent constructing a certified finite enclosure,
  including the explicit input-digit and precision budgets checked here.
* :class:`IntervalContainmentError` marks a failure of an exact containment
  invariant (for example a corrupted scaled-integer bracket or conversion that
  does not equal the required scaled endpoint). It is never silently relaxed
  into an enclosure.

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
that the interval width is infinitesimal. Inputs whose coefficient has more
than ``ROOT_MAX_INPUT_DIGITS`` digits are rejected as a resource limit rather
than materialized without bound.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import (
    ROUND_CEILING,
    ROUND_FLOOR,
    Context,
    Decimal,
    DecimalException,
)
from fractions import Fraction
from functools import lru_cache
from typing import Protocol, cast

INTERVAL_PRECISION = 28
ROOT_PRECISION_DIGITS = INTERVAL_PRECISION
ROOT_MAX_PRECISION_DIGITS = 512
ROOT_MAX_INPUT_DIGITS = 10_000

_FLOOR_CONTEXT = Context(prec=INTERVAL_PRECISION, rounding=ROUND_FLOOR)
_CEIL_CONTEXT = Context(prec=INTERVAL_PRECISION, rounding=ROUND_CEILING)

_ZERO = Decimal("0")
_ONE = Decimal("1")
_NEG_ONE = Decimal("-1")
_TWELVE = Decimal("12")
_TWELVE_INT = 12


class UnsupportedIntervalInputError(ValueError):
    """Raised when a mathematical input is outside the supported real domain."""


class IntervalRootError(RuntimeError):
    """Base error for interval root-enclosure failures."""


class IntervalPrecisionExhaustionError(IntervalRootError):
    """Raised when resource or precision limits prevent a certified enclosure."""


class _CacheInfoView(Protocol):
    hits: int
    misses: int
    maxsize: int | None
    currsize: int


class _TwelfthRootIntervalFunction(Protocol):
    def __call__(self, value: DecimalInterval) -> DecimalInterval: ...

    def cache_clear(self) -> None: ...

    def cache_info(self) -> _CacheInfoView: ...


class _MonthlyRateIntervalFunction(Protocol):
    def __call__(
        self,
        annual_rate: Decimal | DecimalInterval,
    ) -> DecimalInterval: ...

    def cache_clear(self) -> None: ...

    def cache_info(self) -> _CacheInfoView: ...


class IntervalContainmentError(IntervalRootError):
    """Raised when an exact containment invariant is violated."""


class IntervalDivisionByZeroError(ZeroDivisionError):
    """Raised when an interval denominator contains zero."""


def _finite_decimal(value: Decimal, name: str) -> Decimal:
    if not value.is_finite():
        raise UnsupportedIntervalInputError(
            f"{name} must be a finite Decimal, got {value!r}"
        )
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


def _check_decimal_resource(value: Decimal, name: str) -> int:
    digits = value.as_tuple().digits
    if len(digits) > ROOT_MAX_INPUT_DIGITS:
        raise IntervalPrecisionExhaustionError(
            f"{name} coefficient has {len(digits)} digits, exceeding the resource limit "
            f"of {ROOT_MAX_INPUT_DIGITS}"
        )
    return len(digits)


def _decimal_coefficient(value: Decimal) -> tuple[int, int, int]:
    sign, digits, exponent = value.as_tuple()
    if sign != 0 or not isinstance(exponent, int):
        raise IntervalContainmentError(
            f"positive finite Decimal has invalid tuple sign/exponent: {value!r}"
        )
    coefficient = 0
    for digit in digits:
        coefficient = coefficient * 10 + digit
    return coefficient, exponent, len(digits)


def _scaled_power_le(base: int, multiplier: int, rhs: int) -> bool:
    power = int(pow(base, _TWELVE_INT))
    return power * multiplier <= rhs


def _scaled_integer_decimal(integer: int, exponent: int) -> Decimal:
    if integer < 0:
        raise IntervalContainmentError(
            f"scaled root integer must be non-negative, got {integer}"
        )
    digits = tuple(int(character) for character in str(integer))
    try:
        return Decimal((0, digits, exponent))
    except (DecimalException, ValueError, OverflowError, MemoryError) as exc:
        raise IntervalPrecisionExhaustionError(
            f"could not represent scaled root integer {integer} with exponent {exponent}"
        ) from exc


def _normalized_scaled_integer(integer: int, exponent: int) -> tuple[int, int]:
    if integer <= 0:
        raise IntervalContainmentError(
            f"scaled endpoint integer must be positive, got {integer}"
        )
    while integer % 10 == 0:
        integer //= 10
        exponent += 1
    return integer, exponent


def _normalized_decimal_components(value: Decimal) -> tuple[int, int]:
    sign, digits, exponent = value.as_tuple()
    if sign != 0 or not isinstance(exponent, int):
        raise IntervalContainmentError(
            f"root endpoint must be a positive finite Decimal, got {value!r}"
        )
    coefficient = 0
    for digit in digits:
        coefficient = coefficient * 10 + digit
    if coefficient <= 0:
        raise IntervalContainmentError(
            f"root endpoint must be strictly positive, got {value!r}"
        )
    return _normalized_scaled_integer(coefficient, exponent)


def _twelfth_root_bounds(value: Decimal) -> tuple[Decimal, Decimal]:
    """Enclose ``value ** (1/12)`` with scaled exact integer bounds.

    The integer invariant is ``lo**12 * multiplier <= rhs < hi**12 *
    multiplier`` for a ``lo``/``hi`` pair that differs by one. The search is
    independent of the input magnitude; its iteration count depends only on
    the configured endpoint precision.
    """
    _finite_decimal(value, "twelfth-root value")
    if value <= _ZERO:
        raise UnsupportedIntervalInputError("twelfth-root value must be positive")
    if value == _ONE:
        return _ONE, _ONE

    precision_digits = ROOT_PRECISION_DIGITS
    if not isinstance(precision_digits, int) or precision_digits <= 0:
        raise IntervalPrecisionExhaustionError(
            f"root precision digits must be a positive integer, got {precision_digits!r}"
        )
    if precision_digits > ROOT_MAX_PRECISION_DIGITS:
        raise IntervalPrecisionExhaustionError(
            f"root precision {precision_digits} exceeds resource limit "
            f"{ROOT_MAX_PRECISION_DIGITS}"
        )

    digit_count = _check_decimal_resource(value, "twelfth-root value")
    coefficient, exponent, _ = _decimal_coefficient(value)
    adjusted = digit_count - 1 + exponent
    root_exponent = adjusted // _TWELVE_INT
    scale_exponent = root_exponent - (precision_digits - 1)
    delta = exponent - _TWELVE_INT * scale_exponent
    if delta >= 0:
        multiplier = 1
        rhs = coefficient * (10**delta)
    else:
        multiplier = 10 ** (-delta)
        rhs = coefficient

    low = 10 ** (precision_digits - 1)
    high = 10**precision_digits
    if not _scaled_power_le(low, multiplier, rhs):
        raise IntervalContainmentError(
            "initial lower scaled root bound does not satisfy the exact power invariant"
        )
    if _scaled_power_le(high, multiplier, rhs):
        raise IntervalContainmentError(
            "initial upper scaled root bound does not satisfy the exact power invariant"
        )
    while high - low > 1:
        midpoint = (low + high) // 2
        if _scaled_power_le(midpoint, multiplier, rhs):
            low = midpoint
        else:
            high = midpoint

    if not _scaled_power_le(low, multiplier, rhs):
        raise IntervalContainmentError(
            "lower scaled root bound does not satisfy the exact power invariant"
        )
    if _scaled_power_le(high, multiplier, rhs):
        raise IntervalContainmentError(
            "upper scaled root bound does not satisfy the exact power invariant"
        )

    lower = _scaled_integer_decimal(low, scale_exponent)
    upper = _scaled_integer_decimal(high, scale_exponent)
    if not lower.is_finite() or not upper.is_finite() or lower > upper:
        raise IntervalContainmentError(
            f"scaled root conversion produced invalid endpoints: [{lower}, {upper}]"
        )
    try:
        lower_components = _normalized_decimal_components(lower)
        upper_components = _normalized_decimal_components(upper)
    except IntervalContainmentError:
        raise
    expected_lower = _normalized_scaled_integer(low, scale_exponent)
    expected_upper = _normalized_scaled_integer(high, scale_exponent)
    if lower_components != expected_lower or upper_components != expected_upper:
        raise IntervalContainmentError(
            "scaled root Decimal conversion does not match the exact integer bounds"
        )
    return lower, upper


def _validate_twelfth_root_interval_input(value: DecimalInterval) -> None:
    if value.lower <= _ZERO:
        raise UnsupportedIntervalInputError(
            "twelfth-root interval must be strictly positive"
        )
    _check_decimal_resource(value.lower, "twelfth-root value")
    _check_decimal_resource(value.upper, "twelfth-root value")


@lru_cache(maxsize=256)
def _twelfth_root_interval_cached(value: DecimalInterval) -> DecimalInterval:
    if value.lower <= _ZERO:
        raise UnsupportedIntervalInputError(
            "twelfth-root interval must be strictly positive"
        )
    if value.lower == value.upper:
        lower, upper = _twelfth_root_bounds(value.lower)
    else:
        lower, _ = _twelfth_root_bounds(value.lower)
        _, upper = _twelfth_root_bounds(value.upper)
    if lower > upper:
        raise IntervalContainmentError(
            f"twelfth-root enclosure is reversed: [{lower}, {upper}]"
        )
    return DecimalInterval(lower, upper)


def _twelfth_root_interval(value: DecimalInterval) -> DecimalInterval:
    """Return a sound enclosure of ``x ** (1/12)`` for positive ``x``.

    The enclosure is with respect to exact real arithmetic. It does not
    guarantee containment of a separately rounded Decimal point result.
    """
    _validate_twelfth_root_interval_input(value)
    return _twelfth_root_interval_cached(value)


_twelfth_root_interval.__name__ = "twelfth_root_interval"
_twelfth_root_interval.__qualname__ = "twelfth_root_interval"
_twelfth_root_interval.__dict__.update(
    cache_clear=_twelfth_root_interval_cached.cache_clear,
    cache_info=_twelfth_root_interval_cached.cache_info,
)
twelfth_root_interval: _TwelfthRootIntervalFunction = cast(
    _TwelfthRootIntervalFunction,
    _twelfth_root_interval,
)


def _monthly_rate_interval_from_growth(growth: DecimalInterval) -> DecimalInterval:
    if growth.lower <= _ZERO:
        raise IntervalPrecisionExhaustionError(
            "annual growth interval has no positive lower bound after precision rounding"
        )
    root = twelfth_root_interval(growth)
    try:
        return root - DecimalInterval.point(_ONE)
    except DecimalException as exc:
        raise IntervalPrecisionExhaustionError(
            "monthly-rate endpoint conversion exceeded Decimal precision or range"
        ) from exc


def _monthly_rate_interval_for_decimal(annual_rate: Decimal) -> DecimalInterval:
    _finite_decimal(annual_rate, "annual_rate")
    _check_decimal_resource(annual_rate, "annual_rate")
    if annual_rate < _NEG_ONE:
        raise UnsupportedIntervalInputError("annual_rate must be at least -1")
    if annual_rate == _NEG_ONE:
        return DecimalInterval.point(_NEG_ONE)
    growth = DecimalInterval.point(_ONE) + DecimalInterval.point(annual_rate)
    return _monthly_rate_interval_from_growth(growth)


def _monthly_rate_interval_for_interval(
    annual_rate: DecimalInterval,
) -> DecimalInterval:
    _finite_decimal(annual_rate.lower, "annual_rate lower endpoint")
    _finite_decimal(annual_rate.upper, "annual_rate upper endpoint")
    _check_decimal_resource(annual_rate.lower, "annual_rate lower endpoint")
    _check_decimal_resource(annual_rate.upper, "annual_rate upper endpoint")
    if annual_rate.lower < _NEG_ONE:
        raise UnsupportedIntervalInputError("annual_rate must be at least -1")
    if annual_rate.lower == _NEG_ONE:
        if annual_rate.upper == _NEG_ONE:
            return DecimalInterval.point(_NEG_ONE)
        upper_rate = _monthly_rate_interval_for_decimal(annual_rate.upper)
        if upper_rate.upper < _NEG_ONE:
            raise IntervalContainmentError(
                f"monthly-rate upper endpoint {upper_rate.upper} is below -1"
            )
        return DecimalInterval(_NEG_ONE, upper_rate.upper)
    growth = DecimalInterval.point(_ONE) + annual_rate
    return _monthly_rate_interval_from_growth(growth)


def _validate_monthly_rate_interval_input(
    annual_rate: Decimal | DecimalInterval,
) -> None:
    if isinstance(annual_rate, DecimalInterval):
        _finite_decimal(annual_rate.lower, "annual_rate lower endpoint")
        _finite_decimal(annual_rate.upper, "annual_rate upper endpoint")
        _check_decimal_resource(annual_rate.lower, "annual_rate lower endpoint")
        _check_decimal_resource(annual_rate.upper, "annual_rate upper endpoint")
        if annual_rate.lower < _NEG_ONE:
            raise UnsupportedIntervalInputError("annual_rate must be at least -1")
        return
    _finite_decimal(annual_rate, "annual_rate")
    _check_decimal_resource(annual_rate, "annual_rate")
    if annual_rate < _NEG_ONE:
        raise UnsupportedIntervalInputError("annual_rate must be at least -1")


@lru_cache(maxsize=256)
def _monthly_rate_interval_cached(
    annual_rate: Decimal | DecimalInterval,
) -> DecimalInterval:
    if isinstance(annual_rate, DecimalInterval):
        return _monthly_rate_interval_for_interval(annual_rate)
    return _monthly_rate_interval_for_decimal(annual_rate)


def _monthly_rate_interval(
    annual_rate: Decimal | DecimalInterval,
) -> DecimalInterval:
    """Enclose ``(1 + annual_rate) ** (1/12) - 1`` for an annual rate.

    A ``Decimal`` argument is treated as an exact annual rate; a
    :class:`DecimalInterval` argument supplies an annual-rate enclosure whose
    lower endpoint must be at least ``-1``. The monthly-rate map is increasing
    on ``annual_rate >= -1``, so the interval argument is transformed through
    the outward-rounded growth interval without collapsing it to a rounded
    scalar. The boundary ``annual_rate == -1`` returns the exact degenerate
    interval ``[-1, -1]``; an interval starting at ``-1`` preserves that exact
    lower endpoint. Containment of the precision-28 scalar evaluator's rounded
    value is not guaranteed over the full domain.
    """
    _validate_monthly_rate_interval_input(annual_rate)
    return _monthly_rate_interval_cached(annual_rate)


_monthly_rate_interval.__name__ = "monthly_rate_interval"
_monthly_rate_interval.__qualname__ = "monthly_rate_interval"
_monthly_rate_interval.__dict__.update(
    cache_clear=_monthly_rate_interval_cached.cache_clear,
    cache_info=_monthly_rate_interval_cached.cache_info,
)
monthly_rate_interval: _MonthlyRateIntervalFunction = cast(
    _MonthlyRateIntervalFunction,
    _monthly_rate_interval,
)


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
    "ROOT_MAX_INPUT_DIGITS",
    "ROOT_MAX_PRECISION_DIGITS",
    "ROOT_PRECISION_DIGITS",
    "DecimalInterval",
    "IntervalContainmentError",
    "IntervalDivisionByZeroError",
    "IntervalPrecisionExhaustionError",
    "IntervalRootError",
    "UnsupportedIntervalInputError",
    "monthly_rate_interval",
    "twelfth_root_interval",
]
