"""The ten scenarios of Part 42, each one as a normal study."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from fbf.core.domain.model.money import Currency, Money
from fbf.core.study.configuration import StudyConfiguration
from tests.support.yaml import load_yaml

INITIAL_WEALTH = Money(Decimal(2000000), Currency.EUR)
CONTRIBUTION = Decimal(5000)
PENSION = Decimal(3000)
PENSION_START_YEAR = 31
_ARTICLE_STUDY = Path("examples/studies/ern_part42_2020.yaml")


@dataclass(frozen=True)
class Scenario:
    """75% equity and a fixed horizon that includes the months of extra work."""

    id: str
    horizon_years: int
    omy_months: int  # 0: retirement starts at once
    contribution: Decimal
    pension: bool
    final_value_target: Decimal


def _scenario(
    id: str, years: int, omy_months: int = 0, contributes: bool = False, pension: bool = False
) -> Scenario:
    # The article keeps 25% of the initial wealth after 30 years and nothing after 50.
    return Scenario(
        id,
        years,
        omy_months,
        CONTRIBUTION if contributes else Decimal(0),
        pension,
        Decimal("0.25") if years == 30 else Decimal("0.0"),
    )


# In the order of the columns of table 05 of the article.
SCENARIOS = (
    _scenario("A", 30),
    _scenario("B", 30, 12),
    _scenario("C", 30, 12, contributes=True),
    _scenario("D", 50),
    _scenario("E_delay", 50, 12),
    _scenario("E_contrib", 50, 12, contributes=True),
    _scenario("F_baseline", 50, pension=True),
    _scenario("F_delay", 50, 12, pension=True),
    _scenario("F_contrib", 50, 12, contributes=True, pension=True),
    _scenario("G_2yr", 50, 24, contributes=True, pension=True),
)


def study_document(
    scenario: Scenario,
    withdrawal_rates: tuple[Decimal, ...] = (Decimal("0.04"),),
    *,
    article_data: bool = False,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict[str, Any]:
    """Return the study as a YAML file declares it.

    ``article_data`` takes the data and the 1,739 cohorts of ``ern_part42_2020.yaml``.
    """
    cohorts: dict[str, Any] = {"horizon_years": [scenario.horizon_years]}
    document: dict[str, Any] = {
        "metadata": {"name": f"ERN Part 42, scenario {scenario.id}", "version": "1"},
        "allocation_policy": {
            "type": "ConstantAllocationPolicy",
            "equity_allocation": [0.75],
        },
        "withdrawal_policy": {
            "type": "FixedRealWithdrawalPolicy",
            "withdrawal_rate": [str(rate) for rate in withdrawal_rates],
        },
        "cohorts": cohorts,
        "final_value_target": [str(scenario.final_value_target)],
        "expense_ratio": "0.0005",
    }
    if article_data:
        article = load_yaml(_ARTICLE_STUDY)
        cohorts |= {key: article["cohorts"][key] for key in ("start_date", "end_date")}
        document["dataset"] = article["dataset"]
    if start_date is not None:
        cohorts["start_date"] = start_date.isoformat()
    if end_date is not None:
        cohorts["end_date"] = end_date.isoformat()
    if scenario.omy_months:
        document["omy"] = {
            "contribution_amount": str(scenario.contribution),
            "equity_weight": "0.75",
            "bond_weight": "0.25",
            "original_initial_wealth": str(INITIAL_WEALTH.amount),
            "duration_months": scenario.omy_months,
        }
    if scenario.pension:
        document["social_security"] = {
            "monthly_amount": str(PENSION),
            "start_year": PENSION_START_YEAR,
        }
    return document


def study_configuration(
    scenario: Scenario,
    withdrawal_rates: tuple[Decimal, ...] = (Decimal("0.04"),),
    **options: Any,
) -> StudyConfiguration:
    return StudyConfiguration.from_mapping(
        study_document(scenario, withdrawal_rates, **options)
    )
