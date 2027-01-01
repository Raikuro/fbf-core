"""Definitions with odd values, missing data files, and the planned number of workers."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from shutil import copytree
from typing import Any
from uuid import uuid4

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.queue import claim_batch, save_batch
from fbf.api.settings import Settings
from fbf.core import OpenStudy, run_cohort_batch
from tests.api.support import create_run, shipped_study, small_study

_BASE_URL = "http://127.0.0.1"


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        yield client


def _post(client: TestClient, path: str, text: str) -> httpx2.Response:
    response: httpx2.Response = client.post(
        path, content=text.encode(), headers={"Content-Type": "application/json"}
    )
    return response


def _changed(key: str, value: Any, study: OpenStudy | None = None) -> str:
    """Return the text of a study with one value of its configuration replaced."""
    study = study or small_study(last=date(1928, 12, 1))
    payload = json.loads(study.definition.to_text())
    assert key in payload["config"]
    payload["config"][key] = value
    return json.dumps(payload)


@pytest.mark.parametrize(
    ("text", "status"),
    [
        pytest.param("[" * 200_000, 400, id="nested-arrays"),
        pytest.param('{"a":' * 200_000, 400, id="nested-objects"),
        pytest.param(_changed("name", "bad\ud800"), 400, id="lone-surrogate"),
        pytest.param(_changed("horizon_years", []), 400, id="no-horizons"),
        pytest.param(_changed("horizon_years", [0]), 400, id="zero-horizon"),
        pytest.param(_changed("horizon_years", [-1]), 400, id="negative-horizon"),
        pytest.param(_changed("horizon_years", [10**30]), 422, id="horizon-10^30"),
        pytest.param(_changed("horizon_years", [2**31]), 422, id="horizon-2^31"),
        pytest.param(
            _changed("cohort_horizon_years", -1, shipped_study("ern_part2.yaml")),
            400,
            id="negative-cohort-horizon",
        ),
        pytest.param(_changed("experiments", []), 422, id="no-experiments"),
    ],
)
def test_an_odd_definition_is_refused(client: TestClient, text: str, status: int) -> None:
    for path in ("/estimates", "/runs"):
        response = _post(client, path, text)
        assert response.status_code == status, response.text
        assert response.json()["error"]["code"] in {"invalid_definition", "definition_cannot_run"}


def test_a_study_without_an_executor_is_refused_before_it_is_stored(client: TestClient) -> None:
    for path in ("/estimates", "/runs"):
        response = _post(client, path, _changed("withdrawal_policy_type", "Part49WithdrawalPolicy"))
        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["code"] == "definition_cannot_run"
        assert "does not support this study yet" in error["message"]
    assert client.get("/runs").json()["runs"] == []


def test_more_equity_than_wealth_needs_a_loan(client: TestClient) -> None:
    for path in ("/estimates", "/runs"):
        response = _post(client, path, _changed("allocation_policy_values", ["1.5"]))
        assert response.status_code == 400, response.text
        error = response.json()["error"]
        assert error["code"] == "invalid_definition"
        assert "declare it under loans" in error["message"]
    assert client.get("/runs").json()["runs"] == []


@pytest.mark.parametrize("amount", ["0", "-5"])
def test_a_capital_that_is_not_above_0_is_refused(client: TestClient, amount: str) -> None:
    payload = json.loads(small_study(last=date(1928, 12, 1)).definition.to_text())
    payload["initial_wealth"]["amount"] = amount
    for path in ("/estimates", "/runs"):
        response = _post(client, path, json.dumps(payload))
        assert response.status_code == 400, response.text
        error = response.json()["error"]
        assert error["code"] == "invalid_definition"
        assert "initial_wealth: must be above 0" in error["message"]
    assert client.get("/runs").json()["runs"] == []


def test_a_lone_surrogate_in_a_parameter_is_400(client: TestClient) -> None:
    # It would be stored, and then the results of the run could not be written.
    study = shipped_study("ern_part20.yaml")
    payload = json.loads(study.definition.to_text())
    payload["config"]["explicit_configurations"][0]["mode"] = "\ud800"
    response = _post(client, "/runs", json.dumps(payload))
    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "invalid_definition"


def test_missing_data_files_are_reported_without_their_path(
    settings: Settings, connection: psycopg.Connection, tmp_path: Path
) -> None:
    study = small_study(last=date(1928, 12, 1))
    run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    data = tmp_path / "data"
    copytree(settings.data_dir, data)
    (data / "cpi.csv").unlink()

    with TestClient(create_app(replace(settings, data_dir=data)), base_url=_BASE_URL) as client:
        answers = [
            (_post(client, path, study.definition.to_text()), 503)
            for path in ("/runs", "/estimates")
        ]
        trajectories = client.get(
            f"/runs/{run.uuid}/trajectories",
            params={"configuration_index": 0, "first_cohort": 0},
        )
        answers.append((trajectories, 409))
    for response, status in answers:
        assert response.status_code == status, response.text
        assert response.json()["error"]["code"] == "data_unavailable"
        assert str(tmp_path) not in response.text
        assert "cpi.csv" not in response.text


def test_answers_never_plan_more_workers_than_the_setting(
    settings: Settings, connection: psycopg.Connection
) -> None:
    study = shipped_study("ern_grid.yaml")
    text = study.definition.to_text()
    for max_workers, expected in ((3, 3), (1, 1)):
        limited = replace(settings, max_workers=max_workers, memory_limit_bytes=2**34)
        with TestClient(create_app(limited), base_url=_BASE_URL) as client:
            assert _post(client, "/estimates", text).json()["workers"] == expected
            created = _post(client, "/runs", text).json()
            assert created["workers"] == expected
            assert client.get(f"/runs/{created['uuid']}").json()["workers"] == expected
            assert client.get("/runs").json()["runs"][0]["workers"] == expected
    stored = connection.execute("SELECT max(workers) FROM runs").fetchone()
    assert stored is not None
    assert stored[0] > 3
