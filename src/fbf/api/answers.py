"""The JSON of the answers: its types, which describe them in ``/docs``, and how to build it.

Money and other Decimals are strings. Times are ISO 8601 with a time zone.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, TypedDict

from fbf.api.runs import (
    ConfigurationSummary,
    ParameterValue,
    Run,
    RunState,
    RunSummary,
    parameter_value,
)
from fbf.core import HighestRate, UnitOutcome
from fbf.core.domain import Currency, Money


class ErrorDetail(TypedDict):
    code: str
    message: str


class ErrorAnswer(TypedDict):
    error: ErrorDetail


class HealthAnswer(TypedDict):
    version: str
    core_version: str
    supervisor_running: bool


class DefinitionAnswer(TypedDict):
    definition: str
    definition_hash: str
    study_name: str
    configurations: int
    study: dict[str, Any]


class RunStudyAnswer(TypedDict):
    study: dict[str, Any]
    initial_wealth: str


class FileAnswer(TypedDict):
    sha256: str


class EstimateAnswer(TypedDict):
    study_name: str
    simulations: int
    run_bytes: int
    batch_units: int
    batch_bytes: int
    batches: int
    workers: int


class MemoryAnswer(TypedDict):
    units: int
    run_bytes: int
    batch_units: int
    batch_bytes: int


class RunAnswer(TypedDict):
    uuid: str
    study_name: str
    definition_hash: str
    data_hash: str
    core_version: str
    state: RunState
    units: int
    batches_total: int
    batches_completed: int
    estimate: MemoryAnswer
    workers: int
    created_at: str
    started_at: str | None
    finished_at: str | None
    error: str | None


class RunPageAnswer(TypedDict):
    runs: list[RunAnswer]
    next: str | None


class ConfigurationAnswer(TypedDict):
    configuration_index: int
    parameters: dict[str, int | bool | str]
    simulations: int
    successes: int
    lowest_final_wealth: str | None
    median_final_wealth: str | None
    mean_final_wealth: str | None
    highest_final_wealth: str | None
    worst_drawdown: float | None
    mean_max_drawdown: float | None
    currency: str


class ResultsAnswer(TypedDict):
    complete: bool
    cohorts: int
    configurations: list[ConfigurationAnswer]


class HighestRateAnswer(TypedDict):
    parameters: dict[str, int | bool | str]
    withdrawal_rate: str | None
    next_rate: str | None
    configuration_index: int | None
    simulations: int
    successes: int | None


class HighestRatesAnswer(TypedDict):
    target: str
    cohorts: int
    rates: list[HighestRateAnswer]


class OutcomeFields(TypedDict):
    configuration_index: int
    cohort_index: int
    success: bool
    failure_month: int | None
    failure_state: str | None
    final_wealth: str
    max_drawdown: float | None
    months_simulated: int


class OutcomeAnswer(OutcomeFields):
    cohort_date: str


class OutcomePageAnswer(TypedDict):
    complete: bool
    outcomes: list[OutcomeAnswer]
    next: str | None


class MonthAnswer(TypedDict):
    date: str
    wealth: str
    withdrawal: str | None
    drawdown: float | None
    equity_weight: str | None
    loan: str | None
    net_worth: str | None


class CohortAnswer(TypedDict):
    cohort_index: int
    cohort_date: str
    outcome: OutcomeFields
    months: list[MonthAnswer]


class TrajectoriesAnswer(TypedDict):
    configuration_index: int
    first_cohort: int
    cohorts: list[CohortAnswer]


def error_answer(code: str, message: str) -> ErrorAnswer:
    return {"error": {"code": code, "message": message}}


def run_answer(run: Run, max_workers: int) -> RunAnswer:
    return {
        "uuid": str(run.uuid),
        "study_name": run.study_name,
        "definition_hash": run.definition_hash,
        "data_hash": run.data_hash,
        "core_version": run.core_version,
        "state": run.state,
        "units": run.units,
        "batches_total": run.batches_total,
        "batches_completed": run.batches_completed,
        "estimate": {
            "units": run.estimate.units,
            "run_bytes": run.estimate.run_bytes,
            "batch_units": run.estimate.batch_units,
            "batch_bytes": run.estimate.batch_bytes,
        },
        # The stored number is the plan by memory. The supervisor starts no more than this.
        "workers": min(run.workers, max_workers),
        "created_at": run.created_at.isoformat(),
        "started_at": _time(run.started_at),
        "finished_at": _time(run.finished_at),
        "error": run.error,
    }


def results_answer(
    summary: RunSummary,
    configurations: tuple[Mapping[str, ParameterValue], ...],
    currency: Currency,
) -> ResultsAnswer:
    saved: dict[int, ConfigurationSummary] = {
        item.configuration_index: item for item in summary.configurations
    }
    items: list[ConfigurationAnswer] = []
    for index, parameters in enumerate(configurations):
        item = saved.get(index)
        items.append(
            {
                "configuration_index": index,
                "parameters": dict(parameters),
                "simulations": 0 if item is None else item.simulations,
                "successes": 0 if item is None else item.successes,
                "lowest_final_wealth": None if item is None else _money(item.lowest_final_wealth),
                "median_final_wealth": None if item is None else _money(item.median_final_wealth),
                "mean_final_wealth": (
                    None if item is None else _money(item.mean_final_wealth)
                ),
                "highest_final_wealth": (
                    None if item is None else _money(item.highest_final_wealth)
                ),
                "worst_drawdown": None if item is None else item.worst_drawdown,
                "mean_max_drawdown": None if item is None else item.mean_max_drawdown,
                "currency": currency.value,
            }
        )
    return {"complete": summary.complete, "cohorts": summary.cohorts, "configurations": items}


def highest_rates_answer(
    target: Decimal, rates: tuple[HighestRate, ...], successes: Sequence[int], cohorts: int
) -> HighestRatesAnswer:
    """``successes`` are those of each configuration, out of ``cohorts`` simulations."""
    return {
        "target": str(target),
        "cohorts": cohorts,
        "rates": [
            {
                "parameters": {
                    name: parameter_value(value) for name, value in found.parameters.items()
                },
                "withdrawal_rate": _optional_text(found.withdrawal_rate),
                "next_rate": _optional_text(found.next_rate),
                "configuration_index": found.configuration_index,
                "simulations": cohorts,
                "successes": (
                    None
                    if found.configuration_index is None
                    else successes[found.configuration_index]
                ),
            }
            for found in rates
        ],
    }


def outcome_answer(outcome: UnitOutcome, cohort_date: date) -> OutcomeAnswer:
    return {**outcome_fields(outcome), "cohort_date": cohort_date.isoformat()}


def trajectories_answer(
    configuration_index: int, first_cohort: int, cohorts: list[CohortAnswer]
) -> TrajectoriesAnswer:
    return {
        "configuration_index": configuration_index,
        "first_cohort": first_cohort,
        "cohorts": cohorts,
    }


def outcome_fields(outcome: UnitOutcome) -> OutcomeFields:
    return {
        "configuration_index": outcome.configuration_index,
        "cohort_index": outcome.cohort_index,
        "success": outcome.success,
        "failure_month": outcome.failure_month,
        "failure_state": outcome.failure_state,
        "final_wealth": str(outcome.final_wealth.amount),
        "max_drawdown": outcome.max_drawdown,
        "months_simulated": outcome.months_simulated,
    }


def _time(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _optional_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _money(value: Money) -> str:
    return str(value.amount)
