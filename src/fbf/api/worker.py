"""A worker process: runs the batches of one run, one after another, until none is queued.

The supervisor starts it as ``python -m fbf.api.worker <run> <worker> <supervisor pid> <data
directory>``. It can be killed at any time: the database then ends its transaction, and the
supervisor returns its batch.
"""

from __future__ import annotations

import ctypes
import os
import resource
import signal
import sys
from pathlib import Path
from uuid import UUID

import psycopg

from fbf.api.database import connect
from fbf.api.queue import BatchLost, claim_batch, fail_batch, save_batch
from fbf.api.runs import (
    RunNotFound,
    get_run,
    open_run_study,
    require_same_core_source,
    store_summary,
)
from fbf.core import OpenStudy, run_cohort_batch

_PR_SET_PDEATHSIG = 1


def _die_with_supervisor(supervisor_pid: int) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(_PR_SET_PDEATHSIG, signal.SIGKILL, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl failed")
    # It may have died before that call.
    if os.getppid() != supervisor_pid:
        sys.exit("the supervisor has died")


def _is_out_of_memory(error: BaseException | None) -> bool:
    """Core wraps the errors of a simulation, so the cause may be further down."""
    while error is not None:
        if isinstance(error, MemoryError):
            return True
        error = error.__cause__ or error.__context__
    return False


def _describe(error: Exception, worker_bytes: int) -> str:
    text = f"{type(error).__name__}: {error}"
    if _is_out_of_memory(error):
        return (
            f"out of memory: a worker needed more than its {worker_bytes / 2**20:.0f} MiB ({text})"
        )
    return text


def work(connection: psycopg.Connection, data_dir: Path, run: UUID, worker: UUID) -> None:
    """Run batches until none is queued, the run stops, or this worker loses its batch."""
    try:
        _work(connection, data_dir, run, worker)
    except RunNotFound:
        return  # it was cancelled and deleted


def _work(connection: psycopg.Connection, data_dir: Path, run: UUID, worker: UUID) -> None:
    worker_bytes = get_run(connection, run).estimate.batch_bytes
    # Private memory only. The files of the libraries are shared by all the workers (D058).
    resource.setrlimit(resource.RLIMIT_DATA, (worker_bytes, worker_bytes))
    study: OpenStudy | None = None
    while (batch := claim_batch(connection, run, worker)) is not None:
        failure, completed = None, False
        try:
            # After a claim, so a study that kills its worker counts as a death of the batch.
            if study is None:
                require_same_core_source(connection, run)
                study = open_run_study(connection, run, data_dir)
            completed = save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
        except (BatchLost, RunNotFound):
            return
        except psycopg.OperationalError:
            raise
        except Exception as error:
            failure = _describe(error, worker_bytes)
        # Out of the except clause, which would keep the memory of the failed batch.
        if failure is not None:
            fail_batch(connection, batch, failure)
            return
        # Out of the try too: a run that is complete cannot fail.
        if completed:
            store_summary(connection, run)


def main(arguments: list[str]) -> None:
    run, worker, supervisor_pid, data_dir = arguments
    _die_with_supervisor(int(supervisor_pid))
    with connect(os.environ["FBF_API_DATABASE_URL"]) as connection:
        work(connection, Path(data_dir), UUID(run), UUID(worker))


if __name__ == "__main__":
    main(sys.argv[1:])
