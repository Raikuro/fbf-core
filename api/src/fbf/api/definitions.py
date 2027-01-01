"""A study as JSON, which the clients write and show, to a definition of Core and back (D014)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from fbf.core import StudyConfiguration, StudyDefinition
from fbf.core.domain import Currency, Money

# The rates of a search, from 0 to 10 % in steps of 0.001: D048 of fbf-core has the reasons.
_SEARCH_RATES = tuple(Decimal(step).scaleb(-3) for step in range(101))


class SearchWithExperiments(ValueError):
    """A search was asked of a study that fixes its rates."""

    def __init__(self) -> None:
        super().__init__(
            "optimize replaces the withdrawal rates, and this study fixes one in each of its "
            "experiments"
        )


def definition_text(study: dict[str, Any], initial_wealth: str, search_rates: bool) -> str:
    """Return the canonical text of a study mapping with a capital in EUR.

    With ``search_rates``, the withdrawal rates of the study are replaced by those of a search.
    Raises what Core raises when it refuses the study.
    """
    config = StudyConfiguration.from_mapping(study)
    if search_rates:
        if config.experiments is not None:
            raise SearchWithExperiments
        config = replace(config, withdrawal_policy_values=_SEARCH_RATES)
    try:
        capital = Decimal(initial_wealth)
    except InvalidOperation:
        raise ValueError("initial_wealth: must be a number above 0") from None
    return StudyDefinition(config, Money(capital, Currency.EUR)).to_text()


def study_mapping(definition: StudyDefinition) -> dict[str, Any]:
    """Return the study of a definition as JSON holds it: decimals and dates are texts.

    The definition must come from ``StudyDefinition.from_text``, whose decimals are short.
    """
    mapping: dict[str, Any] = _plain(definition.config.to_mapping())
    return mapping


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    return value
