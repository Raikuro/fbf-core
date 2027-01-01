"""A supervisor that dies, stops, loses its connection, or is not the only one."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from fbf.api.queue import claim_batch
from fbf.api.runs import Run, get_run
from fbf.api.settings import Settings
from tests.api.conftest import StartSupervisor
from tests.api.support import (
    SupervisorProcess,
    create_run,
    expected_outcomes,
    running_workers,
    saved_outcomes,
    service_environment,
    small_study,
    wait_at,
    wait_for_state,
    wait_until,
    worker_pids,
    write_cohorts,
)

_STUDY = small_study()


class _Interrupted:
    """A run with 7 batches of which 6 are saved, and the other is stopped at a gate."""

    def __init__(
        self,
        connection: psycopg.Connection,
        settings: Settings,
        start_supervisor: StartSupervisor,
        tmp_path: Path,
    ) -> None:
        self._gate, self._log = tmp_path / "gate", tmp_path / "cohorts"
        self._gate.touch()
        self._connection = connection
        self.fault = f"{write_cohorts(self._log)}\n{wait_at(self._gate, 3)}"
        self.run: Run = create_run(connection, _STUDY, settings, workers=2)
        self.supervisor: SupervisorProcess = start_supervisor(fault=self.fault)
        wait_until(
            lambda: get_run(connection, self.run.uuid).batches_completed == 6, "the other batches"
        )

    def check_that_it_ends_well(self) -> None:
        self._gate.unlink()
        wait_for_state(self._connection, self.run, "completed")
        assert saved_outcomes(self._connection, self.run) == expected_outcomes(_STUDY)
        cohorts = [int(line.split(":")[1]) for line in self._log.read_text().splitlines()]
        assert sorted(cohorts) == [0, 1, 2, 3, 3, 4, 5, 6]


@pytest.fixture
def interrupted(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> _Interrupted:
    with _new_processes_with_hangup(signal.SIG_DFL):
        return _Interrupted(connection, settings, start_supervisor, tmp_path)


def test_after_a_kill_no_worker_survives_and_the_run_continues(
    interrupted: _Interrupted, start_supervisor: StartSupervisor
) -> None:
    assert worker_pids(interrupted.run.uuid)
    interrupted.supervisor.stop(signal.SIGKILL)
    wait_until(lambda: not worker_pids(interrupted.run.uuid), "the end of the orphans")

    start_supervisor(fault=interrupted.fault)
    interrupted.check_that_it_ends_well()


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_stop_returns_the_batches_without_counting_a_death(
    interrupted: _Interrupted,
    start_supervisor: StartSupervisor,
    connection: psycopg.Connection,
    number: signal.Signals,
) -> None:
    assert interrupted.supervisor.stop(number) == 0

    assert worker_pids(interrupted.run.uuid) == []
    assert running_workers(connection, interrupted.run) == []
    assert connection.execute("SELECT sum(deaths) FROM batches").fetchone() == (0,)
    assert get_run(connection, interrupted.run.uuid).state == "running"

    start_supervisor(fault=interrupted.fault)
    interrupted.check_that_it_ends_well()


def test_a_stop_during_a_query_waits_for_it_and_a_second_one_does_not(
    connection: psycopg.Connection, start_supervisor: StartSupervisor
) -> None:
    def waiting() -> bool:
        row = connection.execute(
            "SELECT count(*) FROM pg_stat_activity"
            " WHERE datname = current_database() AND wait_event_type = 'Lock'"
        ).fetchone()
        return row == (1,)

    for second, status in ((None, 0), (signal.SIGTERM, -15), (signal.SIGINT, -2)):
        supervisor = start_supervisor()
        supervisor.wait_for_log("ready")
        with connection.transaction():
            connection.execute("LOCK TABLE runs, batches")
            wait_until(waiting, "a query of the supervisor held by the lock")
            supervisor.process.send_signal(signal.SIGTERM)
            with pytest.raises(subprocess.TimeoutExpired):
                supervisor.process.wait(timeout=1)
            if second is not None:
                assert supervisor.stop(second) == status
        assert supervisor.process.wait(timeout=30) == status
        assert ("stopped" in supervisor.log.read_text()) == (status == 0)


def test_no_supervisor_survives_the_tests_that_started_it(
    settings: Settings, tmp_path: Path
) -> None:
    code = (
        "import os, sys, time; from pathlib import Path; "
        "from tests.api.support import SupervisorProcess; "
        "supervisor = SupervisorProcess(dict(os.environ), Path(sys.argv[1])); "
        "supervisor.wait_for_log('ready'); print(supervisor.process.pid, flush=True); "
        "time.sleep(60)"
    )
    tests = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path / "log")],
        env=service_environment(settings, tmp_path),
        stdout=subprocess.PIPE,
        text=True,
    )
    with tests:
        assert tests.stdout is not None
        supervisor = int(tests.stdout.readline())
        os.kill(supervisor, 0)
        tests.kill()

    # A process that has ended, but that nobody has collected yet, has no arguments.
    arguments = Path(f"/proc/{supervisor}/cmdline")
    wait_until(lambda: not arguments.exists() or not arguments.read_bytes(), "its end")


@contextmanager
def _new_processes_with_hangup(action: signal.Handlers) -> Iterator[None]:
    """Fix what a new process inherits for SIGHUP, which ``nohup`` changes for the tests too."""
    before = signal.signal(signal.SIGHUP, action)
    try:
        yield
    finally:
        signal.signal(signal.SIGHUP, before)


def test_with_nohup_it_outlives_its_terminal(start_supervisor: StartSupervisor) -> None:
    with _new_processes_with_hangup(signal.SIG_IGN):
        supervisor = start_supervisor()
    supervisor.wait_for_log("ready")

    supervisor.process.send_signal(signal.SIGHUP)
    with pytest.raises(subprocess.TimeoutExpired):
        supervisor.process.wait(timeout=2)
    assert supervisor.stop() == 0


def test_after_losing_the_connection_it_stops_the_workers_and_connects_again(
    interrupted: _Interrupted, connection: psycopg.Connection
) -> None:
    before = set(worker_pids(interrupted.run.uuid))
    # The other tests have supervisors in the same server.
    connection.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_locks JOIN pg_stat_activity USING (pid)"
        " WHERE locktype = 'advisory' AND granted AND datname = current_database()"
    )

    interrupted.supervisor.wait_for_log("connection lost, so the workers were stopped")
    assert before.isdisjoint(worker_pids(interrupted.run.uuid))
    interrupted.check_that_it_ends_well()
    assert interrupted.supervisor.stop() == 0


def test_a_second_supervisor_is_refused(
    interrupted: _Interrupted, start_supervisor: StartSupervisor
) -> None:
    second = start_supervisor()

    assert second.process.wait(timeout=30) == 1
    assert "another supervisor is already running for this database" in second.log.read_text()
    interrupted.supervisor.stop(signal.SIGTERM)


def test_a_batch_taken_by_a_worker_of_a_replaced_supervisor_returns_to_the_queue(
    connection: psycopg.Connection, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    start_supervisor().wait_for_log("ready")
    run = create_run(connection, _STUDY, settings)
    # The test is the other worker, which claims after the new supervisor has started.
    assert claim_batch(connection, run.uuid, uuid4()) is not None

    wait_for_state(connection, run, "completed")
    assert saved_outcomes(connection, run) == expected_outcomes(_STUDY)
    assert connection.execute("SELECT sum(deaths) FROM batches").fetchone() == (0,)
