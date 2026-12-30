"""Policies and resolvers that give each parameter configuration its inputs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from decimal import ROUND_DOWN, Decimal
from typing import Any

from fbf.core.domain.policies import (
    AllocationPolicyType,
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
    GlidepathAllocationPolicy,
    WithdrawalFrequency,
    WithdrawalPolicyType,
)
from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.study.configuration import StudyConfiguration
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration


def build_allocation_policy(
    policy_type: str,
    scalar: Decimal | None = None,
    *,
    allocations: Mapping[str, Decimal] | None = None,
) -> AllocationPolicy:
    """Build the concrete allocation policy for the declared YAML ``type``.

    ``scalar`` is the legacy ``equity_allocation`` value; ``allocations`` is the
    explicit multi-asset mapping. The two forms are mutually exclusive on
    ``ConstantAllocationPolicy``.
    """
    policy_enum = AllocationPolicyType.from_yaml_name(policy_type)
    if policy_enum is AllocationPolicyType.CONSTANT:
        return ConstantAllocationPolicy(
            equity_allocation=scalar, allocations=allocations
        )
    if policy_enum is AllocationPolicyType.BUY_AND_HOLD:
        if allocations is not None:
            raise ValueError(
                "BuyAndHoldAllocationPolicy does not support explicit allocations"
            )
        assert scalar is not None
        return BuyAndHoldAllocationPolicy(equity_allocation=scalar)
    raise ValueError(f"Unsupported allocation policy type: {policy_type!r}")


def build_glidepath_allocation_policy(
    start_equity: Decimal,
    end_equity: Decimal,
    slope: Decimal,
    mode: str,
) -> GlidepathAllocationPolicy:
    """Build a GlidepathAllocationPolicy from its four parameters."""
    return GlidepathAllocationPolicy(
        start_equity=start_equity,
        end_equity=end_equity,
        slope=slope,
        mode=mode,
    )


def build_withdrawal_policy(
    policy_type: str,
    scalar: Decimal,
    *,
    borrow_pct: Decimal | None = None,
    drawdown_threshold: Decimal | None = None,
    repays: bool = True,
    on_track: OnTrackRule | None = None,
    frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
) -> WithdrawalPolicy:
    """Build a WithdrawalPolicy from its YAML type name and scalar value."""
    policy_enum = WithdrawalPolicyType.from_yaml_name(policy_type)
    if policy_enum is WithdrawalPolicyType.FIXED_REAL:
        return FixedRealWithdrawalPolicy(withdrawal_rate=scalar, frequency=frequency)
    if policy_enum is WithdrawalPolicyType.CONSTANT:
        return ConstantWithdrawalPolicy(withdrawal_rate=scalar, frequency=frequency)
    if policy_enum is WithdrawalPolicyType.PART49:
        from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
        return Part49WithdrawalPolicy(withdrawal_rate=scalar, frequency=frequency)
    if policy_enum is WithdrawalPolicyType.PART52:
        return build_part52_withdrawal_policy(
            withdrawal_rate=scalar,
            borrow_pct=borrow_pct or Decimal("0"),
            drawdown_threshold=(
                drawdown_threshold
                if drawdown_threshold is not None
                else Decimal("0")
            ),
            frequency=frequency,
            repays=repays,
            on_track=on_track,
        )
    raise ValueError(f"Unsupported withdrawal policy type: {policy_type!r}")


def build_part52_withdrawal_policy(
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
    drawdown_threshold: Decimal,
    *,
    frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
    repays: bool = True,
    on_track: OnTrackRule | None = None,
) -> WithdrawalPolicy:
    """Build a Part52WithdrawalPolicy from its three parameters."""
    from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
    return Part52WithdrawalPolicy(
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
        drawdown_threshold=drawdown_threshold,
        frequency=frequency,
        repays=repays,
        on_track=on_track,
    )


def _make_horizon_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], int]:
    """Per-configuration horizon: the ``horizon_years`` value in observations.

    The ERN cash-flow timeline needs one observation for the pre-retirement
    month-end (``d_{c-1}``, where the initial withdrawal is priced) plus one
    per retirement month, i.e. ``horizon_years * 12 + 1`` observations for a
    ``horizon_years``-year retirement.
    """

    def resolve(param_config: ParameterConfiguration) -> int:
        return int(param_config.get("horizon_years")) * 12 + 1

    return resolve


_SHARE_STEP = Decimal("1E-20")


def _portfolio_shares(
    weights: tuple[tuple[str, Decimal], ...], total: Decimal
) -> dict[str, Decimal]:
    """Turn weights that add up to *total* into shares that add up to exactly 1."""
    if total == 1:
        return dict(weights)
    # Rounding down keeps the last share from being negative, and few enough decimals
    # let the policy add the shares without rounding.
    shares = {
        asset_id: (weight / total).quantize(_SHARE_STEP, rounding=ROUND_DOWN)
        for asset_id, weight in weights[:-1]
    }
    shares[weights[-1][0]] = 1 - sum(shares.values(), Decimal("0"))
    return shares


def _resolve_allocation_policy(
    config: StudyConfiguration,
    values: Mapping[str, Any],
    *,
    cache: dict[tuple[Any, ...], AllocationPolicy] | None = None,
) -> AllocationPolicy:
    """Resolve one allocation policy from parameter values and its type."""
    policy_type = str(values.get("type", config.allocation_policy_type))
    policy_enum = AllocationPolicyType.from_yaml_name(policy_type)
    policy: AllocationPolicy
    cache_key: tuple[Any, ...]
    if policy_enum is AllocationPolicyType.GLIDEPATH:
        raw_start = values.get("start_equity", values.get("glidepath_start"))
        raw_end = values.get("end_equity", values.get("glidepath_end"))
        raw_slope = values.get("slope", values.get("glidepath_slope"))
        raw_mode = values.get("mode", values.get("glidepath_mode"))
        missing = [
            name
            for name, raw in (
                ("start_equity", raw_start),
                ("end_equity", raw_end),
                ("slope", raw_slope),
                ("mode", raw_mode),
            )
            if raw is None
        ]
        if missing:
            raise ValueError(
                f"Missing required parameter(s) for {policy_type}: "
                + ", ".join(missing)
            )
        start = Decimal(str(raw_start))
        end = Decimal(str(raw_end))
        slope = Decimal(str(raw_slope))
        mode = str(raw_mode)
        cache_key = (policy_type, start, end, slope, mode)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        policy = build_glidepath_allocation_policy(start, end, slope, mode)
    elif (
        config.explicit_configurations is None
        and config.allocation_weights is not None
    ):
        weights = config.allocation_weights
        cache_key = (policy_type, weights)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        policy = build_allocation_policy(
            policy_type, allocations=_portfolio_shares(weights, config.weight_total)
        )
    else:
        raw_weight = values.get("equity_allocation")
        if raw_weight is None:
            raise ValueError(
                f"Missing required parameter(s) for {policy_type}: "
                "equity_allocation"
            )
        weight = Decimal(str(raw_weight))
        if config.loans:
            # A long weight equal to the maximum can come from the parameter grid rounded up.
            weight = min(weight / config.weight_total, Decimal("1"))
        cache_key = (policy_type, weight)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        policy = build_allocation_policy(policy_type, weight)
    if cache is not None:
        cache[cache_key] = policy
    return policy


def _make_policy_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], tuple[AllocationPolicy, WithdrawalPolicy]]:
    """Per-configuration policies from the study's declared value arrays.

    Policies are pure functions of their parameters, so one instance is
    shared per distinct parameter set (nothing mutates a policy after
    construction), keeping plan building memory-bounded.
    """
    _alloc_cache: dict[tuple[Any, ...], AllocationPolicy] = {}
    _withdraw_by_params: dict[tuple[Any, ...], WithdrawalPolicy] = {}

    def resolve(
        param_config: ParameterConfiguration,
    ) -> tuple[AllocationPolicy, WithdrawalPolicy]:
        resolved_alloc = _resolve_allocation_policy(
            config, param_config.values, cache=_alloc_cache
        )
        rate = Decimal(str(param_config.get("withdrawal_rate")))
        # Read leverage parameters from the parameter configuration (axis values)
        # with fallback to the scalar study-level configuration.  The cache key
        # includes all three to prevent distinct leverage configurations from
        # sharing a policy instance.
        borrow_pct_raw = param_config.values.get("borrow_pct")
        borrow_pct = (
            Decimal(str(borrow_pct_raw))
            if borrow_pct_raw is not None
            else config.debt_borrow_pct
        )
        threshold_raw = param_config.values.get("drawdown_threshold")
        drawdown_threshold = (
            Decimal(str(threshold_raw))
            if threshold_raw is not None
            else config.debt_drawdown_threshold
        )
        cache_key = (
            rate,
            borrow_pct or Decimal("0"),
            drawdown_threshold or Decimal("0"),
            config.debt_repays,
            config.debt_on_track,
        )
        resolved_withd = _withdraw_by_params.get(cache_key)
        if resolved_withd is None:
            resolved_withd = build_withdrawal_policy(
                config.withdrawal_policy_type,
                rate,
                borrow_pct=borrow_pct,
                drawdown_threshold=drawdown_threshold,
                frequency=config.withdrawal_frequency,
                repays=config.debt_repays,
                on_track=config.debt_on_track,
            )
            _withdraw_by_params[cache_key] = resolved_withd
        return resolved_alloc, resolved_withd

    return resolve


def _make_target_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], Decimal | None]:
    """Per-configuration final-value target from the study's declared value array.

    Returns ``None`` when no ``final_value_target`` axis is declared.
    """
    if config.final_value_target_values is None and config.experiments is None:
        return lambda param_config: None

    def resolve(param_config: ParameterConfiguration) -> Decimal | None:
        raw = param_config.get("final_value_target")
        if raw is None:
            return None
        return Decimal(str(raw))

    return resolve


def _make_interest_rate_resolver(
    config: StudyConfiguration,
) -> Callable[[ParameterConfiguration], Decimal | None]:
    """Per-configuration interest rate resolver.

    Returns ``None`` when leverage is not configured, making debt steps no-ops.
    When the ``interest_rate`` axis exists in the parameter configuration, the
    value is extracted from it.  Otherwise falls back to the scalar
    ``debt_interest_rate``.
    """

    def resolve(param_config: ParameterConfiguration) -> Decimal | None:
        try:
            raw = param_config.get("interest_rate")
        except KeyError:
            raw = None
        if raw is not None:
            return Decimal(str(raw))
        return config.debt_interest_rate

    return resolve


def _representative_policies(
    config: StudyConfiguration,
) -> tuple[AllocationPolicy, WithdrawalPolicy]:
    """Policies built from the first declared value of each array.

    They are the policies of the experiment definition; per-unit policies always
    come from each unit's parameter configuration.
    """
    alloc_values: Mapping[str, Any]
    if config.explicit_configurations is not None:
        alloc_values = config.explicit_configurations[0]
    elif config.allocation_policy_type == "GlidepathAllocationPolicy":
        assert config.glidepath_start_values is not None
        assert config.glidepath_end_values is not None
        assert config.glidepath_slope_values is not None
        assert config.glidepath_mode_values is not None
        alloc_values = {
            "start_equity": config.glidepath_start_values[0],
            "end_equity": config.glidepath_end_values[0],
            "slope": config.glidepath_slope_values[0],
            "mode": config.glidepath_mode_values[0],
        }
    elif config.allocation_weights is not None:
        alloc_values = {}
    else:
        alloc_values = {"equity_allocation": config.allocation_policy_values[0]}
    return (
        _resolve_allocation_policy(config, alloc_values),
        build_withdrawal_policy(
            config.withdrawal_policy_type,
            config.withdrawal_policy_values[0],
            borrow_pct=config.debt_borrow_pct,
            drawdown_threshold=config.debt_drawdown_threshold,
            frequency=config.withdrawal_frequency,
            repays=config.debt_repays,
            on_track=config.debt_on_track,
        ),
    )
