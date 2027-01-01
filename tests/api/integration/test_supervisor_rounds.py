"""Rounds of the supervisor with a real queue and false processes, to choose what happens."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryFile
from typing import Any
from uuid import UUID

import psycopg
import pytest

from fbf.api import supervisor
from fbf.api.queue import ActiveRun, claim_batch, fail_run, list_active_runs
from fbf.api.runs import get_run, resume_run
from fbf.api.settings import Settings
from tests.api.support import create_run, running_workers, small_study


class _Process:
    """A process that ends when the test says so, or when it is killed."""

    status: int | None = None

    def poll(self) -> int | None:
        return self.status

    def kill(self) -> None:
        self.status = -9


class _Rounds:
    def __init__(self, connection: psycopg.Connection, settings: Settings) -> None:
        self.workers: dict[UUID, Any] = {}
        self._failed_starts: Counter[UUID] = Counter()
        self._connection, self._settings = connection, settings

    def next(self) -> None:
        supervisor._supervise_once(
            self._connection, self._settings, self.workers, self._failed_starts
        )

    def end_all(self, status: int) -> None:
        for worker in self.workers.values():
            worker.process.status = status


@pytest.fixture
def rounds(
    connection: psycopg.Connection, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> _Rounds:
    def start(run: ActiveRun, worker_id: UUID, data_dir: Path) -> supervisor._Worker:
        process: Any = _Process()
        return supervisor._Worker(run.uuid, run.worker_bytes, process, TemporaryFile())

    monkeypatch.setattr(supervisor, "_start_worker", start)
    return _Rounds(connection, settings)


def _after_reading(
    monkeypatch: pytest.MonkeyPatch, then: Callable[[], object]
) -> None:
    """Do something once, just after the supervisor has read the runs."""

    def read(connection: psycopg.Connection) -> tuple[ActiveRun, ...]:
        active = list_active_runs(connection)
        monkeypatch.setattr(supervisor, "list_active_runs", list_active_runs)
        then()
        return active

    monkeypatch.setattr(supervisor, "list_active_runs", read)


def test_a_worker_killed_after_its_run_was_resumed_does_not_keep_its_batch(
    connection: psycopg.Connection,
    settings: Settings,
    rounds: _Rounds,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = create_run(connection, small_study(), settings)
    rounds.next()
    (worker,) = rounds.workers
    fail_run(connection, run.uuid, "broken")

    def resume_and_claim() -> None:
        resume_run(connection, run.uuid)
        assert claim_batch(connection, run.uuid, worker) is not None

    _after_reading(monkeypatch, resume_and_claim)
    rounds.next()
    assert running_workers(connection, run) == [worker]
    rounds.next()

    assert running_workers(connection, run) == []
    assert connection.execute("SELECT sum(deaths) FROM batches").fetchone() == (0,)
    (other,) = rounds.workers
    # The batch of a live worker is not returned.
    batch = claim_batch(connection, run.uuid, other)
    assert batch is not None
    assert batch.index == 0
    rounds.next()
    assert running_workers(connection, run) == [other]


def test_failed_starts_are_forgotten_when_their_run_ends(
    connection: psycopg.Connection, settings: Settings, rounds: _Rounds
) -> None:
    run = create_run(connection, small_study(), settings, workers=4)
    rounds.next()
    assert len(rounds.workers) == 4
    rounds.end_all(status=1)
    rounds.next()
    assert get_run(connection, run.uuid).state == "failed"

    # The fourth death does not count for the resumed run, which needs three of its own.
    resume_run(connection, run.uuid)
    connection.execute("UPDATE runs SET workers = 1")
    for state in ("queued", "queued", "failed"):
        rounds.next()
        rounds.end_all(status=1)
        rounds.next()
        assert get_run(connection, run.uuid).state == state


@pytest.mark.parametrize(("state", "killed"), [("completed", False), ("cancelled", True)])
def test_only_the_workers_of_an_unfinished_run_are_killed_when_it_ends(
    connection: psycopg.Connection,
    settings: Settings,
    rounds: _Rounds,
    state: str,
    killed: bool,
) -> None:
    create_run(connection, small_study(), settings)
    rounds.next()
    (worker,) = rounds.workers.values()
    connection.execute("UPDATE runs SET state = %s", [state])
    rounds.next()
    # The last worker of a completed run is still saving its summary.
    assert (worker.process.status is not None) == killed
