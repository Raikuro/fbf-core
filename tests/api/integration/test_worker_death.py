"""Workers that die, with real processes."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from fbf.api.runs import get_run, resume_run
from fbf.api.settings import Settings
from tests.api.conftest import StartSupervisor
from tests.api.support import (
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


def test_a_run_whose_worker_is_killed_ends_like_an_uninterrupted_one(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    study = small_study()
    gate, log = tmp_path / "gate", tmp_path / "cohorts"
    gate.touch()
    run = create_run(connection, study, settings, workers=2)
    start_supervisor(fault=f"{write_cohorts(log)}\n{wait_at(gate, 3)}")
    wait_until(lambda: get_run(connection, run.uuid).batches_completed == 6, "the other batches")

    (worker,) = running_workers(connection, run)
    (pid,) = worker_pids(worker)
    os.kill(pid, signal.SIGKILL)
    gate.unlink()

    wait_for_state(connection, run, "completed")
    assert saved_outcomes(connection, run) == expected_outcomes(study)
    cohorts = [int(line.split(":")[1]) for line in log.read_text().splitlines()]
    assert sorted(cohorts) == [0, 1, 2, 3, 3, 4, 5, 6]


def test_a_run_fails_after_three_dead_workers_and_can_be_resumed(
    connection: psycopg.Connection, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    study = small_study()
    run = create_run(connection, study, settings)
    supervisor = start_supervisor(
        fault="if cohorts.start == 2: print('bad cohort'); os.kill(os.getpid(), signal.SIGSEGV)"
    )

    failed = wait_for_state(connection, run, "failed")
    assert failed.batches_completed == 2
    assert failed.error == (
        "the worker of batch 2 died 3 times. The last one was killed by signal SIGSEGV"
    )

    supervisor.stop()
    start_supervisor()
    resume_run(connection, run.uuid)
    wait_for_state(connection, run, "completed")
    assert saved_outcomes(connection, run) == expected_outcomes(study)


def test_workers_that_cannot_start_fail_the_run_with_their_message(
    connection: psycopg.Connection, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    start_supervisor().wait_for_log("ready")
    # Only the worker reads the schema version again.
    connection.execute("UPDATE schema_version SET version = 99")
    run = create_run(connection, small_study(), settings)

    error = wait_for_state(connection, run, "failed").error
    assert error is not None
    assert error.startswith("3 workers died before they took a batch. The last one ended with ")
    assert "has schema version 99" in error


@pytest.mark.parametrize("supervisor_pid", [1, os.getpid() + 1])
def test_a_worker_ends_if_its_supervisor_died_before_it_started(
    settings: Settings, tmp_path: Path, supervisor_pid: int
) -> None:
    ended = subprocess.run(
        [
            sys.executable,
            "-m",
            "fbf.api.worker",
            str(uuid4()),
            str(uuid4()),
            str(supervisor_pid),
            str(settings.data_dir),
        ],
        capture_output=True,
        text=True,
        env=service_environment(settings, tmp_path),
    )
    assert (ended.returncode, ended.stderr.strip()) == (1, "the supervisor has died")


def test_a_change_of_the_configuration_file_does_not_reach_a_running_supervisor(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    start_supervisor().wait_for_log("ready")
    (file,) = tmp_path.glob("fbf-api-*.toml")
    file.write_text("port = ")
    run = create_run(connection, small_study(), settings)
    wait_for_state(connection, run, "completed")
