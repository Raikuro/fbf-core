"""Pause, cancel, failure, and resume of a run, with real processes."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from shutil import copytree

import psycopg

from fbf.api.runs import cancel_run, get_run, pause_run, resume_run
from fbf.api.settings import Settings
from tests.api.conftest import StartSupervisor
from tests.api.support import (
    create_run,
    expected_outcomes,
    running_workers,
    saved_outcomes,
    small_study,
    wait_at,
    wait_for_state,
    wait_until,
    worker_pids,
)


def test_a_paused_run_saves_its_batch_and_starts_no_more_until_it_is_resumed(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    study, gate = small_study(), tmp_path / "gate"
    gate.touch()
    run = create_run(connection, study, settings)
    start_supervisor(fault=wait_at(gate, 2))
    wait_until(lambda: get_run(connection, run.uuid).batches_completed == 2, "two batches")
    wait_until(lambda: running_workers(connection, run), "the third batch")

    pause_run(connection, run.uuid)
    gate.unlink()
    wait_until(lambda: not worker_pids(run.uuid), "the end of the worker")
    paused = get_run(connection, run.uuid)
    assert (paused.state, paused.batches_completed) == ("paused", 3)

    resume_run(connection, run.uuid)
    wait_for_state(connection, run, "completed")
    assert saved_outcomes(connection, run) == expected_outcomes(study)


def test_a_cancelled_run_stops_its_workers_and_keeps_what_is_saved(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    study, gate = small_study(), tmp_path / "gate"
    gate.touch()
    run = create_run(connection, study, settings, workers=2)
    start_supervisor(fault=f"{wait_at(gate, 2)}\n{wait_at(gate, 3)}")
    wait_until(lambda: get_run(connection, run.uuid).batches_completed == 2, "two batches")
    wait_until(lambda: len(running_workers(connection, run)) == 2, "two more batches")

    cancel_run(connection, run.uuid)
    cancelled_at = time.monotonic()
    wait_until(lambda: not worker_pids(run.uuid), "the end of the workers")
    assert time.monotonic() - cancelled_at < 2

    # The supervisor goes on with other runs.
    gate.unlink()
    wait_for_state(connection, create_run(connection, study, settings), "completed")
    cancelled = get_run(connection, run.uuid)
    assert (cancelled.state, cancelled.batches_completed) == ("cancelled", 2)
    assert {outcome.cohort_index for outcome in saved_outcomes(connection, run)} == {0, 1}


def test_a_batch_that_raises_fails_the_run_at_once_and_can_be_resumed(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    study, gate, broken = small_study(), tmp_path / "gate", tmp_path / "broken"
    gate.touch()
    broken.touch()
    run = create_run(connection, study, settings, workers=2)
    start_supervisor(
        fault=f"{wait_at(gate, 2)}\n"
        f"if cohorts.start == 4 and Path({str(broken)!r}).exists(): raise ValueError('bad cohort')"
    )

    failed = wait_for_state(connection, run, "failed")
    assert failed.error == "ValueError: bad cohort"
    assert failed.batches_completed == 3
    errors = connection.execute(
        "SELECT batch_index, deaths, error FROM batches WHERE state = 'failed'"
    )
    assert errors.fetchall() == [(4, 0, "ValueError: bad cohort")]
    wait_until(lambda: not worker_pids(run.uuid), "the end of the other worker")

    gate.unlink()
    broken.unlink()
    resume_run(connection, run.uuid)
    wait_for_state(connection, run, "completed")
    assert saved_outcomes(connection, run) == expected_outcomes(study)


def test_a_run_fails_if_its_data_has_changed(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    copytree(settings.data_dir, data)
    run = create_run(connection, small_study(), settings)
    with (data / "cape_shiller.csv").open("a") as file:
        file.write("\n")
    start_supervisor(replace(settings, data_dir=data))

    error = wait_for_state(connection, run, "failed").error
    assert error is not None
    assert "the data has changed since the run was created" in error
