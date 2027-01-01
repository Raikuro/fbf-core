"""One trajectory calculation at a time, a few requests waiting, and no connection held."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api import trajectories
from fbf.api.app import create_app
from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import Run, open_run_study
from fbf.api.settings import Settings
from fbf.core import run_cohort_batch, run_trajectories
from tests.api.support import create_run, small_study, wait_until

_BASE_URL = "http://127.0.0.1"
_PARAMS = {"configuration_index": 0, "first_cohort": 0}


def _saved_run(connection: psycopg.Connection, settings: Settings) -> Run:
    study = small_study(last=date(1928, 12, 1))
    run = create_run(connection, study, settings)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    return run


def test_the_requests_over_the_limit_are_busy_and_the_server_still_answers(
    settings: Settings, connection: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _saved_run(connection, settings)
    accepted = 1 + trajectories.MAX_WAITING
    release, second = threading.Event(), threading.Event()
    opened: list[object] = []
    entered: list[object] = []

    def counted_open(*args: Any) -> Any:
        opened.append(None)
        return open_run_study(*args)

    def held(*args: Any) -> Any:
        entered.append(None)
        if len(entered) > 1:
            second.set()
        assert release.wait(30)
        return run_trajectories(*args)

    monkeypatch.setattr(trajectories, "open_run_study", counted_open)
    monkeypatch.setattr(trajectories, "run_trajectories", held)
    url = f"/runs/{run.uuid}/trajectories"
    with (
        TestClient(create_app(settings), base_url=_BASE_URL) as client,
        ThreadPoolExecutor(max_workers=accepted + 3) as threads,
    ):
        try:
            requests = [
                threads.submit(client.get, url, params=_PARAMS) for _ in range(accepted + 3)
            ]
            wait_until(lambda: sum(item.done() for item in requests) == 3, "the busy answers")
            wait_until(lambda: len(opened) == accepted and entered, "the accepted requests")
            busy = [item.result() for item in requests if item.done()]
            # A second calculation must not start while the first one is held.
            assert not second.wait(0.5)
            assert client.get("/health").status_code == 200
            assert len(opened) == accepted
        finally:
            release.set()
        answers = [item.result() for item in requests]
    for response in busy:
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "busy"
        assert int(response.headers["retry-after"]) > 0
    assert sorted(response.status_code for response in answers) == [200] * accepted + [503] * 3


def test_no_database_connection_is_held_while_calculating(
    settings: Settings, connection: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _saved_run(connection, settings)
    held: list[int] = []
    app = create_app(settings)

    def observed(*args: Any) -> Any:
        stats = app.state.pool.get_stats()
        held.append(stats["pool_size"] - stats["pool_available"])
        return run_trajectories(*args)

    monkeypatch.setattr(trajectories, "run_trajectories", observed)
    with TestClient(app, base_url=_BASE_URL) as client:
        response = client.get(f"/runs/{run.uuid}/trajectories", params=_PARAMS)
    assert response.status_code == 200, response.text
    assert held == [0]
