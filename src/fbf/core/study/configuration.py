"""Study configuration: the one interpretation of the study mapping.

The mapping is the sole source of study-definition parameters, with no base, fallback, or override
layer. ``parameter_grid`` turns the declared values into parameter configurations.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from fbf.core.datasets.ern import FfrFuturePolicy, InflationProjectionPolicy, ProjectionConfig
from fbf.core.domain.model.loan import (
    InvestmentLoan,
    LoanRepayment,
    ReferenceRate,
    VariableRate,
)
from fbf.core.domain.model.money import Money
from fbf.core.domain.policies import (
    AllocationPolicyType,
    WithdrawalFrequency,
    WithdrawalPolicyType,
)
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule, validate_borrow_pct
from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_non_negative_decimal_sequence,
    validate_unit_interval_decimal,
    validate_unit_interval_decimal_sequence,
)


def _ensure_known_keys(
    mapping: Mapping[str, Any], allowed: set[str], section: str
) -> None:
    """Refuse names that the study syntax does not read in *section*."""
    unknown = set(mapping) - allowed
    if unknown:
        names = ", ".join(sorted(str(key) for key in unknown))
        raise ValueError(f"{section} has unknown keys: {names}")


def _parse_optional_date(
    mapping: Mapping[str, Any], key: str, *, prefix: str = "cohorts"
) -> date | None:
    """Parse an optional monthly ISO date (``YYYY-MM`` or ``YYYY-MM-DD``)."""
    raw = mapping.get(key)
    if raw is None:
        return None
    if isinstance(raw, datetime):
        raise ValueError(
            f"{prefix}.{key} must be a date without a time component"
        )
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str):
        raise ValueError(
            f"{prefix}.{key} must be an ISO date (YYYY-MM or YYYY-MM-DD)"
        )

    parts = raw.split("-")
    valid_shape = (
        len(parts) in (2, 3)
        and len(parts[0]) == 4
        and len(parts[1]) == 2
        and (len(parts) == 2 or len(parts[2]) == 2)
    )
    if not valid_shape:
        raise ValueError(
            f"{prefix}.{key} must be an ISO date (YYYY-MM or YYYY-MM-DD), "
            f"got {raw!r}"
        )

    normalised = raw if len(parts) == 3 else f"{raw}-01"
    try:
        return date.fromisoformat(normalised)
    except ValueError as exc:
        raise ValueError(
            f"{prefix}.{key} is not a valid calendar date: {raw!r}"
        ) from exc


def _to_decimal(raw: object, message: str) -> Decimal:
    """Convert a raw value to Decimal with the caller's validation message."""
    try:
        return Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(message) from None


def _parse_experiments(data: Mapping[str, Any]) -> tuple[StudyExperiment, ...] | None:
    raw = data.get("experiments")
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError("experiments must be a non-empty list of mappings")
    experiments: list[StudyExperiment] = []
    seen: set[str] = set()
    for index, entry in enumerate(raw):
        if not isinstance(entry, Mapping):
            raise ValueError(f"experiments[{index}] must be a mapping")
        _ensure_known_keys(
            entry,
            {"id", "withdrawal_rate", "final_value_target"},
            f"experiments[{index}]",
        )
        experiment_id = entry.get("id")
        if not isinstance(experiment_id, str) or not experiment_id:
            raise ValueError(f"experiments[{index}].id must be a non-empty string")
        if experiment_id in seen:
            raise ValueError(f"Duplicate experiment id {experiment_id!r}")
        seen.add(experiment_id)
        raw_rate = entry.get("withdrawal_rate")
        raw_target = entry.get("final_value_target")
        withdrawal_rate = _to_decimal(
            raw_rate, f"experiments[{index}].withdrawal_rate must be a decimal number"
        )
        final_value_target = _to_decimal(
            raw_target, f"experiments[{index}].final_value_target must be a decimal number"
        )
        validate_non_negative_decimal(
            withdrawal_rate,
            field=f"experiments[{index}].withdrawal_rate",
        )
        experiments.append(
            StudyExperiment(
                id=experiment_id,
                withdrawal_rate=withdrawal_rate,
                final_value_target=final_value_target,
            )
        )
    return tuple(experiments)


def _parse_dataset_configuration(
    data: Mapping[str, Any],
) -> ProjectionConfig | None:
    raw_dataset = data.get("dataset")
    if raw_dataset is None:
        return None
    if not isinstance(raw_dataset, Mapping):
        raise ValueError("dataset must be a mapping")
    _ensure_known_keys(
        raw_dataset,
        {"identifier", "historical_data_cutoff", "projection"},
        "dataset",
    )

    identifier = raw_dataset.get("identifier")
    if identifier is not None and not isinstance(identifier, str):
        raise ValueError("dataset.identifier must be a string when provided")

    cutoff = _parse_optional_date(
        raw_dataset, "historical_data_cutoff", prefix="dataset"
    )
    raw_projection = raw_dataset.get("projection")
    if raw_projection is None:
        raw_projection = {}
    if not isinstance(raw_projection, Mapping):
        raise ValueError("dataset.projection must be a mapping")
    _ensure_known_keys(
        raw_projection,
        {"end_date", "phase_months", "equity", "bonds", "inflation", "ffr"},
        "dataset.projection",
    )

    end_date = _parse_optional_date(
        raw_projection, "end_date", prefix="dataset.projection"
    )
    defaults = ProjectionConfig()
    phase_months = raw_projection.get("phase_months", defaults.phase_months)
    if not isinstance(phase_months, int) or isinstance(phase_months, bool):
        raise ValueError("dataset.projection.phase_months must be an integer")
    if phase_months < 0:
        raise ValueError("dataset.projection.phase_months must be non-negative")

    def _rate(
        mapping: Mapping[str, Any], key: str, default: Decimal, *, field: str
    ) -> Decimal:
        raw = mapping.get(key, default)
        return _to_decimal(raw, f"{field} must be a decimal number")

    raw_equity = raw_projection.get("equity", {})
    raw_bonds = raw_projection.get("bonds", {})
    if not isinstance(raw_equity, Mapping):
        raise ValueError("dataset.projection.equity must be a mapping")
    _ensure_known_keys(
        raw_equity,
        {"annual_real_return", "annual_real_return_after"},
        "dataset.projection.equity",
    )
    if not isinstance(raw_bonds, Mapping):
        raise ValueError("dataset.projection.bonds must be a mapping")
    _ensure_known_keys(
        raw_bonds,
        {"annual_real_return", "annual_real_return_after"},
        "dataset.projection.bonds",
    )

    raw_inflation = raw_projection.get("inflation", {})
    if not isinstance(raw_inflation, Mapping):
        raise ValueError("dataset.projection.inflation must be a mapping")
    _ensure_known_keys(
        raw_inflation,
        {"mode", "annual_rate"},
        "dataset.projection.inflation",
    )
    inflation_mode = raw_inflation.get("mode", defaults.inflation.mode)
    if inflation_mode not in ("zero", "constant"):
        raise ValueError("dataset.projection.inflation.mode must be 'zero' or 'constant'")
    inflation_rate = _rate(
        raw_inflation,
        "annual_rate",
        defaults.inflation.annual_rate,
        field="dataset.projection.inflation.annual_rate",
    )
    inflation = InflationProjectionPolicy(
        mode=inflation_mode, annual_rate=inflation_rate
    )

    raw_ffr = raw_projection.get("ffr", {})
    if not isinstance(raw_ffr, Mapping):
        raise ValueError("dataset.projection.ffr must be a mapping")
    _ensure_known_keys(
        raw_ffr,
        {"policy", "mode", "constant_rate", "rate"},
        "dataset.projection.ffr",
    )
    ffr_mode = raw_ffr.get("policy", raw_ffr.get("mode", defaults.ffr.mode))
    if ffr_mode not in ("fail", "constant_rate", "last_observed_at_cutoff"):
        raise ValueError(
            "dataset.projection.ffr.policy must be 'fail', 'constant_rate', or "
            "'last_observed_at_cutoff'"
        )
    raw_ffr_rate = raw_ffr.get("constant_rate", raw_ffr.get("rate"))
    ffr_rate: Decimal | None = None
    if raw_ffr_rate is not None:
        ffr_field = (
            "dataset.projection.ffr.constant_rate"
            if "constant_rate" in raw_ffr
            else "dataset.projection.ffr.rate"
        )
        ffr_rate = _to_decimal(raw_ffr_rate, f"{ffr_field} must be a decimal number")
    ffr = FfrFuturePolicy(mode=ffr_mode, constant_rate=ffr_rate)

    return ProjectionConfig(
        historical_data_cutoff=cutoff,
        end_date=end_date,
        phase_months=phase_months,
        equity_annual=_rate(
            raw_equity,
            "annual_real_return",
            defaults.equity_annual,
            field="dataset.projection.equity.annual_real_return",
        ),
        equity_annual_after=_rate(
            raw_equity,
            "annual_real_return_after",
            defaults.equity_annual_after,
            field="dataset.projection.equity.annual_real_return_after",
        ),
        bond_annual=_rate(
            raw_bonds,
            "annual_real_return",
            defaults.bond_annual,
            field="dataset.projection.bonds.annual_real_return",
        ),
        bond_annual_after=_rate(
            raw_bonds,
            "annual_real_return_after",
            defaults.bond_annual_after,
            field="dataset.projection.bonds.annual_real_return_after",
        ),
        inflation=inflation,
        ffr=ffr,
    )


def _parse_decimal_values(
    policy: dict[str, Any], key: str, *, field: str | None = None
) -> tuple[Decimal, ...]:
    """Parse a required non-empty decimal value array from a policy mapping."""
    path = field or key
    raw_values = policy.get(key)
    if not isinstance(raw_values, list) or not raw_values:
        raise ValueError(f"{path} must be a non-empty list of decimal numbers")
    values: list[Decimal] = []
    for index, raw in enumerate(raw_values):
        values.append(_to_decimal(raw, f"{path}[{index}] must be a decimal number"))
    return tuple(values)


def _parse_optional_decimal_array(
    data: dict[str, Any], key: str, *, field: str | None = None
) -> tuple[Decimal, ...] | None:
    """Parse an optional decimal value array from the study mapping root.

    Returns ``None`` when the key is absent or explicitly set to ``null``.
    Raises ``ValueError`` when the key is present but structurally invalid.
    """
    path = field or key
    raw = data.get(key)
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError(
            f"{path} must be a non-empty list of decimal numbers when provided"
        )
    values: list[Decimal] = []
    for index, item in enumerate(raw):
        values.append(_to_decimal(item, f"{path}[{index}] must be a decimal number"))
    return tuple(values)


def _parse_allocation_weights(
    raw: Any,
) -> tuple[tuple[str, Decimal], ...]:
    """Parse and validate an explicit ``allocation_policy.allocations`` mapping.

    Weights are validated (asset-class coverage is checked later against the
    dataset portfolio) and returned in canonical, id-sorted order.
    """
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError(
            "allocation_policy.allocations must be a non-empty mapping of "
            "asset-class id to decimal weight"
        )
    parsed: dict[str, Decimal] = {}
    for asset_id, raw_weight in raw.items():
        if not isinstance(asset_id, str) or not asset_id:
            raise ValueError(
                "allocation_policy.allocations keys must be non-empty asset-class "
                "id strings"
            )
        weight = _to_decimal(
            raw_weight,
            f"allocation_policy.allocations[{asset_id!r}] must be a decimal number",
        )
        validate_non_negative_decimal(
            weight, field=f"allocation_policy.allocations[{asset_id!r}]"
        )
        parsed[asset_id] = weight
    if len(parsed) < 2:
        raise ValueError("allocations must define at least two asset classes")
    return tuple(sorted(parsed.items()))


def _parse_optional_decimal_scalar(
    data: dict[str, Any], key: str, *, field: str | None = None
) -> Decimal | None:
    """Parse an optional decimal scalar from a mapping.

    Returns ``None`` when the key is absent or explicitly set to ``null``.
    Raises ``ValueError`` when the key is present but not a valid number.
    """
    path = field or key
    raw = data.get(key)
    if raw is None:
        return None
    return _to_decimal(raw, f"{path} must be a valid decimal number")


def _parse_debt_scalar_or_values(
    data: dict[str, Any],
    key: str,
    *,
    list_validator: Callable[..., Decimal] | None = None,
    scalar_validator: Callable[..., Decimal] | None = None,
) -> tuple[Decimal | None, tuple[Decimal, ...] | None]:
    """Parse a debt field in scalar or list form and validate requested values."""
    raw = data.get(key)
    if isinstance(raw, list):
        values: list[Decimal] = []
        for index, item in enumerate(raw):
            field = f"debt.{key}[{index}]"
            value = _to_decimal(item, f"{field} must be a valid decimal number")
            if list_validator is not None:
                value = list_validator(value, field=field)
            values.append(value)
        return None, tuple(values)
    if raw is None:
        return None, None
    scalar = _to_decimal(raw, f"debt.{key} must be a valid decimal number")
    if scalar_validator is not None:
        scalar = scalar_validator(scalar, field=f"debt.{key}")
    return scalar, None


def _parse_optional_string_array(
    data: dict[str, Any], key: str
) -> tuple[str, ...] | None:
    """Parse an optional string value array from a mapping.

    Returns ``None`` when the key is absent or explicitly set to ``null``.
    Raises ``ValueError`` when the key is present but structurally invalid.
    """
    raw = data.get(key)
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{key} must be a non-empty list of strings when provided")
    for item in raw:
        if not isinstance(item, str):
            raise ValueError(f"{key} must contain only strings") from None
    return tuple(raw)


def _parse_withdrawal_frequency(raw: object) -> WithdrawalFrequency:
    """Parse a withdrawal frequency from a mapping."""
    if not isinstance(raw, str):
        raise ValueError("withdrawal_policy.frequency must be a string")
    try:
        return WithdrawalFrequency(raw)
    except ValueError:
        valid = ", ".join(f.value for f in WithdrawalFrequency)
        raise ValueError(
            f"withdrawal_policy.frequency must be one of {valid}, "
            f"got {raw!r}"
        ) from None


_LOAN_KEYS = {field.name for field in fields(InvestmentLoan)}
_MAX_LOANS = 10


def _parse_variable_rate(raw: object, path: str, *optional: str) -> VariableRate:
    """Parse a reference rate and its spread; *optional* names other keys the caller reads."""
    if not isinstance(raw, Mapping):
        raise ValueError(f"{path} must be a mapping")
    _ensure_known_keys(raw, {"reference", "spread", *optional}, path)
    for key in ("reference", "spread"):
        if raw.get(key) is None:
            raise ValueError(f"{path}.{key} is required")
    try:
        reference = ReferenceRate(raw["reference"])
    except ValueError:
        valid = ", ".join(item.value for item in ReferenceRate)
        raise ValueError(f"{path}.reference must be one of {valid}") from None
    spread = _to_decimal(raw["spread"], f"{path}.spread must be a valid decimal number")
    try:
        return VariableRate(reference, spread)
    except ValueError as exc:
        raise ValueError(f"{path}.{exc}") from exc


def _parse_loans(data: Mapping[str, Any]) -> tuple[InvestmentLoan, ...]:
    """Parse the optional top-level ``loans`` list. ``InvestmentLoan`` checks its values."""
    raw = data.get("loans")
    if raw is None:
        return ()
    if not isinstance(raw, list) or not raw:
        raise ValueError("loans must be a non-empty list of mappings")
    loans: list[InvestmentLoan] = []
    for index, entry in enumerate(raw):
        path = f"loans[{index}]"
        if not isinstance(entry, Mapping):
            raise ValueError(f"{path} must be a mapping")
        _ensure_known_keys(entry, _LOAN_KEYS, path)
        for key in ("amount", "repayment"):
            if entry.get(key) is None:
                raise ValueError(f"{path}.{key} is required")
        for key in ("ltv_enforcement", "ltv_is_failure"):
            if entry.get(key) is None:
                raise ValueError(
                    f"{path}.{key} is required: the study must decide what happens above "
                    "the maximum LTV"
                )
        values: dict[str, Any] = {"interest_rate": None, **entry}
        for key in ("amount", "interest_rate", "ltv_limit"):
            if values.get(key) is not None:
                values[key] = _to_decimal(values[key], f"{path}.{key} must be a decimal number")
        if values.get("variable_rate") is not None:
            values["variable_rate"] = _parse_variable_rate(
                values["variable_rate"], f"{path}.variable_rate"
            )
        try:
            values["repayment"] = LoanRepayment(values["repayment"])
        except ValueError:
            valid = ", ".join(item.value for item in LoanRepayment)
            raise ValueError(f"{path}.repayment must be one of {valid}") from None
        try:
            loans.append(InvestmentLoan(**values))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{path}.{exc}") from exc
    return tuple(loans)


@dataclass(frozen=True)
class StudyExperiment:
    """One explicit study experiment (for example a canonical Part 3 pair)."""

    id: str
    withdrawal_rate: Decimal
    final_value_target: Decimal

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("experiment id must be a non-empty string")
        validate_non_negative_decimal(
            self.withdrawal_rate, field="experiment withdrawal_rate"
        )
        validate_non_negative_decimal(
            self.final_value_target, field="experiment final_value_target"
        )


# Every configuration repeats these texts, and a study may have thousands.
_MAX_EXPLICIT_PARAMETERS = 20


_MAX_PARAMETER_TEXT = 100


def _validate_parameter_sizes(config: StudyConfiguration) -> None:
    """Refuse names and texts that would make each configuration large."""
    texts: list[str] = [item.id for item in config.experiments or ()]
    texts.extend(config.glidepath_mode_values or ())
    for index, entry in enumerate(config.explicit_configurations or ()):
        if len(entry) > _MAX_EXPLICIT_PARAMETERS:
            raise ValueError(
                f"explicit_configurations[{index}] has {len(entry)} parameters, "
                f"more than {_MAX_EXPLICIT_PARAMETERS}"
            )
        for name, value in entry.items():
            texts.extend((str(name), str(value)))
    if any(len(text) > _MAX_PARAMETER_TEXT for text in texts):
        raise ValueError(
            "a parameter name, a parameter value, or an experiment id has more than "
            f"{_MAX_PARAMETER_TEXT} characters"
        )


def _is_positive_integer(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


# Every debt and FFR field of ``StudyConfiguration``, and the setting that gives it.
_DEBT_SETTINGS = (
    ("debt_interest_rate", "debt.interest_rate"),
    ("debt_interest_rate_values", "debt.interest_rate"),
    ("debt_ltv_limit", "debt.ltv_limit"),
    ("debt_loan_draw_rate", "debt.loan_draw_rate"),
    ("debt_borrow_pct", "debt.borrow_pct"),
    ("debt_borrow_pct_values", "debt.borrow_pct"),
    ("debt_drawdown_threshold", "debt.drawdown_threshold"),
    ("debt_drawdown_threshold_values", "debt.drawdown_threshold"),
    ("debt_on_track", "debt.on_track"),
    ("ffr_spread", "debt.variable_rate"),
    ("ffr_inflation_adjustment", "debt.variable_rate.inflation_adjustment"),
    ("debt_interest_rate_is_real", "debt.interest_rate_is_real"),
    ("debt_repays", "debt.repays"),
    ("debt_ltv_enforcement", "debt.ltv_enforcement"),
    ("debt_ltv_is_failure", "debt.ltv_is_failure"),
)


def given_debt_settings(config: StudyConfiguration) -> list[str]:
    """Name the debt settings of a study that differ from their defaults."""
    defaults = {field.name: field.default for field in fields(config)}
    return list(
        dict.fromkeys(
            setting
            for name, setting in _DEBT_SETTINGS
            if getattr(config, name) != defaults[name]
        )
    )


@dataclass(frozen=True)
class StudyConfiguration:
    """The normalized study configuration — the single mapping interpretation layer.

    Every plan of a study is built from this object. The clients parse their study files into a
    mapping and pass it here; ``fbf-api`` runs it.

    The study mapping is the sole source of study-definition parameters.  Two
    parameterization modes are supported:

    **Mode A — Independent axis arrays (Cartesian product):**
    Each value-bearing field is an array; the Cartesian product of the arrays
    is the study configuration space.

    **Mode B — Explicit parameter combinations:**
    ``allocation_policy.configurations`` lists individual parameter dicts.
    Each dict may declare its own ``type`` and otherwise inherits
    ``allocation_policy.type``.  The ``withdrawal_rate`` and
    ``horizon_years`` axes are still Cartesian-producted with the explicit
    configurations.

    ``configurations`` and axis-based policy parameters are mutually exclusive.

    Fields
    ------
    name / description / version:
        Study metadata.
    allocation_policy_type / allocation_policy_values:
        The declared allocation policy and its ``equity_allocation`` array
        (Mode A only; empty tuple in Mode B).
    withdrawal_policy_type / withdrawal_policy_values:
        The declared withdrawal policy and its ``withdrawal_rate`` array.
    withdrawal_frequency:
        The declared withdrawal frequency.
    horizon_years:
        The declared ``cohorts.horizon_years`` array.
    cohort_horizon_years:
        Optional separate horizon used only to determine the cohort universe.
    cohort_start_date / cohort_end_date:
        Optional inclusive bounds for retirement-cohort start dates
        (``cohorts.start_date`` / ``cohorts.end_date``).  They constrain
        cohort selection only; they do not alter the dataset or its
        historical/projection boundary.
    explicit_configurations:
        Explicit policy parameter dicts (Mode B only; ``None`` in Mode A).
        Each dict maps parameter names to scalar values appropriate for its
        own ``type`` or, when omitted, the declared
        ``allocation_policy_type``.
    """

    name: str
    description: str
    version: str
    allocation_policy_type: str
    allocation_policy_values: tuple[Decimal, ...]
    withdrawal_policy_type: str
    withdrawal_policy_values: tuple[Decimal, ...]
    horizon_years: tuple[int, ...]
    # Explicit multi-asset weights (asset-class id -> weight), one fixed
    # configuration rather than a grid axis. ``None`` for the legacy scalar form.
    allocation_weights: tuple[tuple[str, Decimal], ...] | None = None
    # Optional: specify a different horizon for cohort generation.
    # ERN uses a fixed cohort set determined by the longest horizon (60y)
    # across ALL studies for comparability. When set, cohorts are generated
    # for this horizon even if the actual simulation horizons are shorter.
    cohort_horizon_years: int | None = None
    # Optional inclusive bounds for the retirement-cohort start dates.
    # These constrain cohort generation only; they do not alter the dataset,
    # its historical/projection boundary, or the simulation horizon.
    cohort_start_date: date | None = None
    cohort_end_date: date | None = None
    projection_config: ProjectionConfig | None = None
    experiments: tuple[StudyExperiment, ...] | None = None
    final_value_target_values: tuple[Decimal, ...] | None = None
    glidepath_start_values: tuple[Decimal, ...] | None = None
    glidepath_end_values: tuple[Decimal, ...] | None = None
    glidepath_slope_values: tuple[Decimal, ...] | None = None
    glidepath_mode_values: tuple[str, ...] | None = None
    explicit_configurations: tuple[dict[str, Any], ...] | None = None
    # Part 42 OMY parameters (None when OMY is not configured)
    omy_contribution_amount: Decimal | None = None
    omy_equity_weight: Decimal | None = None
    omy_bond_weight: Decimal | None = None
    omy_original_initial_wealth: Decimal | None = None
    omy_duration_months: int | None = None
    # Social Security external income (None when not configured)
    social_security_monthly_amount: Decimal | None = None
    social_security_start_year: int | None = None
    # Part 49 debt parameters (None when leverage is not configured)
    # debt_interest_rate is the legacy scalar; debt_interest_rate_values is the
    # new array form for grid-axis support. When values is set, it takes precedence.
    debt_interest_rate: Decimal | None = None
    debt_interest_rate_values: tuple[Decimal, ...] | None = None
    debt_ltv_limit: Decimal | None = None
    debt_ltv_enforcement: bool = True
    debt_loan_draw_rate: Decimal | None = None
    debt_interest_rate_is_real: bool = False
    # Part 52 timing-leverage parameters
    debt_borrow_pct: Decimal | None = None
    debt_borrow_pct_values: tuple[Decimal, ...] | None = None
    debt_drawdown_threshold: Decimal | None = None
    debt_drawdown_threshold_values: tuple[Decimal, ...] | None = None
    debt_repays: bool = True
    debt_on_track: OnTrackRule | None = None
    # S6.2 FFR integration parameters
    ffr_spread: Decimal | None = None
    ffr_inflation_adjustment: Decimal | None = None
    # ERN Part 52 expense ratio (annual). None means no expense deduction.
    expense_ratio: Decimal | None = None
    withdrawal_frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY
    debt_ltv_is_failure: bool = True
    loans: tuple[InvestmentLoan, ...] = ()

    def __post_init__(self) -> None:
        """Validate normalized leverage and expense values at construction."""
        if not isinstance(self.withdrawal_frequency, WithdrawalFrequency):
            raise ValueError(
                "withdrawal_frequency: expected WithdrawalFrequency"
            )
        if not isinstance(self.loans, tuple) or any(
            not isinstance(loan, InvestmentLoan) for loan in self.loans
        ):
            raise ValueError(
                "loans must be a tuple of InvestmentLoan instances"
            )
        if len(self.loans) > _MAX_LOANS:
            raise ValueError(f"loans must contain at most {_MAX_LOANS} entries")
        if not isinstance(self.debt_ltv_is_failure, bool):
            raise ValueError("debt.ltv_is_failure must be a boolean")
        if self.loans:
            self._validate_loans_combination()
        self._validate_weights()

        if not self.horizon_years:
            raise ValueError(
                "cohorts.horizon_years must be a non-empty list of positive integers"
            )
        if not all(_is_positive_integer(years) for years in self.horizon_years):
            raise ValueError("cohorts.horizon_years must contain only positive integers")
        if self.cohort_horizon_years is not None and not _is_positive_integer(
            self.cohort_horizon_years
        ):
            raise ValueError("cohorts.cohort_horizon_years must be a positive integer")
        _validate_parameter_sizes(self)
        omy_fields = {
            "omy_contribution_amount": self.omy_contribution_amount,
            "omy_equity_weight": self.omy_equity_weight,
            "omy_bond_weight": self.omy_bond_weight,
            "omy_original_initial_wealth": self.omy_original_initial_wealth,
        }
        missing_omy = [name for name, value in omy_fields.items() if value is None]
        if missing_omy and len(missing_omy) != len(omy_fields):
            raise ValueError(
                "Incomplete omy section; missing " + ", ".join(missing_omy)
            )
        if self.omy_duration_months is not None:
            if isinstance(self.omy_duration_months, bool) or not isinstance(
                self.omy_duration_months, int
            ):
                raise ValueError("omy.duration_months must be a positive integer")
            if self.omy_duration_months <= 0:
                raise ValueError("omy.duration_months must be a positive integer")
            if missing_omy:
                raise ValueError("omy.duration_months requires the other omy fields")
        elif not missing_omy:
            object.__setattr__(self, "omy_duration_months", 12)

        ss_fields = (
            self.social_security_monthly_amount,
            self.social_security_start_year,
        )
        if (ss_fields[0] is None) != (ss_fields[1] is None):
            raise ValueError(
                "social_security.monthly_amount and social_security.start_year "
                "must both be set"
            )
        if ss_fields[0] is not None:
            if not isinstance(ss_fields[0], Decimal):
                raise ValueError("social_security.monthly_amount must be a decimal")
            if ss_fields[0] <= 0:
                raise ValueError("social_security.monthly_amount must be positive")
            if (
                isinstance(ss_fields[1], bool)
                or not isinstance(ss_fields[1], int)
                or ss_fields[1] < 1
            ):
                raise ValueError(
                    "social_security.start_year must be an integer at least 1"
                )
            if self._has_debt_or_ffr_settings:
                raise ValueError(
                    "social_security cannot be combined with debt or FFR settings"
                )
        for index, value in enumerate(self.withdrawal_policy_values):
            validate_non_negative_decimal(
                value, field=f"withdrawal_policy_values[{index}]"
            )
        if self.final_value_target_values is not None:
            validate_non_negative_decimal_sequence(
                self.final_value_target_values, field="final_value_target"
            )
        if self.debt_interest_rate is not None:
            validate_non_negative_decimal(
                self.debt_interest_rate, field="debt.interest_rate"
            )
        if self.debt_interest_rate_values is not None:
            validate_non_negative_decimal_sequence(
                self.debt_interest_rate_values, field="debt.interest_rate"
            )
        if self.debt_ltv_limit is not None:
            validate_unit_interval_decimal(
                self.debt_ltv_limit,
                field="debt.ltv_limit",
            )
        if self.debt_loan_draw_rate is not None:
            validate_non_negative_decimal(
                self.debt_loan_draw_rate, field="debt.loan_draw_rate"
            )
        if self.debt_borrow_pct is not None:
            validate_borrow_pct(self.debt_borrow_pct, field="debt.borrow_pct")
        if self.debt_borrow_pct_values is not None:
            for index, value in enumerate(self.debt_borrow_pct_values):
                validate_borrow_pct(
                    value, field=f"debt.borrow_pct[{index}]"
                )
        if self.debt_drawdown_threshold is not None:
            validate_unit_interval_decimal(
                self.debt_drawdown_threshold, field="debt.drawdown_threshold"
            )
        if self.debt_drawdown_threshold_values is not None:
            validate_unit_interval_decimal_sequence(
                self.debt_drawdown_threshold_values,
                field="debt.drawdown_threshold",
            )
        if not isinstance(self.debt_repays, bool):
            raise ValueError("debt.repays must be a boolean")
        if self.debt_on_track is not None:
            if self.debt_drawdown_threshold is not None or (
                self.debt_drawdown_threshold_values is not None
            ):
                raise ValueError("debt.on_track cannot be combined with debt.drawdown_threshold")
            if not isinstance(self.debt_on_track, OnTrackRule):
                raise ValueError("debt.on_track must be an OnTrackRule")
        if self.expense_ratio is not None:
            validate_non_negative_decimal(
                self.expense_ratio, field="expense_ratio"
            )
        if (
            self.debt_loan_draw_rate is not None
            and self.debt_interest_rate is None
            and self.debt_interest_rate_values is None
            and self.ffr_spread is None
        ):
            raise ValueError(
                "debt.interest_rate is required when debt.loan_draw_rate "
                "is set unless debt.variable_rate supplies a rate; the loan "
                "draw step requires an interest rate to activate"
            )
        self._validate_debt_and_policy_settings()
        self._validate_explicit_configuration_entries()

    @property
    def weight_total(self) -> Decimal:
        """Sum to which allocation weights must add: own money plus loans."""
        return Decimal(1) + sum(
            (loan.amount for loan in self.loans), Decimal(0)
        )

    @property
    def uses_federal_funds_rate(self) -> bool:
        """Whether the study reads the federal funds rate series."""
        return self.ffr_spread is not None or any(
            loan.variable_rate is not None for loan in self.loans
        )

    @property
    def _has_debt_or_ffr_settings(self) -> bool:
        return bool(given_debt_settings(self))

    def _validate_debt_and_policy_settings(self) -> None:
        """Refuse the debt settings that the mode or the policy of the study would ignore."""
        modes: list[str] = []
        if self.explicit_configurations is not None:
            modes.append("allocation_policy.configurations")
        if self.experiments is not None:
            modes.append("experiments")
        if modes:
            ignored: list[str] = []
            if self.debt_interest_rate_values is not None:
                ignored.append("debt.interest_rate")
            if self.debt_borrow_pct_values is not None:
                ignored.append("debt.borrow_pct")
            if self.debt_drawdown_threshold_values is not None:
                ignored.append("debt.drawdown_threshold")
            if ignored:
                raise ValueError(
                    f"{', '.join(ignored)} cannot be lists with "
                    f"{' or '.join(modes)}; a list is ignored there. "
                    "Use a single value instead."
                )

        entries = self.explicit_configurations or ()
        if self.withdrawal_policy_type == "Part49WithdrawalPolicy":
            ignored = []
            if self.debt_borrow_pct is not None or self.debt_borrow_pct_values is not None:
                ignored.append("debt.borrow_pct")
            if (
                self.debt_drawdown_threshold is not None
                or self.debt_drawdown_threshold_values is not None
            ):
                ignored.append("debt.drawdown_threshold")
            if not self.debt_repays:
                ignored.append("debt.repays")
            if self.debt_on_track is not None:
                ignored.append("debt.on_track")
            for index, entry in enumerate(entries):
                if entry.get("borrow_pct") is not None:
                    ignored.append(f"allocation_policy.configurations[{index}].borrow_pct")
                if entry.get("drawdown_threshold") is not None:
                    ignored.append(
                        f"allocation_policy.configurations[{index}].drawdown_threshold"
                    )
            if ignored:
                raise ValueError(
                    "Part49WithdrawalPolicy does not use "
                    + ", ".join(ignored)
                    + ("; remove it." if len(ignored) == 1 else "; remove them.")
                )
        elif self.withdrawal_policy_type == "Part52WithdrawalPolicy":
            if self.debt_loan_draw_rate is not None:
                raise ValueError(
                    "Part52WithdrawalPolicy does not use debt.loan_draw_rate; remove it."
                )
        else:
            ignored = given_debt_settings(self)
            for index, entry in enumerate(entries):
                for name in ("borrow_pct", "drawdown_threshold", "interest_rate"):
                    if entry.get(name) is not None:
                        ignored.append(
                            f"allocation_policy.configurations[{index}].{name}"
                        )
            if ignored:
                raise ValueError(
                    f"{self.withdrawal_policy_type} does not use debt or FFR "
                    "settings: "
                    + ", ".join(ignored)
                    + ("; remove it." if len(ignored) == 1 else "; remove them.")
                )

        if self.ffr_spread is not None:
            conflicts: list[str] = []
            if (
                self.debt_interest_rate is not None
                or self.debt_interest_rate_values is not None
            ):
                conflicts.append("debt.interest_rate")
            if self.debt_interest_rate_is_real:
                conflicts.append("debt.interest_rate_is_real")
            for index, entry in enumerate(entries):
                if entry.get("interest_rate") is not None:
                    conflicts.append(
                        f"allocation_policy.configurations[{index}].interest_rate"
                    )
            if conflicts:
                raise ValueError(
                    "debt.variable_rate cannot be combined with "
                    + ", ".join(conflicts)
                    + "; a variable rate is always nominal and replaces "
                    "fixed interest rates."
                )
        elif self.ffr_inflation_adjustment is not None:
            raise ValueError(
                "debt.variable_rate.inflation_adjustment is ignored without "
                "debt.variable_rate; declare it inside debt.variable_rate "
                "with a reference and spread."
            )

    def _validate_explicit_configuration_entries(self) -> None:
        """Refuse the names that nothing reads from an explicit configuration."""
        for index, entry in enumerate(self.explicit_configurations or ()):
            path = f"allocation_policy.configurations[{index}]"
            for name in ("withdrawal_rate", "horizon_years", "final_value_target"):
                if name in entry:
                    raise ValueError(
                        f"{path}.{name} is overwritten by the study axes; "
                        "remove it from the explicit configuration."
                    )
            raw_type = entry.get("type", self.allocation_policy_type)
            allowed = {
                "type",
                "borrow_pct",
                "drawdown_threshold",
                "interest_rate",
            }
            if raw_type == "GlidepathAllocationPolicy":
                allowed.update({"start_equity", "end_equity", "slope", "mode"})
            else:
                allowed.add("equity_allocation")
            _ensure_known_keys(entry, allowed, path)

    def _validate_loans_combination(self) -> None:
        unsupported: list[str] = []
        if self.allocation_policy_type != "ConstantAllocationPolicy":
            unsupported.append("allocation_policy.type")
        if any(
            entry.get("type", self.allocation_policy_type)
            != "ConstantAllocationPolicy"
            for entry in (self.explicit_configurations or ())
        ):
            unsupported.append("allocation_policy.configurations")
        if self.withdrawal_policy_type != "FixedRealWithdrawalPolicy":
            unsupported.append("withdrawal_policy.type")
        if self._has_debt_or_ffr_settings:
            unsupported.append("debt or FFR settings")
        if self.omy_contribution_amount is not None or any(
            value is not None
            for value in (
                self.omy_equity_weight,
                self.omy_bond_weight,
                self.omy_original_initial_wealth,
                self.omy_duration_months,
            )
        ):
            unsupported.append("omy")
        if (
            self.social_security_monthly_amount is not None
            or self.social_security_start_year is not None
        ):
            unsupported.append("social_security")
        if unsupported:
            raise ValueError(
                "loans cannot be combined with " + ", ".join(unsupported)
            )

    def _validate_weights(self) -> None:
        total = self.weight_total
        if self.allocation_policy_values:
            for index, weight in enumerate(self.allocation_policy_values):
                self._validate_weight(
                    weight, total, field=f"allocation_policy.equity_allocation[{index}]"
                )
        if self.allocation_weights is not None:
            for asset_id, weight in self.allocation_weights:
                self._validate_weight(
                    weight,
                    total,
                    field=f"allocation_policy.allocations[{asset_id!r}]",
                )
            weight_sum = sum(
                (weight for _, weight in self.allocation_weights), Decimal(0)
            )
            if weight_sum != total:
                if not self.loans:
                    hint = (
                        ". To invest borrowed money, declare it under loans"
                        if weight_sum > Decimal(1)
                        else ""
                    )
                    raise ValueError("allocations weights must sum to exactly 1" + hint)
                raise ValueError(
                    "allocations weights must sum to exactly "
                    f"{total} (100% of own money plus the declared loans)"
                )
        for config in self.explicit_configurations or ():
            if (
                config.get("type", self.allocation_policy_type)
                != "ConstantAllocationPolicy"
            ):
                continue
            raw_weight = config.get("equity_allocation")
            if raw_weight is not None:
                weight = _to_decimal(
                    raw_weight,
                    "allocation_policy.configurations equity_allocation must be "
                    "a decimal number",
                )
                self._validate_weight(
                    weight,
                    total,
                    field="allocation_policy.configurations.equity_allocation",
                )

    def _validate_weight(self, weight: Decimal, total: Decimal, *, field: str) -> None:
        if not weight.is_finite() or weight < Decimal(0) or weight > total:
            if not self.loans and weight > Decimal(1):
                raise ValueError(
                    f"{field} must be within [0, 1]. "
                    "To invest borrowed money, declare it under loans"
                )
            raise ValueError(
                f"{field} must be within [0, {total}]"
            )

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> StudyConfiguration:
        """Parse a validated ``StudyConfiguration`` from a raw mapping.

        Raises
        ------
        ValueError
            For any structurally invalid or unsupported study declaration,
            including any leftover v0.5 ``parameters`` / ``window_years`` /
            ``cohorts.type`` keys, removed ``legacy_mode`` / ``compatibility``
            keys, or ambiguous simultaneous use of ``configurations`` and
            axis-based policy parameters.
        """
        metadata = data.get("metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError("metadata must be a mapping")
        _ensure_known_keys(metadata, {"name", "description", "version"}, "metadata")

        removed_keys = tuple(
            key for key in ("legacy_mode", "compatibility") if key in data
        )
        if removed_keys:
            raise ValueError(
                f"{', '.join(removed_keys)} is no longer supported; configure "
                "FFR behaviour with dataset.projection.ffr.policy"
            )

        projection_config = _parse_dataset_configuration(data)

        if "parameters" in data:
            raise ValueError(
                "parameters is no longer supported; declare values under "
                "allocation_policy.equity_allocation, withdrawal_policy.withdrawal_rate, "
                "and cohorts.horizon_years"
            )
        _ensure_known_keys(
            data,
            {
                "metadata",
                "dataset",
                "cohorts",
                "allocation_policy",
                "withdrawal_policy",
                "experiments",
                "final_value_target",
                "expense_ratio",
                "omy",
                "social_security",
                "debt",
                "loans",
            },
            "the study",
        )

        # Section order fixes which error is reported when several apply.
        cohorts = _parse_cohorts_section(data)
        allocation = _parse_allocation_section(data)
        withdrawal = _parse_withdrawal_section(data)
        expense_ratio = _parse_optional_decimal_scalar(data, "expense_ratio")
        omy = _parse_omy_section(data)
        social_security = _parse_social_security_section(data)
        debt = _parse_debt_section(data)
        loans = _parse_loans(data)

        return cls(
            name=str(metadata.get("name", "Unnamed Study")),
            description=str(metadata.get("description", "")),
            version=str(metadata.get("version", "")),
            projection_config=projection_config,
            expense_ratio=expense_ratio,
            **vars(cohorts),
            **vars(allocation),
            **vars(withdrawal),
            **vars(omy),
            **vars(social_security),
            **vars(debt),
            loans=loans,
        )


    def to_mapping(self) -> dict[str, Any]:
        """Return the study mapping of this configuration, the inverse of ``from_mapping``.

        Numbers stay ``Decimal`` and dates stay ``date``; a writer of study files converts
        them. Settings that have their default may be left out.
        """
        data: dict[str, Any] = {
            "metadata": {
                "name": self.name,
                "description": self.description,
                "version": self.version,
            }
        }
        if self.projection_config is not None:
            data["dataset"] = _dataset_mapping(self.projection_config)
        data["cohorts"] = _present(
            horizon_years=list(self.horizon_years),
            cohort_horizon_years=self.cohort_horizon_years,
            start_date=self.cohort_start_date,
            end_date=self.cohort_end_date,
        )
        data["allocation_policy"] = _present(
            type=self.allocation_policy_type,
            equity_allocation=list(self.allocation_policy_values) or None,
            allocations=None
            if self.allocation_weights is None
            else dict(self.allocation_weights),
            start_equity=_list_or_none(self.glidepath_start_values),
            end_equity=_list_or_none(self.glidepath_end_values),
            slope=_list_or_none(self.glidepath_slope_values),
            mode=_list_or_none(self.glidepath_mode_values),
            configurations=None
            if self.explicit_configurations is None
            else [dict(entry) for entry in self.explicit_configurations],
        )
        # With experiments, the rates and the targets are theirs.
        data["withdrawal_policy"] = _present(
            type=self.withdrawal_policy_type,
            frequency=None
            if self.withdrawal_frequency is WithdrawalFrequency.MONTHLY
            else self.withdrawal_frequency.value,
            withdrawal_rate=list(self.withdrawal_policy_values)
            if self.experiments is None
            else None,
        )
        if self.experiments is not None:
            data["experiments"] = [
                {item.name: getattr(experiment, item.name) for item in fields(experiment)}
                for experiment in self.experiments
            ]
        data |= _present(
            final_value_target=_list_or_none(self.final_value_target_values),
            expense_ratio=self.expense_ratio,
        )
        if self.omy_contribution_amount is not None:
            data["omy"] = {
                "contribution_amount": self.omy_contribution_amount,
                "equity_weight": self.omy_equity_weight,
                "bond_weight": self.omy_bond_weight,
                "original_initial_wealth": self.omy_original_initial_wealth,
                "duration_months": self.omy_duration_months,
            }
        if self.social_security_monthly_amount is not None:
            data["social_security"] = {
                "monthly_amount": self.social_security_monthly_amount,
                "start_year": self.social_security_start_year,
            }
        if debt := self._debt_mapping():
            data["debt"] = debt
        if self.loans:
            data["loans"] = [_loan_mapping(loan) for loan in self.loans]
        return data

    def _debt_mapping(self) -> dict[str, Any]:
        debt = _present(
            interest_rate=_scalar_or_list(
                self.debt_interest_rate, self.debt_interest_rate_values
            ),
            borrow_pct=_scalar_or_list(self.debt_borrow_pct, self.debt_borrow_pct_values),
            drawdown_threshold=_scalar_or_list(
                self.debt_drawdown_threshold, self.debt_drawdown_threshold_values
            ),
            ltv_limit=self.debt_ltv_limit,
            loan_draw_rate=self.debt_loan_draw_rate,
        )
        if not self.debt_ltv_enforcement:
            debt["ltv_enforcement"] = False
        if not self.debt_ltv_is_failure:
            debt["ltv_is_failure"] = False
        if not self.debt_repays:
            debt["repays"] = False
        if self.debt_interest_rate_is_real:
            debt["interest_rate_is_real"] = True
        if self.debt_on_track is not None:
            # In the order of the names, as a stored definition has them.
            debt["on_track"] = {
                name: getattr(self.debt_on_track, name)
                for name in sorted(item.name for item in fields(self.debt_on_track))
            }
        if self.ffr_spread is not None:
            debt["variable_rate"] = _present(
                reference=ReferenceRate.FEDERAL_FUNDS.value,
                spread=self.ffr_spread,
                inflation_adjustment=self.ffr_inflation_adjustment,
            )
        return debt


def _present(**settings: Any) -> dict[str, Any]:
    """Keep the settings that have a value, in their order."""
    return {name: value for name, value in settings.items() if value is not None}


def _list_or_none(values: tuple[Any, ...] | None) -> list[Any] | None:
    return None if values is None else list(values)


def _scalar_or_list(
    scalar: Decimal | None, values: tuple[Decimal, ...] | None
) -> Decimal | list[Decimal] | None:
    return scalar if values is None else list(values)


def _dataset_mapping(projection: ProjectionConfig) -> dict[str, Any]:
    return _present(
        historical_data_cutoff=projection.historical_data_cutoff,
        projection=_present(
            end_date=projection.end_date,
            phase_months=projection.phase_months,
            equity={
                "annual_real_return": projection.equity_annual,
                "annual_real_return_after": projection.equity_annual_after,
            },
            bonds={
                "annual_real_return": projection.bond_annual,
                "annual_real_return_after": projection.bond_annual_after,
            },
            inflation={
                "mode": projection.inflation.mode,
                "annual_rate": projection.inflation.annual_rate,
            },
            ffr=_present(
                policy=projection.ffr.mode, constant_rate=projection.ffr.constant_rate
            ),
        ),
    )


def _loan_mapping(loan: InvestmentLoan) -> dict[str, Any]:
    # In the order of the names, as a stored definition has them.
    entry = {name: getattr(loan, name) for name in sorted(_LOAN_KEYS)}
    entry["repayment"] = loan.repayment.value
    if loan.variable_rate is not None:
        entry["variable_rate"] = {
            "reference": loan.variable_rate.reference.value,
            "spread": loan.variable_rate.spread,
        }
    return _present(**entry)


@dataclass(frozen=True)
class _CohortsSection:
    """Cohort horizons and start-date bounds."""

    horizon_years: tuple[int, ...]
    cohort_horizon_years: int | None
    cohort_start_date: date | None
    cohort_end_date: date | None


def _parse_cohorts_section(data: dict[str, Any]) -> _CohortsSection:
    """Parse and validate the cohorts part of the study mapping."""
    cohorts = data.get("cohorts")
    if not isinstance(cohorts, dict):
        raise ValueError("cohorts must be a mapping")
    if "type" in cohorts:
        raise ValueError(
            "cohorts.type is no longer supported; cohorts are generated as "
            "rolling monthly windows from cohorts.horizon_years"
        )
    if "window_years" in cohorts:
        raise ValueError(
            "cohorts.window_years is no longer supported; declare cohorts.horizon_years"
        )
    _ensure_known_keys(
        cohorts,
        {"horizon_years", "cohort_horizon_years", "start_date", "end_date"},
        "cohorts",
    )
    horizon_years = _parse_horizon_years(cohorts)

    # Parse optional cohort_horizon_years (for studies like Part 49 that use
    # a fixed cohort set determined by a longer horizon than the simulation)
    cohort_horizon_years = cohorts.get("cohort_horizon_years")

    cohort_start_date = _parse_optional_date(cohorts, "start_date")
    cohort_end_date = _parse_optional_date(cohorts, "end_date")
    if (
        cohort_start_date is not None
        and cohort_end_date is not None
        and cohort_start_date > cohort_end_date
    ):
        raise ValueError(
            "cohorts.start_date must not be after cohorts.end_date "
            f"({cohort_start_date} > {cohort_end_date})"
        )

    return _CohortsSection(
        horizon_years=horizon_years,
        cohort_horizon_years=cohort_horizon_years,
        cohort_start_date=cohort_start_date,
        cohort_end_date=cohort_end_date,
    )


@dataclass(frozen=True)
class _AllocationSection:
    """Allocation policy type and its values."""

    allocation_policy_type: str
    allocation_policy_values: tuple[Decimal, ...]
    allocation_weights: tuple[tuple[str, Decimal], ...] | None
    glidepath_start_values: tuple[Decimal, ...] | None
    glidepath_end_values: tuple[Decimal, ...] | None
    glidepath_slope_values: tuple[Decimal, ...] | None
    glidepath_mode_values: tuple[str, ...] | None
    explicit_configurations: tuple[dict[str, Any], ...] | None


def _validate_explicit_allocation_entry(
    entry: dict[str, Any],
    index: int,
    default_type: str,
) -> None:
    """Validate one explicit policy configuration entry."""
    path = f"allocation_policy.configurations[{index}]"
    raw_type = entry.get("type", default_type)
    if not isinstance(raw_type, str):
        raise ValueError(f"{path}.type must be a string")
    try:
        policy_type = AllocationPolicyType.from_yaml_name(raw_type)
    except ValueError as exc:
        raise ValueError(
            f"{path} has unsupported allocation policy type {raw_type!r}"
        ) from exc
    required = (
        ("start_equity", "end_equity", "slope", "mode")
        if policy_type is AllocationPolicyType.GLIDEPATH
        else ("equity_allocation",)
    )
    missing = [name for name in required if entry.get(name) is None]
    if missing:
        raise ValueError(
            f"{path} is missing required parameter(s) for {raw_type}: "
            + ", ".join(missing)
        )


def _parse_allocation_section(data: dict[str, Any]) -> _AllocationSection:
    """Parse and validate the allocation part of the study mapping."""
    allocation_policy = data.get("allocation_policy")
    if not isinstance(allocation_policy, dict):
        raise ValueError("allocation_policy must be a mapping")
    allocation_policy_type = allocation_policy.get("type")
    if not isinstance(allocation_policy_type, str):
        raise ValueError("allocation_policy.type must be a string")
    allocation_policy_enum = AllocationPolicyType.from_yaml_name(allocation_policy_type)
    if (
        allocation_policy_enum is AllocationPolicyType.GLIDEPATH
        and "allocations" in allocation_policy
    ):
        raise ValueError(
            "allocation_policy.allocations is only supported for "
            "ConstantAllocationPolicy"
        )
    allowed_allocation_keys = {"type", "configurations"}
    if allocation_policy_enum is AllocationPolicyType.GLIDEPATH:
        allowed_allocation_keys.update(
            {"start_equity", "end_equity", "slope", "mode"}
        )
    else:
        allowed_allocation_keys.update({"equity_allocation", "allocations"})
    _ensure_known_keys(allocation_policy, allowed_allocation_keys, "allocation_policy")

    allocation_policy_values: tuple[Decimal, ...] = ()
    allocation_weights: tuple[tuple[str, Decimal], ...] | None = None
    glidepath_start_values: tuple[Decimal, ...] | None = None
    glidepath_end_values: tuple[Decimal, ...] | None = None
    glidepath_slope_values: tuple[Decimal, ...] | None = None
    glidepath_mode_values: tuple[str, ...] | None = None
    explicit_configurations: tuple[dict[str, Any], ...] | None = None

    raw_configurations = allocation_policy.get("configurations")
    has_axis_arrays = False

    if allocation_policy_enum is AllocationPolicyType.GLIDEPATH:
        glidepath_start_values = _parse_optional_decimal_array(
            allocation_policy,
            "start_equity",
            field="allocation_policy.start_equity",
        )
        glidepath_end_values = _parse_optional_decimal_array(
            allocation_policy,
            "end_equity",
            field="allocation_policy.end_equity",
        )
        glidepath_slope_values = _parse_optional_decimal_array(
            allocation_policy,
            "slope",
            field="allocation_policy.slope",
        )
        glidepath_mode_values = _parse_optional_string_array(
            allocation_policy, "mode"
        )
        has_axis_arrays = any(
            v is not None
            for v in (
                glidepath_start_values,
                glidepath_end_values,
                glidepath_slope_values,
                glidepath_mode_values,
            )
        )
    else:
        if "allocations" in allocation_policy:
            allocation_weights = _parse_allocation_weights(
                allocation_policy["allocations"]
            )
        allocation_policy_values = _parse_optional_decimal_array(
            allocation_policy,
            "equity_allocation",
            field="allocation_policy.equity_allocation",
        ) or ()
        if allocation_weights is not None and allocation_policy_values:
            raise ValueError(
                "allocation_policy.allocations and allocation_policy."
                "equity_allocation are mutually exclusive"
            )
        has_axis_arrays = (
            bool(allocation_policy.get("equity_allocation"))
            or allocation_weights is not None
        )

    if raw_configurations is not None:
        if has_axis_arrays:
            raise ValueError(
                "allocation_policy.configurations and axis-based policy "
                "parameters are mutually exclusive; use one or the other, "
                "not both"
            )
        if not isinstance(raw_configurations, list) or not raw_configurations:
            raise ValueError(
                "allocation_policy.configurations must be a non-empty list "
                "of parameter dictionaries"
            )
        parsed_configs: list[dict[str, Any]] = []
        for i, entry in enumerate(raw_configurations):
            if not isinstance(entry, dict):
                raise ValueError(
                    f"allocation_policy.configurations[{i}] must be a mapping"
                )
            _validate_explicit_allocation_entry(
                entry, i, allocation_policy_type
            )
            parsed_configs.append(entry)
        explicit_configurations = tuple(parsed_configs)
    elif allocation_policy_enum is AllocationPolicyType.GLIDEPATH:
        if glidepath_start_values is None:
            raise ValueError(
                "allocation_policy.start_equity is required for "
                "GlidepathAllocationPolicy"
            )
        if glidepath_end_values is None:
            raise ValueError(
                "allocation_policy.end_equity is required for "
                "GlidepathAllocationPolicy"
            )
        if glidepath_slope_values is None:
            raise ValueError(
                "allocation_policy.slope is required for "
                "GlidepathAllocationPolicy"
            )
        if glidepath_mode_values is None:
            raise ValueError(
                "allocation_policy.mode is required for "
                "GlidepathAllocationPolicy"
            )

    return _AllocationSection(
        allocation_policy_type=allocation_policy_type,
        allocation_policy_values=allocation_policy_values,
        allocation_weights=allocation_weights,
        glidepath_start_values=glidepath_start_values,
        glidepath_end_values=glidepath_end_values,
        glidepath_slope_values=glidepath_slope_values,
        glidepath_mode_values=glidepath_mode_values,
        explicit_configurations=explicit_configurations,
    )


@dataclass(frozen=True)
class _WithdrawalSection:
    """Withdrawal policy, explicit experiments, and final-value targets."""

    withdrawal_policy_type: str
    withdrawal_policy_values: tuple[Decimal, ...]
    withdrawal_frequency: WithdrawalFrequency
    experiments: tuple[StudyExperiment, ...] | None
    final_value_target_values: tuple[Decimal, ...] | None


def _parse_withdrawal_section(data: dict[str, Any]) -> _WithdrawalSection:
    """Parse and validate the withdrawal part of the study mapping."""
    withdrawal_policy = data.get("withdrawal_policy")
    if not isinstance(withdrawal_policy, dict):
        raise ValueError("withdrawal_policy must be a mapping")
    withdrawal_policy_type = withdrawal_policy.get("type")
    if not isinstance(withdrawal_policy_type, str):
        raise ValueError("withdrawal_policy.type must be a string")
    WithdrawalPolicyType.from_yaml_name(withdrawal_policy_type)
    _ensure_known_keys(
        withdrawal_policy,
        {"type", "withdrawal_rate", "frequency"},
        "withdrawal_policy",
    )
    experiments = _parse_experiments(data)
    if experiments is None:
        withdrawal_policy_values = _parse_decimal_values(
            withdrawal_policy,
            "withdrawal_rate",
            field="withdrawal_policy.withdrawal_rate",
        )
        for index, value in enumerate(withdrawal_policy_values):
            validate_non_negative_decimal(
                value,
                field=f"withdrawal_policy.withdrawal_rate[{index}]",
            )
        final_value_target_values = _parse_optional_decimal_array(
            data, "final_value_target"
        )
    else:
        if "withdrawal_rate" in withdrawal_policy:
            raise ValueError(
                "withdrawal_policy.withdrawal_rate must not be combined with "
                "explicit experiments; declare each rate in experiments"
            )
        if "final_value_target" in data:
            raise ValueError(
                "final_value_target must not be combined with explicit "
                "experiments; declare each target in experiments"
            )
        withdrawal_policy_values = tuple(
            dict.fromkeys(experiment.withdrawal_rate for experiment in experiments)
        )
        final_value_target_values = None
    withdrawal_frequency = _parse_withdrawal_frequency(
        withdrawal_policy.get("frequency", "monthly")
    )

    return _WithdrawalSection(
        withdrawal_policy_type=withdrawal_policy_type,
        withdrawal_policy_values=withdrawal_policy_values,
        withdrawal_frequency=withdrawal_frequency,
        experiments=experiments,
        final_value_target_values=final_value_target_values,
    )


@dataclass(frozen=True)
class _OmySection:
    """One-more-year contribution settings."""

    omy_contribution_amount: Decimal | None
    omy_equity_weight: Decimal | None
    omy_bond_weight: Decimal | None
    omy_original_initial_wealth: Decimal | None
    omy_duration_months: int | None


def _parse_omy_section(data: dict[str, Any]) -> _OmySection:
    """Parse and validate the omy part of the study mapping."""
    omy_data = data.get("omy")
    omy_contribution_amount: Decimal | None = None
    omy_equity_weight: Decimal | None = None
    omy_bond_weight: Decimal | None = None
    omy_original_initial_wealth: Decimal | None = None
    omy_duration_months: int | None = None
    if omy_data is not None:
        if not isinstance(omy_data, dict):
            raise ValueError("omy must be a mapping")
        _ensure_known_keys(
            omy_data,
            {
                "contribution_amount",
                "equity_weight",
                "bond_weight",
                "original_initial_wealth",
                "duration_months",
            },
            "omy",
        )
        if "duration_months" in omy_data:
            raw_duration = omy_data["duration_months"]
            if (
                isinstance(raw_duration, bool)
                or not isinstance(raw_duration, int)
                or raw_duration <= 0
            ):
                raise ValueError("omy.duration_months must be a positive integer")
            omy_duration_months = raw_duration
        omy_contribution_amount = _parse_optional_decimal_scalar(
            omy_data,
            "contribution_amount",
            field="omy.contribution_amount",
        )
        omy_equity_weight = _parse_optional_decimal_scalar(
            omy_data,
            "equity_weight",
            field="omy.equity_weight",
        )
        omy_bond_weight = _parse_optional_decimal_scalar(
            omy_data,
            "bond_weight",
            field="omy.bond_weight",
        )
        omy_original_initial_wealth = _parse_optional_decimal_scalar(
            omy_data,
            "original_initial_wealth",
            field="omy.original_initial_wealth",
        )
        if all(
            value is None
            for value in (
                omy_contribution_amount,
                omy_equity_weight,
                omy_bond_weight,
                omy_original_initial_wealth,
            )
        ):
            raise ValueError(
                "omy must declare contribution_amount, equity_weight, "
                "bond_weight, and original_initial_wealth"
            )
        if omy_duration_months is None:
            omy_duration_months = 12

    return _OmySection(
        omy_contribution_amount=omy_contribution_amount,
        omy_equity_weight=omy_equity_weight,
        omy_bond_weight=omy_bond_weight,
        omy_original_initial_wealth=omy_original_initial_wealth,
        omy_duration_months=omy_duration_months,
    )


@dataclass(frozen=True)
class _SocialSecuritySection:
    """Social Security external-income settings."""

    social_security_monthly_amount: Decimal | None
    social_security_start_year: int | None


def _parse_social_security_section(
    data: dict[str, Any],
) -> _SocialSecuritySection:
    """Parse and validate the social_security section."""
    raw = data.get("social_security")
    if raw is None:
        return _SocialSecuritySection(
            social_security_monthly_amount=None,
            social_security_start_year=None,
        )
    if not isinstance(raw, dict):
        raise ValueError("social_security must be a mapping")
    _ensure_known_keys(
        raw, {"monthly_amount", "start_year"}, "social_security"
    )
    if "monthly_amount" not in raw or "start_year" not in raw:
        raise ValueError(
            "social_security.monthly_amount and social_security.start_year "
            "are both required"
        )

    amount = _to_decimal(
        raw["monthly_amount"],
        "social_security.monthly_amount must be a valid decimal number",
    )
    if amount <= 0:
        raise ValueError("social_security.monthly_amount must be positive")

    start_year = raw["start_year"]
    if (
        isinstance(start_year, bool)
        or not isinstance(start_year, int)
        or start_year < 1
    ):
        raise ValueError(
            "social_security.start_year must be an integer at least 1"
        )

    return _SocialSecuritySection(
        social_security_monthly_amount=amount,
        social_security_start_year=start_year,
    )


@dataclass(frozen=True)
class _DebtSection:
    """Leverage (Part 49), timing-leverage (Part 52), and FFR settings."""

    debt_interest_rate: Decimal | None
    debt_interest_rate_values: tuple[Decimal, ...] | None
    debt_interest_rate_is_real: bool
    debt_ltv_limit: Decimal | None
    debt_ltv_enforcement: bool
    debt_ltv_is_failure: bool
    debt_loan_draw_rate: Decimal | None
    debt_borrow_pct: Decimal | None
    debt_borrow_pct_values: tuple[Decimal, ...] | None
    debt_drawdown_threshold: Decimal | None
    debt_drawdown_threshold_values: tuple[Decimal, ...] | None
    debt_repays: bool
    debt_on_track: OnTrackRule | None
    ffr_spread: Decimal | None
    ffr_inflation_adjustment: Decimal | None


def _parse_debt_section(data: dict[str, Any]) -> _DebtSection:
    """Parse and validate the debt part of the study mapping."""
    debt_data = data.get("debt")
    debt_interest_rate: Decimal | None = None
    debt_interest_rate_values: tuple[Decimal, ...] | None = None
    debt_interest_rate_is_real: bool = False
    debt_ltv_limit: Decimal | None = None
    debt_ltv_enforcement: bool = True
    debt_ltv_is_failure: bool = True
    debt_loan_draw_rate: Decimal | None = None
    # Part 52 timing-leverage parameters
    debt_borrow_pct: Decimal | None = None
    debt_borrow_pct_values: tuple[Decimal, ...] | None = None
    debt_drawdown_threshold: Decimal | None = None
    debt_drawdown_threshold_values: tuple[Decimal, ...] | None = None
    debt_repays = True
    debt_on_track: OnTrackRule | None = None
    # S6.2 FFR integration parameters
    ffr_spread: Decimal | None = None
    ffr_inflation_adjustment: Decimal | None = None
    if debt_data is not None:
        if not isinstance(debt_data, dict):
            raise ValueError("debt must be a mapping")
        _ensure_known_keys(
            debt_data,
            {
                "interest_rate",
                "ltv_limit",
                "ltv_enforcement",
                "ltv_is_failure",
                "loan_draw_rate",
                "interest_rate_is_real",
                "borrow_pct",
                "drawdown_threshold",
                "repays",
                "on_track",
                "variable_rate",
                "ffr",
            },
            "debt",
        )
        (
            debt_interest_rate,
            debt_interest_rate_values,
        ) = _parse_debt_scalar_or_values(
            debt_data,
            "interest_rate",
            list_validator=validate_non_negative_decimal,
        )
        debt_ltv_limit = _parse_optional_decimal_scalar(
            debt_data,
            "ltv_limit",
            field="debt.ltv_limit",
        )
        debt_ltv_enforcement = debt_data.get("ltv_enforcement", True)
        if not isinstance(debt_ltv_enforcement, bool):
            raise ValueError("debt.ltv_enforcement must be a boolean")
        debt_ltv_is_failure = debt_data.get("ltv_is_failure", True)
        if not isinstance(debt_ltv_is_failure, bool):
            raise ValueError("debt.ltv_is_failure must be a boolean")
        debt_loan_draw_rate = _parse_optional_decimal_scalar(
            debt_data,
            "loan_draw_rate",
            field="debt.loan_draw_rate",
        )
        debt_interest_rate_is_real = debt_data.get("interest_rate_is_real", False)
        if not isinstance(debt_interest_rate_is_real, bool):
            raise ValueError("debt.interest_rate_is_real must be a boolean")
        (
            debt_borrow_pct,
            debt_borrow_pct_values,
        ) = _parse_debt_scalar_or_values(
            debt_data,
            "borrow_pct",
            list_validator=validate_borrow_pct,
            scalar_validator=validate_borrow_pct,
        )
        (
            debt_drawdown_threshold,
            debt_drawdown_threshold_values,
        ) = _parse_debt_scalar_or_values(
            debt_data,
            "drawdown_threshold",
            list_validator=validate_unit_interval_decimal,
        )
        debt_repays = debt_data.get("repays", True)
        if not isinstance(debt_repays, bool):
            raise ValueError("debt.repays must be a boolean")
        raw_on_track = debt_data.get("on_track")
        if raw_on_track is not None:
            if not isinstance(raw_on_track, dict):
                raise ValueError("debt.on_track must be a mapping")
            unknown = set(raw_on_track) - {
                "portfolio_return",
                "loan_rate",
                "final_value_target",
            }
            if unknown:
                raise ValueError(
                    "Unknown debt.on_track keys: "
                    + ", ".join(sorted(str(key) for key in unknown))
                )
            values = {
                key: _to_decimal(value, f"debt.on_track.{key} must be a valid decimal number")
                for key, value in raw_on_track.items()
            }
            debt_on_track = OnTrackRule(**values)
            if debt_drawdown_threshold is not None or debt_drawdown_threshold_values is not None:
                raise ValueError("debt.on_track cannot be combined with debt.drawdown_threshold")

        if "ffr" in debt_data:
            raise ValueError(
                "debt.ffr is no longer supported; use debt.variable_rate with "
                "reference and spread"
            )
        if "variable_rate" in debt_data:
            raw_rate = debt_data["variable_rate"]
            ffr_spread = _parse_variable_rate(
                raw_rate, "debt.variable_rate", "inflation_adjustment"
            ).spread
            if raw_rate.get("inflation_adjustment") is not None:
                ffr_inflation_adjustment = _to_decimal(
                    raw_rate["inflation_adjustment"],
                    "debt.variable_rate.inflation_adjustment must be a valid decimal number",
                )

    return _DebtSection(
        debt_interest_rate=debt_interest_rate,
        debt_interest_rate_values=debt_interest_rate_values,
        debt_interest_rate_is_real=debt_interest_rate_is_real,
        debt_ltv_limit=debt_ltv_limit,
        debt_ltv_enforcement=debt_ltv_enforcement,
        debt_ltv_is_failure=debt_ltv_is_failure,
        debt_loan_draw_rate=debt_loan_draw_rate,
        debt_borrow_pct=debt_borrow_pct,
        debt_borrow_pct_values=debt_borrow_pct_values,
        debt_drawdown_threshold=debt_drawdown_threshold,
        debt_drawdown_threshold_values=debt_drawdown_threshold_values,
        debt_repays=debt_repays,
        debt_on_track=debt_on_track,
        ffr_spread=ffr_spread,
        ffr_inflation_adjustment=ffr_inflation_adjustment,
    )


def _parse_horizon_years(cohorts: dict[str, Any]) -> tuple[int, ...]:
    """Read the horizon array. ``StudyConfiguration`` checks its values."""
    raw_values = cohorts.get("horizon_years")
    if not isinstance(raw_values, list):
        raise ValueError(
            "cohorts.horizon_years must be a non-empty list of positive integers"
        )
    return tuple(raw_values)


@dataclass(frozen=True)
class OmyStudyConfiguration:
    """Configuration for a Part 42 OMY study.

    Parameters
    ----------
    base_config :
        The base study configuration (dataset, withdrawal, horizon, etc.).
    contribution_amount :
        Monthly contribution amount (constant real).
    equity_weight :
        Target equity allocation weight for accumulation.
    bond_weight :
        Target bond allocation weight for accumulation.
    original_initial_wealth :
        The pre-accumulation initial wealth ($2M for Part 42).
    fv_target_fraction :
        Final-value target as a fraction of original_initial_wealth.
    omy_duration_months :
        Number of accumulation months consumed from the fixed total horizon.
    withdrawal_base :
        Optional explicit fixed-real withdrawal base. When None, each execution
        family preserves its existing default; generic OMY studies are not
        implicitly changed.
    """

    base_config: StudyConfiguration
    contribution_amount: Money
    equity_weight: Decimal
    bond_weight: Decimal
    original_initial_wealth: Money
    fv_target_fraction: Decimal
    omy_duration_months: int = 12
    withdrawal_base: Money | None = None

    def __post_init__(self) -> None:
        if self.omy_duration_months < 1:
            raise ValueError("OmyStudyConfiguration.omy_duration_months must be positive")
        if self.withdrawal_base is not None:
            if not isinstance(self.withdrawal_base, Money):
                raise TypeError(
                    "OmyStudyConfiguration.withdrawal_base must be a Money instance or None"
                )
            if self.withdrawal_base.amount <= 0:
                raise ValueError(
                    "OmyStudyConfiguration.withdrawal_base must be positive"
                )
            if self.withdrawal_base.currency != self.original_initial_wealth.currency:
                raise ValueError(
                    "OmyStudyConfiguration.withdrawal_base currency must match "
                    "original_initial_wealth"
                )
