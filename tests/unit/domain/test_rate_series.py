"""A rate series is validated when it is built, and only then."""

from __future__ import annotations

import pickle
from decimal import Decimal

import pytest

from fbf.core.domain.model.rate_series import (
    RateSeries,
    ReferenceRateSeries,
    validate_interest_rate_schedule,
    validate_reference_rates,
)


@pytest.mark.parametrize("value", [Decimal(-1), Decimal("NaN"), Decimal("Infinity")])
def test_an_invalid_rate_cannot_be_in_a_series(value: Decimal) -> None:
    with pytest.raises(ValueError, match=r"interest_rate_schedule\[1\]"):
        RateSeries((Decimal(0), value))


def test_only_reference_rates_refuse_negative_values() -> None:
    rates = (Decimal("0.01"), Decimal("-0.01"))
    assert RateSeries(rates) == rates
    with pytest.raises(ValueError, match=r"reference_rates\[1\]"):
        ReferenceRateSeries(rates)


def test_a_plain_tuple_is_still_validated() -> None:
    with pytest.raises(ValueError, match="interest_rate_schedule"):
        validate_interest_rate_schedule((Decimal(-2),))
    with pytest.raises(ValueError, match="reference_rates"):
        validate_reference_rates((Decimal("-0.01"),))


def test_a_rate_series_does_not_prove_reference_rates() -> None:
    with pytest.raises(ValueError, match="reference_rates"):
        validate_reference_rates(RateSeries((Decimal("-0.01"),)))


def test_a_slice_is_a_plain_tuple_and_pickle_keeps_the_type() -> None:
    series = ReferenceRateSeries((Decimal("0.01"), Decimal("0.02")))
    assert type(series[:1]) is tuple
    copy = pickle.loads(pickle.dumps(series))
    assert type(copy) is ReferenceRateSeries
    assert copy == series
