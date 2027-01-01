"""Saved summaries, and runs deleted while something else uses them."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from threading import Event, Thread
from types import ModuleType
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api import app as app_module, exports, trajectories
from fbf.api.app import create_app
from fbf.api.database import connect, snapshot
from fbf.api.queue import BatchLost, claim_batch, save_batch
from fbf.api.runs import (
    Run,
    RunNotFound,
    RunState,
    RunStateError,
    cancel_run,
    delete_run,
    get_run,
    list_outcomes,
    pause_run,
    store_summary,
    summarize_results,
)
from fbf.api.settings import Settings
from fbf.core import OpenStudy, run_cohort_batch
from tests.api.conftest import StartSupervisor
from tests.api.support import create_run, small_study, wait_at, wait_for_state, wait_until

_TABLES = ("outcomes", "summaries", "batches", "runs")


def _completed(connection: psycopg.Connection, settings: Settings, study: OpenStudy) -> Run:
    run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    assert save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    return get_run(connection, run.uuid)


def _rows(connection: psycopg.Connection, table: str) -> int:
    row = connection.execute(f"SELECT count(*) FROM {table}").fetchone()
    assert row is not None
    count: int = row[0]
    return count


def test_the_saved_summary_equals_the_calculated_one(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1929, 3, 1))
    run = _completed(connection, settings, study)
    connection.execute("UPDATE outcomes SET max_drawdown = NULL WHERE configuration_index = 1")
    calculated = summarize_results(connection, run.uuid)

    store_summary(connection, run.uuid)
    store_summary(connection, run.uuid)

    assert _rows(connection, "summaries") == len(study.param_configs)
    connection.execute("DELETE FROM outcomes")  # so that only the saved one can answer
    assert summarize_results(connection, run.uuid) == calculated


def test_an_unfinished_run_has_no_saved_summary(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1929, 1, 1))
    run = create_run(connection, study, settings)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    assert not save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    store_summary(connection, run.uuid)
    assert _rows(connection, "summaries") == 0


def test_the_last_worker_saves_the_summary(
    connection: psycopg.Connection, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    study = small_study()
    run = create_run(connection, study, settings, workers=2)
    start_supervisor()
    wait_for_state(connection, run, "completed")
    wait_until(lambda: _rows(connection, "summaries"), "the summary")
    assert _rows(connection, "summaries") == len(study.param_configs)


def test_the_first_reader_saves_a_missing_summary(
    connection: psycopg.Connection, settings: Settings
) -> None:
    run = _completed(connection, settings, small_study(last=date(1928, 12, 1)))
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        first = client.get(f"/runs/{run.uuid}/results").json()
        assert _rows(connection, "summaries") == len(first["configurations"])
        assert client.get(f"/runs/{run.uuid}/results").json() == first


def test_a_deleted_run_leaves_nothing_and_the_others_stay(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1928, 12, 1))
    kept, deleted = (_completed(connection, settings, study) for _ in range(2))
    store_summary(connection, kept.uuid)
    before = {table: _rows(connection, table) for table in _TABLES}
    store_summary(connection, deleted.uuid)

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        path = f"/runs/{deleted.uuid}"
        response = client.delete(path)
        assert (response.status_code, response.content) == (204, b"")
        assert client.delete(path).status_code == 404
        for name in ("", "/results", "/outcomes", "/definition"):
            assert client.get(path + name).status_code == 404

    assert {table: _rows(connection, table) for table in _TABLES} == before | {
        "outcomes": before["outcomes"] // 2,
        "batches": 1,
        "runs": 1,
    }
    assert summarize_results(connection, kept.uuid).complete


@pytest.mark.parametrize("state", ["queued", "running", "paused"])
def test_an_active_run_is_not_deleted(
    connection: psycopg.Connection, settings: Settings, state: RunState
) -> None:
    run = create_run(connection, small_study(), settings)
    if state != "queued":
        claim_batch(connection, run.uuid, uuid4())
    if state == "paused":
        pause_run(connection, run.uuid)
    with pytest.raises(RunStateError, match=f"is {state}, so it cannot be deleted"):
        delete_run(connection, run.uuid)
    assert _rows(connection, "batches") == run.batches_total


def test_a_batch_of_a_deleted_run_is_lost(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1928, 12, 1))
    run = create_run(connection, study, settings)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    cancel_run(connection, run.uuid)
    delete_run(connection, run.uuid)
    with pytest.raises(BatchLost):
        save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    assert _rows(connection, "outcomes") == 0


def test_deleting_a_run_does_not_stop_the_supervisor(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    gate = tmp_path / "gate"
    supervisor = start_supervisor(fault=wait_at(gate, 0))
    for _ in range(4):
        gate.touch()
        run = create_run(connection, small_study(), settings, workers=2)
        wait_for_state(connection, run, "running")
        cancel_run(connection, run.uuid)
        gate.unlink()  # the workers may end alone, before the supervisor sees the cancellation
        delete_run(connection, run.uuid)

    last = create_run(connection, small_study(), settings)
    wait_for_state(connection, last, "completed")
    assert supervisor.process.poll() is None


def test_a_summary_and_a_deletion_at_once_leave_nothing(
    connection: psycopg.Connection, settings: Settings
) -> None:
    run = _completed(connection, settings, small_study(last=date(1928, 12, 1)))
    started = Event()

    def summarize() -> None:
        with connect(settings.database_url) as own:
            started.set()
            store_summary(own, run.uuid)

    with connection.transaction():
        connection.execute("SELECT FROM runs WHERE uuid = %s FOR UPDATE", [run.uuid])
        thread = Thread(target=summarize)
        thread.start()
        started.wait()
        # It has calculated the figures, and waits for the lock to check that the run exists.
        with connect(settings.database_url) as other:
            wait_until(
                lambda: other.execute(
                    "SELECT FROM pg_stat_activity WHERE datname = current_database()"
                    " AND wait_event_type = 'Lock'"
                ).fetchone() is not None,
                "the summary to wait",
            )
        delete_run(connection, run.uuid)
    thread.join()
    assert {_rows(connection, table) for table in _TABLES} == {0}


def test_a_reader_sees_a_run_whole_or_not_at_all(
    connection: psycopg.Connection, settings: Settings
) -> None:
    run = _completed(connection, settings, small_study(last=date(1928, 12, 1)))
    with connect(settings.database_url) as reader:
        with snapshot(reader):
            assert get_run(reader, run.uuid).state == "completed"
            delete_run(connection, run.uuid)
            assert len(list_outcomes(reader, run.uuid)) == run.units
        with pytest.raises(RunNotFound):
            get_run(reader, run.uuid)


@pytest.mark.parametrize(
    ("path", "module", "reader"),
    [
        ("/results", app_module, "summarize_results"),
        ("/outcomes", app_module, "get_cohorts"),
        ("/highest-rates?target=0.95", app_module, "find_highest_rates"),
        ("/trajectories?configuration_index=0&first_cohort=0", trajectories, "get_cohorts"),
        ("/summary.csv", exports, "summarize_results"),
        ("/outcomes.csv", exports, "get_cohorts"),
    ],
)
def test_each_route_answers_whole_when_the_run_is_deleted_meanwhile(
    connection: psycopg.Connection,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    module: ModuleType,
    reader: str,
) -> None:
    run = _completed(connection, settings, small_study(last=date(1928, 12, 1)))
    original = getattr(module, reader)

    def delete_after(own: psycopg.Connection, uuid: UUID, *rest: object) -> object:
        get_run(own, uuid)  # so the snapshot exists before the deletion
        delete_run(connection, uuid)
        return original(own, uuid, *rest)

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        whole = client.get(f"/runs/{run.uuid}{path}")
        assert whole.status_code == 200
        monkeypatch.setattr(module, reader, delete_after)
        during = client.get(f"/runs/{run.uuid}{path}")
        assert (during.status_code, during.content) == (200, whole.content)
        assert client.get(f"/runs/{run.uuid}").status_code == 404
