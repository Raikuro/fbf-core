"""Parameter configurations of a study: the product of its axes, or its explicit list."""

from __future__ import annotations

import math
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from fbf.core.study.configuration import StudyConfiguration
from fbf.core.study.internal.parameter.axis import ParameterAxis
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.internal.parameter.engine import ParameterSweepEngine


def _build_unified_parameter_configs(
    config: StudyConfiguration,
) -> tuple[ParameterConfiguration, ...]:
    """Build the study's parameter configurations.

    Two modes are supported:

    **Mode A — Cartesian product (default):**
    For CONSTANT allocation: Cartesian product of
    ``equity_allocation`` x ``withdrawal_rate`` x ``horizon_years``.
    For GLIDEPATH allocation: Cartesian product of
    ``glidepath_start`` x ``glidepath_end`` x ``glidepath_slope`` x
    ``glidepath_mode`` x ``withdrawal_rate`` x ``horizon_years``.

    **Mode B — Explicit configurations:**
    When ``config.explicit_configurations`` is set, each dict is converted
    to a base ``ParameterConfiguration`` and crossed with the
    ``withdrawal_rate`` and ``horizon_years`` axes.  The ``final_value_target``
    axis is also crossed when present.
    """
    if config.experiments is not None:
        return _build_configs_from_experiments(config)
    if config.explicit_configurations is not None:
        return _build_configs_from_explicit(config)

    # Keep one-element axes: the sweep engine uses them to retain the
    # parameter in each configuration even when it has one value.
    return ParameterSweepEngine.cartesian_product(
        [
            ParameterAxis(name=name, values=tuple(convert(value) for value in values))
            for name, values, convert in _declared_axes(config)
        ]
    )


def count_configurations(config: StudyConfiguration) -> int:
    """Count the parameter configurations of a study without building any of them.

    It only multiplies the lengths of the declared arrays, so it is safe for a study of any size.
    An empty array gives 0, although such a study cannot be opened.
    """
    if config.experiments is not None:
        allocations = (
            len(config.allocation_policy_values) if config.allocation_weights is None else 1
        )
        return len(config.experiments) * allocations * len(config.horizon_years)
    if config.explicit_configurations is not None:
        targets = config.final_value_target_values
        return (
            len(config.explicit_configurations)
            * len(config.withdrawal_policy_values)
            * len(config.horizon_years)
            * (1 if targets is None else len(targets))
        )
    return math.prod(len(values) for _, values, _ in _declared_axes(config))


def _declared_axes(
    config: StudyConfiguration,
) -> list[tuple[str, tuple[Any, ...], Callable[[Any], Any]]]:
    """Return the name, the declared values, and the conversion of each axis of Mode A."""
    axes: list[tuple[str, tuple[Any, ...], Callable[[Any], Any]]] = []

    def add_axis(name: str, values: tuple[Any, ...] | None, convert: Callable[[Any], Any]) -> None:
        if values is not None:
            axes.append((name, values, convert))

    if config.allocation_policy_type == "GlidepathAllocationPolicy":
        add_axis("glidepath_start", config.glidepath_start_values or (), float)
        add_axis("glidepath_end", config.glidepath_end_values or (), float)
        add_axis("glidepath_slope", config.glidepath_slope_values or (), float)
        add_axis("glidepath_mode", config.glidepath_mode_values or (), str)
    elif config.allocation_weights is None:
        add_axis("equity_allocation", config.allocation_policy_values, float)
    # Explicit allocations are fixed policy data, not a scalar sweep axis.
    add_axis("withdrawal_rate", config.withdrawal_policy_values, float)
    add_axis("horizon_years", config.horizon_years, int)
    add_axis("final_value_target", config.final_value_target_values, float)

    interest_values = config.debt_interest_rate_values
    if interest_values is None and config.debt_interest_rate is not None:
        interest_values = (config.debt_interest_rate,)
    add_axis("interest_rate", interest_values, float)

    borrow_values = config.debt_borrow_pct_values
    if borrow_values is None and config.debt_borrow_pct is not None:
        borrow_values = (config.debt_borrow_pct,)
    add_axis("borrow_pct", borrow_values, float)

    threshold_values = config.debt_drawdown_threshold_values
    if threshold_values is None and config.debt_drawdown_threshold is not None:
        threshold_values = (config.debt_drawdown_threshold,)
    add_axis("drawdown_threshold", threshold_values, float)

    add_axis(
        "debt_interest_rate_is_real",
        (config.debt_interest_rate_is_real,),
        bool,
    )
    if config.debt_ltv_limit is not None:
        add_axis("ltv_limit", (config.debt_ltv_limit,), float)
    add_axis("ltv_enforcement", (config.debt_ltv_enforcement,), bool)
    if config.debt_loan_draw_rate is not None:
        add_axis("loan_draw_rate", (config.debt_loan_draw_rate,), float)

    return axes


def _build_configs_from_explicit(
    config: StudyConfiguration,
) -> tuple[ParameterConfiguration, ...]:
    """Build parameter configurations from explicit policy configuration dicts.

    Each dict in ``config.explicit_configurations`` becomes the policy-specific
    portion of a base ``ParameterConfiguration``.  The base is then crossed
    with the ``withdrawal_rate``, ``horizon_years``, and optional
    ``final_value_target`` axes.
    """
    assert config.explicit_configurations is not None

    withdrawal_axis = ParameterAxis(
        name="withdrawal_rate",
        values=tuple(float(v) for v in config.withdrawal_policy_values),
    )
    horizon_axis = ParameterAxis(
        name="horizon_years",
        values=tuple(int(v) for v in config.horizon_years),
    )
    shared_axes = [withdrawal_axis, horizon_axis]
    if config.final_value_target_values is not None:
        shared_axes.append(
            ParameterAxis(
                name="final_value_target",
                values=tuple(float(v) for v in config.final_value_target_values),
            )
        )

    base_configs = []
    _SCALAR_TYPES = (bool, int, float, str)
    for i, entry in enumerate(config.explicit_configurations):
        values: dict[str, Any] = {}
        for key, raw_value in entry.items():
            if isinstance(raw_value, _SCALAR_TYPES):
                values[key] = raw_value
            elif isinstance(raw_value, Decimal):
                values[key] = float(raw_value)
            else:
                raise ValueError(
                    f"explicit_configurations[{i}].{key}: unsupported type "
                    f"{type(raw_value).__name__}"
                )
        if not values:
            raise ValueError(
                f"explicit_configurations[{i}] must contain at least one parameter"
            )
        base_configs.append(ParameterConfiguration(values))

    result: list[ParameterConfiguration] = []
    for base in base_configs:
        for combination in ParameterSweepEngine.cartesian_product(shared_axes):
            merged = dict(base.values)
            merged.update(combination.values)
            result.append(ParameterConfiguration(merged))
    return tuple(result)


def _build_configs_from_experiments(
    config: StudyConfiguration,
) -> tuple[ParameterConfiguration, ...]:
    """Build parameter configurations from explicit experiment pairs.

    Each experiment contributes one withdrawal-rate/final-value-target pair.
    Only the allocation and horizon axes are expanded within an experiment;
    rates and targets are never crossed with one another.
    """
    assert config.experiments is not None
    equity_values: tuple[Decimal | None, ...]
    if config.allocation_weights is None:
        equity_values = tuple(config.allocation_policy_values)
    else:
        equity_values = (None,)

    configs: list[ParameterConfiguration] = []
    for experiment in config.experiments:
        for equity in equity_values:
            for horizon_years in config.horizon_years:
                values: dict[str, Any] = {
                    "experiment_id": experiment.id,
                    "withdrawal_rate": float(experiment.withdrawal_rate),
                    "final_value_target": float(experiment.final_value_target),
                    "horizon_years": horizon_years,
                }
                if equity is not None:
                    values["equity_allocation"] = float(equity)
                configs.append(ParameterConfiguration(values))
    return tuple(configs)
