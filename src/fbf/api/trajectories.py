"""Monthly values of a run, calculated again on request.

Only one trajectory calculation runs at a time, because each one can take hundreds of megabytes.
A few requests may wait for it, so that they do not take all the threads of the server. The database
connection is released before the calculation starts.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextlib import AbstractContextManager
from uuid import UUID

import psycopg

from fbf.api.answers import CohortAnswer, MonthAnswer, outcome_fields
from fbf.api.database import snapshot
from fbf.api.runs import get_cohorts, list_outcomes, open_run_study
from fbf.api.settings import Settings
from fbf.core import run_trajectories
from fbf.core.execution import MonthlyResult

MAX_WAITING = 2

_CALCULATION_LOCK = threading.Lock()
# One request calculates, and MAX_WAITING wait for it.
_SLOTS = threading.BoundedSemaphore(1 + MAX_WAITING)


class TrajectoriesBusy(Exception):
    """Too many requests are already waiting for the calculation."""

    def __init__(self) -> None:
        super().__init__("too many trajectory requests are waiting. Try again later")


class TrajectoryOutOfRange(ValueError):
    """The study has no such configuration or cohorts."""


class TrajectoryUnavailable(Exception):
    """One or more requested outcomes are not stored yet."""

    def __init__(self, missing: tuple[int, ...]) -> None:
        super().__init__(
            "there are no stored outcomes for cohorts " + ", ".join(map(str, missing))
        )
        self.missing = missing


class TrajectoryOutcomeChanged(Exception):
    """A recalculated outcome differs from the one stored."""

    def __init__(self, cohort_index: int) -> None:
        super().__init__(
            f"the recalculated outcome of cohort {cohort_index} differs from the stored one"
        )
        self.cohort_index = cohort_index


def calculate_trajectories(
    connect: Callable[[], AbstractContextManager[psycopg.Connection]],
    settings: Settings,
    run_uuid: UUID,
    configuration_index: int,
    cohorts: range,
) -> list[CohortAnswer]:
    """Calculate the trajectories of one configuration over a range of cohorts.

    ``configuration_index`` and ``cohorts``, a range of step 1, are not negative. ``connect``
    gives a connection for the time of a ``with`` block.

    Raises ``TrajectoriesBusy``, ``RunNotFound``, ``RunStudyChanged``, ``TrajectoryOutOfRange``,
    ``TrajectoryUnavailable``, or ``TrajectoryOutcomeChanged`` when the server, the run, or its
    stored data do not permit the calculation.
    """
    if not _SLOTS.acquire(blocking=False):
        raise TrajectoriesBusy
    try:
        return _calculate(connect, settings, run_uuid, configuration_index, cohorts)
    finally:
        _SLOTS.release()


def _calculate(
    connect: Callable[[], AbstractContextManager[psycopg.Connection]],
    settings: Settings,
    run_uuid: UUID,
    configuration_index: int,
    cohorts: range,
) -> list[CohortAnswer]:
    # Release the connection before the calculation, which can take a long time and much memory.
    with connect() as connection:
        study = open_run_study(connection, run_uuid, settings.data_dir)
        # Core checks them too, but only after the stored outcomes, which would be missing.
        if configuration_index >= len(study.param_configs):
            raise TrajectoryOutOfRange(
                f"configuration_index {configuration_index} is outside "
                f"0..{len(study.param_configs)}"
            )
        if cohorts.stop > len(study.cohorts):
            raise TrajectoryOutOfRange(
                f"cohorts range {cohorts} is outside 0..{len(study.cohorts)}"
            )
        with snapshot(connection):
            cohort_dates = get_cohorts(connection, run_uuid)
            stored = list_outcomes(
                connection,
                run_uuid,
                configuration_index=configuration_index,
                after=(configuration_index, cohorts.start - 1),
                limit=len(cohorts),
            )

    stored_by_cohort = {
        outcome.cohort_index: outcome for outcome in stored if outcome.cohort_index < cohorts.stop
    }
    missing = tuple(index for index in cohorts if index not in stored_by_cohort)
    if missing:
        raise TrajectoryUnavailable(missing)

    with _CALCULATION_LOCK:
        result: list[CohortAnswer] = []
        for trajectory in run_trajectories(study, cohorts, configuration_index):
            index = trajectory.outcome.cohort_index
            if trajectory.outcome != stored_by_cohort[index]:
                raise TrajectoryOutcomeChanged(index)
            result.append(
                {
                    "cohort_index": index,
                    "cohort_date": cohort_dates[index].isoformat(),
                    "outcome": outcome_fields(trajectory.outcome),
                    "months": [_month(month) for month in trajectory.months],
                }
            )
    return result


def _month(month: MonthlyResult) -> MonthAnswer:
    debt = month.debt_snapshot
    withdrawal = month.withdrawal_decision
    equity_weight = month.equity_weight
    return {
        "date": month.date.isoformat(),
        "wealth": str(month.portfolio_value),
        "withdrawal": None if withdrawal is None else str(withdrawal.nominal_amount.amount),
        "drawdown": month.drawdown,
        "equity_weight": None if equity_weight is None else str(equity_weight),
        "loan": None if debt is None else str(debt.loan_balance),
        "net_worth": None if debt is None else str(debt.net_worth),
    }
