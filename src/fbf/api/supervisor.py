"""Decides which workers to start and stop. There is one supervisor for each database."""

from __future__ import annotations

import logging
import os
import select
import signal
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile
from types import FrameType
from typing import IO
from uuid import UUID, uuid4

import psycopg

from fbf.api.database import connect, take_supervisor_lock
from fbf.api.queue import (
    MAX_DEATHS,
    ActiveRun,
    fail_run,
    list_active_runs,
    list_completed_runs,
    return_dead_worker_batch,
    return_running_batches,
)
from fbf.api.runs import RunNotFound
from fbf.api.settings import Settings

_POLL_SECONDS = 0.5
_RECONNECT_SECONDS = 2.0
_CONNECTION_ERRORS = (psycopg.OperationalError, psycopg.InterfaceError)
# Workers already share the processors, and each thread would reserve memory.
_ONE_THREAD = dict.fromkeys(("NUMBA_NUM_THREADS", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"), "1")

_log = logging.getLogger(__name__)


class SupervisorRunning(Exception):
    """Another supervisor has the lock of this database."""

    def __init__(self) -> None:
        super().__init__("another supervisor is already running for this database")


@dataclass(slots=True)
class _Worker:
    run: UUID
    memory_bytes: int
    process: subprocess.Popen[bytes]
    errors: IO[bytes]
    stopping: bool = False


class _Signals:
    """Notes the signals that ask to stop, which may arrive during a query, and waits for them.

    They are not blocked, because the libraries have threads that would receive them anyway.
    """

    def __init__(self) -> None:
        self._stop = False
        # Python writes here when a signal arrives, so one that comes just before the wait ends it.
        self._received, written = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        signal.set_wakeup_fd(written, warn_on_full_buffer=False)
        signal.signal(signal.SIGCHLD, lambda number, frame: None)
        for number in (signal.SIGINT, signal.SIGTERM):
            signal.signal(number, self._request_stop)
        # ``nohup`` ignores it.
        if signal.getsignal(signal.SIGHUP) != signal.SIG_IGN:
            signal.signal(signal.SIGHUP, self._request_stop)

    def _request_stop(self, number: int, frame: FrameType | None) -> None:
        self._stop = True
        # A second one ends the process at once, in case a query never ends. Closing a terminal can
        # send several SIGHUP.
        if number != signal.SIGHUP:
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            signal.signal(signal.SIGTERM, signal.SIG_DFL)

    def stop_requested(self, timeout: float) -> bool:
        """Wait until a worker ends, the time passes, or a signal asks to stop."""
        if not self._stop and select.select([self._received], [], [], timeout)[0]:
            os.read(self._received, 4096)
        return self._stop


def supervise(settings: Settings) -> None:
    """Run the queued studies until SIGTERM, SIGINT, or SIGHUP, which closing the terminal sends.

    Raises ``SupervisorRunning`` if there is another one. If the connection is lost later, stops the
    workers, because another supervisor could then take the lock, and connects again.
    """
    signals = _Signals()
    connection: psycopg.Connection | None = _connect(settings)
    while connection is not None:
        try:
            with connection:
                _serve(connection, settings, signals)
            return
        except _CONNECTION_ERRORS as error:
            _log.error("connection lost, so the workers were stopped: %s", error)
        connection = _reconnect(settings, signals)


def _connect(settings: Settings) -> psycopg.Connection:
    connection = connect(settings.database_url)
    if not take_supervisor_lock(connection):
        connection.close()
        raise SupervisorRunning
    return connection


def _reconnect(settings: Settings, signals: _Signals) -> psycopg.Connection | None:
    """Try until it connects, or return ``None`` if it is told to stop."""
    while not signals.stop_requested(_RECONNECT_SECONDS):
        try:
            return _connect(settings)
        # The server may take some time to notice that the previous connection ended.
        except (*_CONNECTION_ERRORS, SupervisorRunning) as error:
            _log.error("cannot connect: %s", error)
    return None


def _serve(connection: psycopg.Connection, settings: Settings, signals: _Signals) -> None:
    if returned := return_running_batches(connection):
        _log.info("returned %d interrupted batches to the queue", returned)
    _log.info(
        "ready, with up to %d workers and %d MiB",
        settings.max_workers,
        settings.memory_limit_bytes // 2**20,
    )
    workers: dict[UUID, _Worker] = {}
    # Workers of each run that died before they claimed a batch, one after another.
    failed_starts: Counter[UUID] = Counter()
    try:
        while True:
            _supervise_once(connection, settings, workers, failed_starts)
            if signals.stop_requested(_POLL_SECONDS):
                break
    finally:
        for worker in workers.values():
            worker.process.kill()
        for worker in workers.values():
            worker.process.wait()
            worker.errors.close()
    try:
        return_running_batches(connection)
    except _CONNECTION_ERRORS as error:
        _log.warning("the next start will return the running batches to the queue: %s", error)
    _log.info("stopped")


def _supervise_once(
    connection: psycopg.Connection,
    settings: Settings,
    workers: dict[UUID, _Worker],
    failed_starts: Counter[UUID],
) -> None:
    _collect_ended(connection, workers, failed_starts)
    # A worker may claim after its run is read as ended, if the run is resumed before the worker is
    # killed. So may one of a supervisor that has lost the lock and does not know it yet.
    if returned := return_running_batches(connection, workers):
        _log.info("returned %d batches without a worker to the queue", returned)
    active = list_active_runs(connection)
    for run in failed_starts.keys() - {run.uuid for run in active}:
        del failed_starts[run]
    _stop_workers_of_ended_runs(connection, workers, active)
    _start_workers(connection, settings, workers, active)


def _collect_ended(
    connection: psycopg.Connection, workers: dict[UUID, _Worker], failed_starts: Counter[UUID]
) -> None:
    for worker_id, worker in list(workers.items()):
        status = worker.process.poll()
        if status is None:
            continue
        del workers[worker_id]
        with worker.errors:
            reason = _describe_end(status, worker)
        if worker.stopping:
            continue
        try:
            had_batch = return_dead_worker_batch(connection, worker.run, worker_id, reason)
        except RunNotFound:  # it was cancelled and deleted before this round
            continue
        if status == 0 or had_batch:
            del failed_starts[worker.run]
        else:
            failed_starts[worker.run] += 1
        if status != 0:
            _log.warning("a worker of run %s %s", worker.run, reason)
        if failed_starts[worker.run] == MAX_DEATHS:
            del failed_starts[worker.run]
            with suppress(RunNotFound):
                fail_run(
                    connection,
                    worker.run,
                    f"{MAX_DEATHS} workers died before they took a batch. The last one {reason}",
                )


def _describe_end(status: int, worker: _Worker) -> str:
    """Say how a worker ended, to follow the subject of a sentence."""
    if status == -signal.SIGABRT:
        text = (
            "was aborted (SIGABRT), which is how native code ends when it runs out of memory: its "
            f"limit was {worker.memory_bytes / 2**20:.0f} MiB"
        )
    elif status == -signal.SIGKILL:
        text = "was killed (SIGKILL), which is what Linux does when the computer has no memory left"
    elif status < 0:
        name = next((known.name for known in signal.Signals if known == -status), str(-status))
        text = f"was killed by signal {name}"
    else:
        text = f"ended with status {status}"
    size = worker.errors.seek(0, os.SEEK_END)
    worker.errors.seek(max(0, size - 2000))
    lines = worker.errors.read().decode(errors="replace").split("\n")
    last = next((line.strip() for line in reversed(lines) if line.strip()), None)
    return text if last is None else f"{text}. Its last message was: {last}"


def _stop_workers_of_ended_runs(
    connection: psycopg.Connection, workers: dict[UUID, _Worker], active: Iterable[ActiveRun]
) -> None:
    ended = {worker.run for worker in workers.values()} - {run.uuid for run in active}
    if ended:
        # The workers of a completed run end alone, and the last one is saving its summary.
        ended -= list_completed_runs(connection, ended)
    for worker in workers.values():
        if worker.run in ended and not worker.stopping:
            worker.stopping = True
            worker.process.kill()


def _start_workers(
    connection: psycopg.Connection,
    settings: Settings,
    workers: dict[UUID, _Worker],
    active: Iterable[ActiveRun],
) -> None:
    """Start workers in order of arrival, as long as they fit.

    It ends at the first run with a batch that has no worker, so a later run never takes the memory
    for which an earlier one is waiting.
    """
    for run in active:
        if run.paused:
            continue
        if run.worker_bytes > settings.memory_limit_bytes:
            with suppress(RunNotFound):
                fail_run(
                    connection,
                    run.uuid,
                    f"a worker of this run needs {run.worker_bytes / 2**20:.0f} MiB, but the "
                    f"memory limit is now {settings.memory_limit_bytes // 2**20} MiB. Increase "
                    "memory_limit_mb in the configuration file, restart the supervisor, and resume "
                    "the run, or run the study again",
                )
            continue
        alive = sum(worker.run == run.uuid for worker in workers.values())
        while alive < min(run.workers, run.unfinished_batches):
            used = sum(worker.memory_bytes for worker in workers.values())
            if (
                len(workers) >= settings.max_workers
                or used + run.worker_bytes > settings.memory_limit_bytes
            ):
                break
            worker_id = uuid4()
            workers[worker_id] = _start_worker(run, worker_id, settings.data_dir)
            alive += 1
        if alive < run.unfinished_batches:
            return


def _start_worker(run: ActiveRun, worker_id: UUID, data_dir: Path) -> _Worker:
    """Start a new interpreter, which inherits no connection, in its own session, so Ctrl+C in the
    terminal reaches only the supervisor."""
    errors = TemporaryFile()  # noqa: SIM115 - closed when the worker ends
    process = subprocess.Popen(
        [
            sys.executable,
            "-P",
            "-m",
            "fbf.api.worker",
            str(run.uuid),
            str(worker_id),
            str(os.getpid()),
            # Not read again from the file, which may have changed since the supervisor started.
            str(data_dir),
        ],
        env=os.environ | _ONE_THREAD,
        stdin=subprocess.DEVNULL,
        stdout=errors,
        stderr=errors,
        start_new_session=True,
    )
    return _Worker(run.uuid, run.worker_bytes, process, errors)
