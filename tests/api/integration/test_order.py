"""Runs are served in order of arrival, with real processes."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import psycopg

from fbf.api.runs import get_run
from fbf.api.settings import Settings
from tests.api.conftest import StartSupervisor
from tests.api.support import (
    create_run,
    running_workers,
    small_study,
    wait_at,
    wait_for_state,
    wait_until,
    worker_pids,
    write_cohorts,
)


def _wait_for_supervisor_rounds(connection: psycopg.Connection, rounds: int) -> None:
    """Wait until the supervisor has looked at the queue some more times."""
    seen = set()

    def enough() -> bool:
        seen.update(
            connection.execute(
                "SELECT query_start FROM pg_stat_activity JOIN pg_locks USING (pid)"
                " WHERE locktype = 'advisory' AND granted AND datname = current_database()"
            ).fetchall()
        )
        return len(seen) > rounds

    wait_until(enough, "rounds of the supervisor")


def test_a_small_run_does_not_overtake_a_large_one_that_waits_for_memory(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    gate, log = tmp_path / "gate", tmp_path / "cohorts"
    gate.touch()
    large = create_run(connection, small_study(), settings, cohorts_per_batch=3, workers=3)
    small = create_run(connection, small_study("ern_part42.yaml"), settings)
    # Two workers of the large run fit, and a third does not. One of the small run would.
    small_bytes, difference = small.estimate.batch_bytes, 4 * 2**20
    connection.execute(
        "UPDATE runs SET worker_bytes = %s WHERE uuid = %s", [small_bytes + difference, large.uuid]
    )
    start_supervisor(
        replace(settings, memory_limit_bytes=3 * small_bytes + 3 * difference - 1),
        fault=f"{write_cohorts(log)}\n{wait_at(gate, 0)}\n{wait_at(gate, 3)}",
    )
    wait_until(lambda: len(running_workers(connection, large)) == 2, "two workers")

    _wait_for_supervisor_rounds(connection, 3)
    assert get_run(connection, small.uuid).state == "queued"
    assert worker_pids(small.uuid) == []

    gate.unlink()
    wait_for_state(connection, small, "completed")
    wait_for_state(connection, large, "completed")
    names = [line.split(":")[0] for line in log.read_text().splitlines()]
    assert names == [large.study_name] * 3 + [small.study_name] * 7
