"""Batches of the runs: claim, save, fail, and return to the queue.

Every change locks the run first (``runs.lock_run``). Saving writes the outcomes before that lock,
because it takes longer and does not depend on the run. Only deleting a run also changes outcomes.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID, uuid4

import psycopg
from fbf.core import CohortBatchResult
from psycopg import errors

from fbf.api.runs import RunNotFound, end_run, lock_run

MAX_DEATHS = 3


class BatchLost(Exception):
    """The batch no longer belongs to this worker, so nothing was saved."""


@dataclass(frozen=True, slots=True)
class Batch:
    """A batch claimed by a worker. Only the holder of the current token can save it."""

    run: UUID
    index: int
    cohorts: range
    token: UUID


@dataclass(frozen=True, slots=True)
class ActiveRun:
    """What the supervisor needs to know of a run that has not ended."""

    uuid: UUID
    paused: bool
    worker_bytes: int
    workers: int
    unfinished_batches: int  # queued or running


def claim_batch(connection: psycopg.Connection, run: UUID, worker: UUID) -> Batch | None:
    """Take the first queued batch of a run, or ``None`` when there is nothing to start."""
    with connection.transaction():
        run_id, state = lock_run(connection, run)
        if state not in ("queued", "running"):
            return None
        token = uuid4()
        row = connection.execute(
            """
            UPDATE batches SET state = 'running', worker = %s, token = %s
            WHERE run_id = %s AND batch_index = (
                SELECT min(batch_index) FROM batches WHERE run_id = %s AND state = 'queued'
            )
            RETURNING batch_index, first_cohort, end_cohort
            """,
            [worker, token, run_id, run_id],
        ).fetchone()
        if row is None:
            return None
        connection.execute(
            "UPDATE runs SET state = 'running', started_at = coalesce(started_at, now())"
            " WHERE id = %s AND state = 'queued'",
            [run_id],
        )
    index, first, end = row
    return Batch(run=run, index=index, cohorts=range(first, end), token=token)


def save_batch(connection: psycopg.Connection, batch: Batch, result: CohortBatchResult) -> bool:
    """Save the outcomes of a batch, complete it, and complete the run if it was the last one.

    Returns whether it completed the run. Raises ``BatchLost``, saving nothing, when the token is
    not the current one, or the run ended or was deleted.
    """
    try:
        with connection.transaction():
            run_id = _copy_outcomes(connection, batch, result)
            _, state = lock_run(connection, batch.run)
            saved = connection.execute(
                "UPDATE batches SET state = 'completed', worker = NULL, token = NULL"
                " WHERE run_id = %s AND batch_index = %s AND token = %s",
                [run_id, batch.index, batch.token],
            ).rowcount
            if saved != 1 or state not in ("running", "paused"):
                raise BatchLost(f"batch {batch.index} of run {batch.run}")
            completed = connection.execute(
                """
                UPDATE runs SET state = 'completed', finished_at = now()
                WHERE id = %s AND NOT EXISTS (
                    SELECT FROM batches WHERE run_id = runs.id AND state <> 'completed'
                )
                """,
                [run_id],
            ).rowcount
            return completed == 1
    except (errors.UniqueViolation, RunNotFound):
        # Another worker has already saved this batch, or the run was cancelled and deleted.
        raise BatchLost(f"batch {batch.index} of run {batch.run}") from None


def _copy_outcomes(
    connection: psycopg.Connection, batch: Batch, result: CohortBatchResult
) -> int:
    row = connection.execute("SELECT id FROM runs WHERE uuid = %s", [batch.run]).fetchone()
    if row is None:
        raise RunNotFound(batch.run)
    run_id: int = row[0]
    with (
        connection.cursor() as cursor,
        cursor.copy(
            "COPY outcomes (run_id, configuration_index, cohort_index, success, failure_month,"
            " failure_state, final_wealth, max_drawdown, months_simulated) FROM STDIN"
        ) as copy,
    ):
        for outcome in result.outcomes:
            copy.write_row(
                (
                    run_id,
                    outcome.configuration_index,
                    outcome.cohort_index,
                    outcome.success,
                    outcome.failure_month,
                    outcome.failure_state,
                    outcome.final_wealth.amount,
                    outcome.max_drawdown,
                    outcome.months_simulated,
                )
            )
    return run_id


def fail_batch(connection: psycopg.Connection, batch: Batch, error: str) -> None:
    """Fail a batch and its run, unless the batch no longer belongs to this worker."""
    with connection.transaction():
        run_id, _ = lock_run(connection, batch.run)
        _fail_batch(connection, run_id, batch.index, batch.token, error)


def _fail_batch(
    connection: psycopg.Connection, run_id: int, index: int, token: UUID, error: str
) -> None:
    error = _storable(error)
    failed = connection.execute(
        "UPDATE batches SET state = 'failed', worker = NULL, token = NULL, error = %s"
        " WHERE run_id = %s AND batch_index = %s AND token = %s",
        [error, run_id, index, token],
    ).rowcount
    if failed:
        end_run(connection, run_id, "failed", error)


def fail_run(connection: psycopg.Connection, run: UUID, error: str) -> None:
    """Fail a run that cannot start its batches, unless it has already ended."""
    with connection.transaction():
        run_id, state = lock_run(connection, run)
        if state in ("queued", "running", "paused"):
            end_run(connection, run_id, "failed", _storable(error))


def _storable(error: str) -> str:
    """Remove what PostgreSQL does not accept in a text."""
    return error.encode("utf-8", "replace").decode().replace("\0", "")


def return_dead_worker_batch(
    connection: psycopg.Connection, run: UUID, worker: UUID, reason: str
) -> bool:
    """Return the batch of a dead worker to the queue, or fail it after ``MAX_DEATHS`` deaths.

    Returns whether the worker had a batch.
    """
    with connection.transaction():
        run_id, _ = lock_run(connection, run)
        row = connection.execute(
            "UPDATE batches SET deaths = deaths + 1 WHERE run_id = %s AND worker = %s"
            " RETURNING batch_index, token, deaths",
            [run_id, worker],
        ).fetchone()
        if row is None:
            return False
        index, token, deaths = row
        if deaths >= MAX_DEATHS:
            error = f"the worker of batch {index} died {deaths} times. The last one {reason}"
            _fail_batch(connection, run_id, index, token, error)
        else:
            connection.execute(
                "UPDATE batches SET state = 'queued', worker = NULL, token = NULL"
                " WHERE run_id = %s AND batch_index = %s",
                [run_id, index],
            )
        return True


def return_running_batches(connection: psycopg.Connection, alive: Iterable[UUID] = ()) -> int:
    """Return to the queue the running batches whose worker is not alive, without counting a death.

    ``alive`` holds every worker of the supervisor. Returns how many batches there were. It may miss
    a claim that the server is still ending, and the next call finds it.
    """
    workers = list(alive)
    with connection.transaction():
        runs = [
            run_id
            # A count, because PostgreSQL turns EXISTS into a join that reads the batches of all the
            # runs that have ended.
            for (run_id,) in connection.execute(
                """
                SELECT id FROM runs
                WHERE state IN ('queued', 'running', 'paused') AND 0 < (
                    SELECT count(*) FROM batches
                    WHERE run_id = runs.id AND state = 'running' AND worker <> ALL (%s::uuid[])
                )
                ORDER BY id FOR UPDATE
                """,
                [workers],
            )
        ]
        if not runs:
            return 0
        return connection.execute(
            "UPDATE batches SET state = 'queued', worker = NULL, token = NULL"
            " WHERE run_id = ANY (%s) AND state = 'running' AND worker <> ALL (%s::uuid[])",
            [runs, workers],
        ).rowcount


def list_active_runs(connection: psycopg.Connection) -> tuple[ActiveRun, ...]:
    """Return the runs that have not ended, in order of arrival."""
    rows = connection.execute(
        """
        SELECT uuid, state = 'paused', worker_bytes, workers, (
            SELECT count(*) FROM batches WHERE run_id = runs.id AND state IN ('queued', 'running')
        )
        FROM runs WHERE state IN ('queued', 'running', 'paused') ORDER BY id
        """
    )
    return tuple(ActiveRun(*row) for row in rows)


def list_completed_runs(connection: psycopg.Connection, runs: Iterable[UUID]) -> set[UUID]:
    """Return which of these runs are completed."""
    rows = connection.execute(
        "SELECT uuid FROM runs WHERE uuid = ANY (%s) AND state = 'completed'", [list(runs)]
    )
    return {uuid for (uuid,) in rows}
