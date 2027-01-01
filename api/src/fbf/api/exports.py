"""The summary and the simulations of a completed run as CSV, for the clients to save.

The simulations are read and written a page at a time, from one snapshot of the database. Each
answer holds a connection of the pool until the client has received it, so there is a limit of them.
"""

from __future__ import annotations

import csv
import io
import threading
from collections.abc import Callable, Generator, Iterable
from contextlib import AbstractContextManager
from typing import Any, cast
from uuid import UUID

import psycopg

from fbf.api.answers import ConfigurationAnswer, outcome_answer, results_answer
from fbf.api.database import snapshot
from fbf.api.runs import (
    RunIncomplete,
    get_cohorts,
    get_configurations,
    get_currency,
    get_run,
    list_outcomes,
    store_summary,
    summarize_results,
)

# Of the connections of the pool. The rest stay free for the other requests.
MAX_OUTCOME_STREAMS = 4
_PAGE = 10_000

_SLOTS = threading.BoundedSemaphore(MAX_OUTCOME_STREAMS)

_SUMMARY_FIELDS = (
    "simulations",
    "successes",
    "success_rate",
    "lowest_final_wealth",
    "median_final_wealth",
    "highest_final_wealth",
    "currency",
)
_OUTCOME_FIELDS = (
    "cohort_index",
    "cohort_date",
    "success",
    "failure_month",
    "failure_state",
    "final_wealth",
    "max_drawdown",
    "months_simulated",
)


class ConfigurationNotFound(ValueError):
    """The run has no configuration with this index."""

    def __init__(self, uuid: UUID, configuration_index: int) -> None:
        super().__init__(f"run {uuid} has no configuration {configuration_index}")


class ExportsBusy(Exception):
    """Too many simulations are being sent already."""

    def __init__(self) -> None:
        super().__init__("too many exports are running. Try again later")


def summary_csv(
    connection: psycopg.Connection, uuid: UUID, configuration_index: int | None
) -> bytes:
    """Return one line for each configuration, or for one of them.

    Raises ``RunNotFound``, ``RunIncomplete``, or ``ConfigurationNotFound``.
    """
    store_summary(connection, uuid)
    with snapshot(connection):
        chosen = _chosen(connection, uuid, configuration_index)
    names = _parameter_names(chosen)
    rows: list[list[Any]] = [["configuration_index", *names, *_SUMMARY_FIELDS]]
    for item in chosen:
        simulations = item["simulations"]
        rate = round(item["successes"] / simulations, 4) if simulations else None
        figures = {**item, "success_rate": rate}
        rows.append(
            [
                item["configuration_index"],
                *(item["parameters"].get(name) for name in names),
                *(figures[name] for name in _SUMMARY_FIELDS),
            ]
        )
    return _csv(rows)


def outcomes_csv(
    connect: Callable[[], AbstractContextManager[psycopg.Connection]],
    uuid: UUID,
    configuration_index: int | None,
) -> Generator[bytes]:
    """Yield the header, and then one line for each simulation, a page at a time.

    The refusals, which are ``ExportsBusy`` and those of ``summary_csv``, come before the header. An
    error after it means that the file is not whole. Close the generator to give back the
    connection of ``connect``.
    """
    if not _SLOTS.acquire(blocking=False):
        raise ExportsBusy
    try:
        with connect() as connection:
            store_summary(connection, uuid)
            with snapshot(connection):
                yield from _outcome_pages(connection, uuid, configuration_index)
    finally:
        _SLOTS.release()


def _outcome_pages(
    connection: psycopg.Connection, uuid: UUID, configuration_index: int | None
) -> Generator[bytes]:
    chosen = _chosen(connection, uuid, configuration_index)
    names = _parameter_names(chosen)
    parameters = {
        item["configuration_index"]: [item["parameters"].get(name) for name in names]
        for item in chosen
    }
    cohorts = get_cohorts(connection, uuid)
    yield _csv([["configuration_index", *names, *_OUTCOME_FIELDS]])
    expected = sum(item["simulations"] for item in chosen)
    received = 0
    after: tuple[int, int] | None = None
    while page := list_outcomes(
        connection, uuid, configuration_index=configuration_index, after=after, limit=_PAGE
    ):
        received += len(page)
        after = (page[-1].configuration_index, page[-1].cohort_index)
        rows = []
        for outcome in page:
            fields = cast(
                dict[str, Any], outcome_answer(outcome, cohorts[outcome.cohort_index])
            )
            rows.append(
                [
                    outcome.configuration_index,
                    *parameters[outcome.configuration_index],
                    *(fields[name] for name in _OUTCOME_FIELDS),
                ]
            )
        yield _csv(rows)
    if received != expected:
        raise RuntimeError(f"run {uuid} has {expected} simulations, and {received} were read")


def _chosen(
    connection: psycopg.Connection, uuid: UUID, configuration_index: int | None
) -> list[ConfigurationAnswer]:
    """Return the figures of the configurations to export, as ``/results`` gives them."""
    state = get_run(connection, uuid).state
    if state != "completed":
        raise RunIncomplete(uuid, state, "it can be exported")
    configurations = results_answer(
        summarize_results(connection, uuid),
        get_configurations(connection, uuid),
        get_currency(connection, uuid),
    )["configurations"]
    if configuration_index is None:
        return configurations
    if configuration_index >= len(configurations):
        raise ConfigurationNotFound(uuid, configuration_index)
    return [configurations[configuration_index]]


def _parameter_names(chosen: list[ConfigurationAnswer]) -> list[str]:
    return list(dict.fromkeys(name for item in chosen for name in item["parameters"]))


def _csv(rows: Iterable[Iterable[Any]]) -> bytes:
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerows([_text(value) for value in row] for row in rows)
    return text.getvalue().encode()


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).lower() if isinstance(value, bool) else str(value)
