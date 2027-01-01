"""Runs: create, read, list, pause, cancel, resume, delete, and their results.

The functions work on any psycopg connection, and each change is one transaction. It locks the run
before its batches, as those of ``queue`` do, so two of them never wait for each other.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

import psycopg
from psycopg import errors
from psycopg.rows import namedtuple_row
from psycopg.types.json import Json

from fbf.api.core_source import CORE_SOURCE_HASH
from fbf.api.files import get_study_files
from fbf.api.settings import Settings
from fbf.api.start_states import Condition, choose_cohorts
from fbf.core import (
    HighestRate,
    MemoryEstimate,
    OpenStudy,
    StudyDefinition,
    UnitOutcome,
    __version__ as core_version,
    cohort_start_states,
    estimate_memory,
    highest_withdrawal_rates,
    open_study,
    plan_workers,
    split_cohorts,
)
from fbf.core.domain import Currency, Money

type RunState = Literal["queued", "running", "paused", "completed", "failed", "cancelled"]
type ParameterValue = int | bool | str

_LAST_CONFIGURATION = 2**31 - 1  # the largest integer of the column


class RunIncomplete(Exception):
    """The answer needs every result of a run that has not completed."""

    def __init__(self, uuid: UUID, state: str, what: str = "its rates are known") -> None:
        super().__init__(f"run {uuid} is {state}, and {what} when it is completed")


class RunNotFound(Exception):
    """No run has this UUID."""

    def __init__(self, uuid: UUID) -> None:
        super().__init__(f"there is no run {uuid}")
        self.uuid = uuid


class RunStateError(Exception):
    """The run is in a state that does not allow the request."""

    def __init__(self, uuid: UUID, state: RunState, action: str) -> None:
        super().__init__(f"run {uuid} is {state}, so it cannot be {action}")
        self.uuid = uuid
        self.state = state


class StartStatesMissing(Exception):
    """The run was saved without the state of the market at the start of its cohorts."""

    def __init__(self, uuid: UUID) -> None:
        super().__init__(
            f"run {uuid} was saved without the state of the market at the start of its cohorts. "
            "Run the study again"
        )


class RunStudyChanged(Exception):
    """The data or Core are not those with which the run was created."""


@dataclass(frozen=True, slots=True)
class Run:
    """A run and its progress. ``estimate`` is the one with which it was planned."""

    uuid: UUID
    study_name: str
    definition_hash: str
    data_hash: str
    core_version: str
    state: RunState
    units: int
    batches_total: int
    batches_completed: int
    estimate: MemoryEstimate
    workers: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None


@dataclass(frozen=True, slots=True)
class ConfigurationSummary:
    """Saved simulations of one configuration, over its cohorts."""

    configuration_index: int
    simulations: int
    successes: int
    lowest_final_wealth: Money
    median_final_wealth: Money
    mean_final_wealth: Money
    highest_final_wealth: Money
    worst_drawdown: float | None
    mean_max_drawdown: float | None


@dataclass(frozen=True, slots=True)
class RunSummary:
    """Results of a run by configuration. While ``complete`` is false, they lack simulations.

    ``cohorts`` are those that the results cover: all, or those chosen by conditions. A complete
    run has that many simulations in every configuration. Configurations without saved
    simulations are not in ``configurations``.
    """

    complete: bool
    cohorts: int
    configurations: tuple[ConfigurationSummary, ...]


def create_run(connection: psycopg.Connection, study: OpenStudy, settings: Settings) -> Run:
    """Store a study as a new run in the queue.

    Raises ``ValueError``, before storing anything, when one cohort does not fit in the memory.
    """
    plan = plan_workers(study, memory_limit_bytes=settings.memory_limit_bytes)
    estimate = estimate_memory(study, max_units=plan.max_units)
    batches = split_cohorts(study, max_units=plan.max_units)
    definition, provenance, uuid = study.definition, study.provenance, uuid4()
    configurations = [
        {name: parameter_value(value) for name, value in configuration.items()}
        for configuration in study.param_configs
    ]
    start_states = cohort_start_states(study)
    with connection.transaction():
        connection.execute(
            "INSERT INTO studies (definition_hash, name, definition) VALUES (%s, %s, %s)"
            " ON CONFLICT DO NOTHING",
            [provenance.definition_hash, definition.config.name, definition.to_text()],
        )
        connection.execute(
            """
            WITH run AS (
                INSERT INTO runs (
                    uuid, definition_hash, data_hash, core_version, currency, cohort_dates,
                    configurations, units, run_bytes, batch_units, worker_bytes, workers,
                    start_capes, start_drawdowns, core_source_hash
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            )
            INSERT INTO batches (run_id, batch_index, first_cohort, end_cohort)
            SELECT id, position - 1, first_cohort, end_cohort
            FROM run, unnest(%s::int[], %s::int[]) WITH ORDINALITY
                AS batch (first_cohort, end_cohort, position)
            """,
            [
                uuid,
                provenance.definition_hash,
                provenance.data_hash,
                provenance.core_version,
                definition.initial_wealth.currency.value,
                [cohort.start_date for cohort in study.cohorts],
                Json(configurations),
                estimate.units,
                estimate.run_bytes,
                estimate.batch_units,
                plan.worker_bytes,
                plan.workers,
                [state.cape for state in start_states],
                [state.drawdown for state in start_states],
                CORE_SOURCE_HASH,
                [batch.start for batch in batches],
                [batch.stop for batch in batches],
            ],
        )
        return get_run(connection, uuid)


def parameter_value(value: object) -> ParameterValue:
    """Return a value for JSON. Core turns the decimals of the study into floats, and the text of
    those floats is the original decimal."""
    if isinstance(value, float):
        return str(value)
    assert isinstance(value, int | str)
    return value


_SELECT_RUN = """
    SELECT runs.*, studies.name,
        (SELECT count(*) FROM batches WHERE run_id = runs.id) AS batches_total,
        (SELECT count(*) FROM batches WHERE run_id = runs.id AND state = 'completed')
            AS batches_completed
    FROM (
        SELECT id, uuid, definition_hash, data_hash, core_version, state, units, run_bytes,
            batch_units, worker_bytes, workers, created_at, started_at, finished_at, error
        FROM runs
    ) AS runs
    JOIN studies USING (definition_hash)
"""


def _run(row: Any) -> Run:
    return Run(
        uuid=row.uuid,
        study_name=row.name,
        definition_hash=row.definition_hash,
        data_hash=row.data_hash,
        core_version=row.core_version,
        state=row.state,
        units=row.units,
        batches_total=row.batches_total,
        batches_completed=row.batches_completed,
        estimate=MemoryEstimate(
            units=row.units,
            run_bytes=row.run_bytes,
            batch_units=row.batch_units,
            batch_bytes=row.worker_bytes,
        ),
        workers=row.workers,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        error=row.error,
    )


def get_run(connection: psycopg.Connection, uuid: UUID) -> Run:
    """Return one run."""
    with connection.cursor(row_factory=namedtuple_row) as cursor:
        row = cursor.execute(_SELECT_RUN + "WHERE uuid = %s", [uuid]).fetchone()
    if row is None:
        raise RunNotFound(uuid)
    return _run(row)


def list_runs(
    connection: psycopg.Connection,
    state: RunState | None = None,
    *,
    limit: int = 50,
    before: UUID | None = None,
) -> tuple[Run, ...]:
    """Return runs, newest first. ``before`` is the last run of the previous page."""
    before_id = None if before is None else _run_id(connection, before)
    with connection.cursor(row_factory=namedtuple_row) as cursor:
        rows = cursor.execute(
            _SELECT_RUN
            + """
            WHERE (%(state)s::text IS NULL OR state = %(state)s)
                AND (%(before)s::int IS NULL OR id < %(before)s)
            ORDER BY id DESC LIMIT %(limit)s
            """,
            {"state": state, "before": before_id, "limit": limit},
        ).fetchall()
    return tuple(_run(row) for row in rows)


def lock_run(connection: psycopg.Connection, uuid: UUID) -> tuple[int, RunState]:
    """Lock a run until the transaction ends, and return its internal id and its state.

    The changes of one run start here, so they are made one by one.
    """
    row = connection.execute(
        "SELECT id, state FROM runs WHERE uuid = %s FOR UPDATE", [uuid]
    ).fetchone()
    if row is None:
        raise RunNotFound(uuid)
    return row[0], row[1]


def pause_run(connection: psycopg.Connection, uuid: UUID) -> Run:
    """Start no more batches. Those already running end and are saved."""
    with connection.transaction():
        run_id, state = lock_run(connection, uuid)
        if state not in ("queued", "running"):
            raise RunStateError(uuid, state, "paused")
        connection.execute("UPDATE runs SET state = 'paused' WHERE id = %s", [run_id])
        return get_run(connection, uuid)


def cancel_run(connection: psycopg.Connection, uuid: UUID) -> Run:
    """End a run for ever, keeping its saved batches."""
    with connection.transaction():
        run_id, state = lock_run(connection, uuid)
        if state not in ("queued", "running", "paused"):
            raise RunStateError(uuid, state, "cancelled")
        end_run(connection, run_id, "cancelled")
        return get_run(connection, uuid)


def end_run(
    connection: psycopg.Connection,
    run_id: int,
    state: Literal["cancelled", "failed"],
    error: str | None = None,
) -> None:
    """End a locked run before it is complete, and take the batches from its workers."""
    connection.execute(
        "UPDATE runs SET state = %s, error = %s, finished_at = now() WHERE id = %s",
        [state, error, run_id],
    )
    connection.execute(
        "UPDATE batches SET state = 'queued', worker = NULL, token = NULL"
        " WHERE run_id = %s AND state = 'running'",
        [run_id],
    )


def resume_run(connection: psycopg.Connection, uuid: UUID) -> Run:
    """Return a paused or failed run to the queue, with the batches that are not saved."""
    with connection.transaction():
        run_id, state = lock_run(connection, uuid)
        if state not in ("paused", "failed"):
            raise RunStateError(uuid, state, "resumed")
        connection.execute(
            "UPDATE batches SET state = 'queued', error = NULL"
            " WHERE run_id = %s AND state = 'failed'",
            [run_id],
        )
        connection.execute("UPDATE batches SET deaths = 0 WHERE run_id = %s", [run_id])
        # Batches that were running when the run was paused may not have ended yet.
        connection.execute(
            """
            UPDATE runs SET error = NULL, finished_at = NULL, state = CASE
                WHEN EXISTS (SELECT FROM batches WHERE run_id = runs.id AND state = 'running')
                THEN 'running' ELSE 'queued' END
            WHERE id = %s
            """,
            [run_id],
        )
        return get_run(connection, uuid)


def delete_run(connection: psycopg.Connection, uuid: UUID) -> None:
    """Delete a run that has ended, with everything that was saved for it.

    Its study stays: another run may share it, or be about to, and it is only a short text.
    Data files are never deleted: they are small, shared by hash, and a study may be about to
    use one.
    """
    with connection.transaction():
        # Millions of outcomes on a slow disk may need more than the limit of the server.
        connection.execute("SET LOCAL statement_timeout = 0")
        run_id, state = lock_run(connection, uuid)
        if state not in ("completed", "failed", "cancelled"):
            raise RunStateError(uuid, state, "deleted")
        for table in ("outcomes", "summaries", "batches"):
            connection.execute(f"DELETE FROM {table} WHERE run_id = %s", [run_id])
        connection.execute("DELETE FROM runs WHERE id = %s", [run_id])


def get_configurations(
    connection: psycopg.Connection, uuid: UUID
) -> tuple[Mapping[str, ParameterValue], ...]:
    """Return the parameters of each configuration, by its index. Decimals are strings."""
    return tuple(_run_column(connection, uuid, "configurations"))


def get_cohorts(connection: psycopg.Connection, uuid: UUID) -> tuple[date, ...]:
    """Return the start date of each cohort, by its index."""
    return tuple(_run_column(connection, uuid, "cohort_dates"))


def get_currency(connection: psycopg.Connection, uuid: UUID) -> Currency:
    """Return the currency of a run."""
    code: str = _run_column(connection, uuid, "currency")
    return Currency(code)


def _run_id(connection: psycopg.Connection, uuid: UUID) -> int:
    run_id: int = _run_column(connection, uuid, "id")
    return run_id


def _run_column(
    connection: psycopg.Connection,
    uuid: UUID,
    column: Literal["id", "configurations", "cohort_dates", "currency"],
) -> Any:
    row = connection.execute(f"SELECT {column} FROM runs WHERE uuid = %s", [uuid]).fetchone()
    if row is None:
        raise RunNotFound(uuid)
    return row[0]


# percentile_cont would convert to double precision. With an even number of simulations, the median
# is the mean of the two central ones; multiplying by 0.5 is exact, and dividing is not. Text keeps
# every digit of a drawdown, and a direct cast to numeric only 15.
_SUMMARIZE = """
    SELECT run_id, configuration_index, count(*), count(*) FILTER (WHERE success),
        min(final_wealth),
        0.5 * (percentile_disc(0.5) WITHIN GROUP (ORDER BY final_wealth)
            + percentile_disc(0.5) WITHIN GROUP (ORDER BY final_wealth DESC)),
        sum(final_wealth), max(final_wealth), max(max_drawdown),
        sum(max_drawdown::text::numeric), count(max_drawdown)
    FROM outcomes WHERE run_id = %s
    GROUP BY run_id, configuration_index
"""
_SUMMARIZE_COHORTS = _SUMMARIZE.replace(
    "WHERE run_id = %s", "WHERE run_id = %s AND cohort_index = ANY(%s::smallint[])"
)


def store_summary(connection: psycopg.Connection, uuid: UUID) -> None:
    """Save the summary of a run, if it is completed and has none.

    The last worker does it when it completes the run, without holding the lock of the run, because
    the largest study takes seconds. If that worker died, the first reader does it. Two at once
    calculate the same figures, and the second is ignored.
    """
    # A run deleted meanwhile needs no summary.
    with suppress(errors.ForeignKeyViolation):
        connection.execute(
            "INSERT INTO summaries "
            + _SUMMARIZE.replace(
                "WHERE run_id = %s",
                "WHERE run_id = (SELECT id FROM runs WHERE uuid = %s AND state = 'completed'"
                " AND NOT EXISTS (SELECT FROM summaries WHERE run_id = runs.id))",
            )
            + " ON CONFLICT DO NOTHING",
            [uuid],
        )


def _chosen_cohorts(
    connection: psycopg.Connection, uuid: UUID, conditions: Sequence[Condition]
) -> list[int]:
    row = connection.execute(
        "SELECT start_capes, start_drawdowns FROM runs WHERE uuid = %s", [uuid]
    ).fetchone()
    if row is None:
        raise RunNotFound(uuid)
    capes, drawdowns = row
    if drawdowns is None:
        raise StartStatesMissing(uuid)
    return choose_cohorts(conditions, capes, drawdowns)


def summarize_results(
    connection: psycopg.Connection, uuid: UUID, conditions: Sequence[Condition] = ()
) -> RunSummary:
    """Return the saved results of each configuration, and whether the run is complete.

    With ``conditions``, they are those of the cohorts that meet all of them, calculated from
    their outcomes and not saved. Raises ``StartStatesMissing`` or ``NoCohortMatches``.
    """
    # The state is read before the outcomes. In the other order, a run that ends in between would
    # give incomplete results as complete.
    row = connection.execute(
        "SELECT id, state = 'completed', cardinality(cohort_dates), currency"
        " FROM runs WHERE uuid = %s",
        [uuid],
    ).fetchone()
    if row is None:
        raise RunNotFound(uuid)
    run_id, complete, cohorts, currency_code = row
    currency = Currency(currency_code)
    if conditions:
        chosen = _chosen_cohorts(connection, uuid, conditions)
        cohorts = len(chosen)
        rows = connection.execute(
            _SUMMARIZE_COHORTS + " ORDER BY configuration_index", [run_id, chosen]
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT * FROM summaries WHERE run_id = %s ORDER BY configuration_index", [run_id]
        ).fetchall()
        if not rows:
            rows = connection.execute(
                _SUMMARIZE + " ORDER BY configuration_index", [run_id]
            ).fetchall()
    # The means are divided here, to the 28 digits of the comparator of Core, because PostgreSQL
    # chooses another number of them.
    return RunSummary(
        complete=complete,
        cohorts=cohorts,
        configurations=tuple(
            ConfigurationSummary(
                configuration_index=index,
                simulations=simulations,
                successes=successes,
                lowest_final_wealth=Money(lowest, currency),
                median_final_wealth=Money(median, currency),
                mean_final_wealth=Money(sum_wealth / Decimal(simulations), currency),
                highest_final_wealth=Money(highest, currency),
                worst_drawdown=worst_drawdown,
                mean_max_drawdown=(
                    None
                    if drawdown_count == 0
                    else float(sum_drawdown / Decimal(drawdown_count))
                ),
            )
            for (
                _,
                index,
                simulations,
                successes,
                lowest,
                median,
                sum_wealth,
                highest,
                worst_drawdown,
                sum_drawdown,
                drawdown_count,
            ) in rows
        ),
    )


def find_highest_rates(
    connection: psycopg.Connection,
    uuid: UUID,
    target: Decimal,
    conditions: Sequence[Condition] = (),
) -> tuple[tuple[HighestRate, ...], list[int], int]:
    """Return the highest withdrawal rates of a completed run that reach a target (D061).

    With them go the successes of each configuration, and the simulations of each one: those of
    the cohorts that meet the ``conditions``, as in ``summarize_results``.
    """
    run = get_run(connection, uuid)
    if run.state != "completed":
        raise RunIncomplete(uuid, run.state)
    configurations = get_configurations(connection, uuid)
    summary = summarize_results(connection, uuid, conditions)
    cohorts = summary.cohorts
    successes = [0] * len(configurations)
    for item in summary.configurations:
        successes[item.configuration_index] = item.successes
    found = highest_withdrawal_rates(configurations, successes, cohorts, target)
    return found, successes, cohorts


def list_outcomes(
    connection: psycopg.Connection,
    uuid: UUID,
    *,
    configuration_index: int | None = None,
    after: tuple[int, int] | None = None,
    limit: int = 1000,
) -> tuple[UnitOutcome, ...]:
    """Return saved outcomes, ordered by configuration and then by cohort.

    ``after`` is the ``(configuration_index, cohort_index)`` of the last one of the previous page.
    """
    run_id = _run_id(connection, uuid)
    first, last = (-1, -1) if after is None else after, _LAST_CONFIGURATION
    if configuration_index is not None:
        first, last = max(first, (configuration_index, -1)), configuration_index
    currency = Currency(_run_column(connection, uuid, "currency"))
    rows = connection.execute(
        """
        SELECT cohort_index, configuration_index, success, failure_month, failure_state,
            final_wealth, max_drawdown, months_simulated
        FROM outcomes
        WHERE run_id = %s AND (configuration_index, cohort_index) > (%s, %s)
            AND configuration_index <= %s
        ORDER BY configuration_index, cohort_index LIMIT %s
        """,
        [run_id, *first, last, limit],
    )
    return tuple(
        UnitOutcome(
            cohort_index=cohort,
            configuration_index=configuration,
            success=success,
            failure_month=failure_month,
            failure_state=failure_state,
            final_wealth=Money(final_wealth, currency),
            max_drawdown=max_drawdown,
            months_simulated=months_simulated,
        )
        for (
            cohort,
            configuration,
            success,
            failure_month,
            failure_state,
            final_wealth,
            max_drawdown,
            months_simulated,
        ) in rows
    )


def get_definition(connection: psycopg.Connection, uuid: UUID) -> StudyDefinition:
    """Return the study of a run."""
    return StudyDefinition.from_text(get_definition_text(connection, uuid))


def get_definition_text(connection: psycopg.Connection, uuid: UUID) -> str:
    """Return the canonical text of the study of a run."""
    row = connection.execute(
        "SELECT definition FROM studies JOIN runs USING (definition_hash) WHERE uuid = %s", [uuid]
    ).fetchone()
    if row is None:
        raise RunNotFound(uuid)
    text: str = row[0]
    return text


def require_same_core_source(connection: psycopg.Connection, uuid: UUID) -> None:
    """Raise ``RunStudyChanged`` unless this process runs the code of Core that created the run.

    Only for running batches: a run must not mix the results of two codes. A trajectory needs no
    such check, because its outcome is compared with the stored one (D057).
    """
    row = connection.execute(
        "SELECT core_source_hash FROM runs WHERE uuid = %s", [uuid]
    ).fetchone()
    if row is None:
        raise RunNotFound(uuid)
    if row[0] != CORE_SOURCE_HASH:
        raise RunStudyChanged(
            "the code of fbf-core is not the one that created this run. Restart fbf-api if it was "
            "running during the change, and run the study again"
        )


def open_run_study(connection: psycopg.Connection, uuid: UUID, data_dir: Path) -> OpenStudy:
    """Open the study of a run, with the same data and Core version as when it was created.

    Raises ``RunStudyChanged`` when either is different, or when Core now refuses the study.
    """
    run = get_run(connection, uuid)
    # First, because another version may not even read the definition.
    if core_version != run.core_version:
        raise RunStudyChanged(
            f"the run was created with version {run.core_version} of fbf-core, and the installed "
            f"one is {core_version}. Run the study again"
        )
    try:
        definition = get_definition(connection, uuid)
    except ValueError as error:
        raise RunStudyChanged(
            f"the installed fbf-core refuses the study of this run: {error}. Correct the study, "
            "and run it as a new one"
        ) from error
    files = get_study_files(connection, definition)
    study = open_study(definition, str(data_dir), files=files)
    if study.provenance.data_hash != run.data_hash:
        raise RunStudyChanged(
            "the data has changed since the run was created, or the run is older than the current "
            f"way to calculate its hash: it was {run.data_hash}, and "
            f"now it is {study.provenance.data_hash}. Run the study again"
        )
    return study
