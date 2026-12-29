"""Validation tests for the Part 52 policy additions."""

from decimal import Decimal

import pytest

from fbf.core.domain.policies.part52_withdrawal import OnTrackRule, Part52WithdrawalPolicy


def test_on_track_rule_defaults_and_validation() -> None:
    rule = OnTrackRule()
    assert rule == OnTrackRule(Decimal("0.04"), Decimal("0.01"), Decimal("0.25"))
    with pytest.raises(ValueError):
        OnTrackRule(portfolio_return=Decimal("-1"))
    with pytest.raises(ValueError):
        OnTrackRule(final_value_target=Decimal("-0.1"))
    with pytest.raises(TypeError):
        OnTrackRule(portfolio_return=0.04)  # type: ignore[arg-type]


def test_policy_requires_on_track_to_replace_threshold_and_repay() -> None:
    rule = OnTrackRule()
    policy = Part52WithdrawalPolicy(
        Decimal("0.04"), Decimal("0.2"), Decimal("0"), on_track=rule
    )
    assert policy.on_track is rule
    with pytest.raises(ValueError):
        Part52WithdrawalPolicy(
            Decimal("0.04"), Decimal("0.2"), Decimal("0.2"), on_track=rule
        )
    with pytest.raises(ValueError):
        Part52WithdrawalPolicy(
            Decimal("0.04"), Decimal("0.2"), Decimal("0"), on_track=rule, repays=False
        )
