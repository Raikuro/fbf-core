"""The memory limits of the service and of each worker, with real processes."""

from __future__ import annotations

from dataclasses import replace

import psycopg
import pytest

from fbf.api import runs
from fbf.api.settings import Settings
from tests.api.conftest import StartSupervisor
from tests.api.support import (
    STUDIES,
    create_run,
    shipped_study,
    small_study,
    store_study_files,
    wait_for_state,
)


def test_a_run_that_no_longer_fits_fails_and_does_not_block_the_queue(
    connection: psycopg.Connection, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    large = create_run(connection, small_study(), settings, cohorts_per_batch=7)
    connection.execute("UPDATE runs SET worker_bytes = %s", [2000 * 2**20])
    small = create_run(connection, small_study(), settings)
    start_supervisor()

    wait_for_state(connection, small, "completed")
    error = wait_for_state(connection, large, "failed").error
    assert error is not None
    assert "needs 2000 MiB, but the memory limit is now 1024 MiB" in error


@pytest.mark.parametrize(
    "fault",
    [
        "import numpy; numpy.ones(1024 * 2**20 // 8)",
        "raise RuntimeError('wrapped') from MemoryError()",
    ],
    ids=("allocated", "wrapped-by-core"),
)
def test_a_worker_that_exceeds_its_limit_fails_the_run_and_says_so(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    fault: str,
) -> None:
    run = create_run(connection, small_study(), settings)
    start_supervisor(fault=fault)

    error = wait_for_state(connection, run, "failed").error
    assert error is not None
    mebibytes = run.estimate.batch_bytes / 2**20
    assert error.startswith(f"out of memory: a worker needed more than its {mebibytes:.0f} MiB")


def test_native_code_that_aborts_is_said_to_be_out_of_memory(
    connection: psycopg.Connection, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    run = create_run(connection, small_study(), settings)
    start_supervisor(fault="os.write(2, b'LLVM ERROR: out of memory\\n'); os.abort()")

    error = wait_for_state(connection, run, "failed").error
    assert error is not None
    assert "died 3 times" in error
    assert "SIGABRT" in error
    assert "runs out of memory" in error
    assert error.endswith("Its last message was: LLVM ERROR: out of memory")


def test_every_shipped_study_fits_in_its_own_estimate(
    connection: psycopg.Connection, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    larger = replace(settings, memory_limit_bytes=1536 * 2**20)
    created = []
    for path in sorted(STUDIES.glob("*.yaml")):
        study = shipped_study(path.name)
        store_study_files(connection, study)
        created.append(runs.create_run(connection, study, larger))
    # The first batch of each study is as large as the others, and enough for this test.
    connection.execute("DELETE FROM batches WHERE batch_index > 0")
    start_supervisor(larger)

    for run in created:
        wait_for_state(connection, run, "completed")
