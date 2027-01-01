"""A study with too many configurations is refused before they are built."""

from __future__ import annotations

import json
import resource
import time
from dataclasses import replace
from pathlib import Path

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.settings import Settings
from tests.api.support import (
    STUDIES,
    free_port,
    server_process,
    service_environment,
    shipped_study,
    small_study,
    store_study_files,
    wait_for_health,
)

_BASE_URL = "http://127.0.0.1"
_JSON = {"Content-Type": "application/json"}


def _post(client: TestClient, path: str, text: str) -> httpx2.Response:
    response: httpx2.Response = client.post(path, content=text.encode(), headers=_JSON)
    return response


def test_the_limit_itself_is_accepted_and_one_more_is_refused(
    settings: Settings, connection: psycopg.Connection
) -> None:
    study = small_study()
    text, count = study.definition.to_text(), len(study.param_configs)
    for limit, accepted in ((count, True), (count - 1, False)):
        limited = replace(settings, max_configurations=limit)
        with TestClient(create_app(limited), base_url=_BASE_URL) as client:
            for path, status in (("/estimates", 200), ("/runs", 202)):
                response = _post(client, path, text)
                assert response.status_code == (status if accepted else 422), response.text
                if not accepted:
                    error = response.json()["error"]
                    assert error["code"] == "too_many_configurations"
                    assert f"{count:,}" in error["message"]
                    assert f"{limit:,}" in error["message"]
    stored = connection.execute("SELECT count(*) FROM runs").fetchone()
    assert stored == (1,)


@pytest.mark.parametrize("name", sorted(path.name for path in STUDIES.glob("*.yaml")))
def test_every_shipped_study_is_accepted_with_the_default_limit(
    connection: psycopg.Connection, settings: Settings, name: str
) -> None:
    assert settings.max_configurations == 10_000
    study = shipped_study(name)
    store_study_files(connection, study)
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        response = _post(client, "/estimates", study.definition.to_text())
    assert response.status_code == 200, response.text


def test_a_body_of_one_mebibyte_does_not_use_the_memory_of_the_computer(
    settings: Settings, tmp_path: Path
) -> None:
    payload = json.loads(small_study().definition.to_text())
    crossed = json.loads(json.dumps(payload))
    values = [f"0.{index:06}" for index in range(1, 40_001)]
    crossed["config"]["withdrawal_policy_values"] = values
    crossed["config"]["final_value_target_values"] = values
    one_axis = json.loads(json.dumps(payload))
    one_axis["config"]["withdrawal_policy_values"] = values + [
        f"0.1{index:06}" for index in range(1, 40_001)
    ]
    port = free_port()
    environment = service_environment(replace(settings, port=port), tmp_path)
    with server_process("serve", environment, tmp_path / "serve.log") as server:
        wait_for_health(f"{_BASE_URL}:{port}")
        # Far more than the server needs, and far less than these configurations would.
        limit = 1024 * 2**20
        resource.prlimit(server.pid, resource.RLIMIT_DATA, (limit, limit))
        for definition in (crossed, one_axis):
            body = json.dumps(definition, separators=(",", ":"))
            assert 700_000 < len(body) < 2**20
            start = time.monotonic()
            response = httpx2.post(
                f"{_BASE_URL}:{port}/runs", content=body, headers=_JSON, timeout=30
            )
            assert response.status_code == 422, response.text
            assert response.json()["error"]["code"] == "too_many_configurations"
            assert time.monotonic() - start < 10
        assert server.poll() is None


def test_large_parameters_are_refused_within_the_limit(settings: Settings) -> None:
    payload = json.loads(shipped_study("ern_part20.yaml").definition.to_text())
    entry = payload["config"]["explicit_configurations"][0]
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        for extra in ({f"k{index}": 0 for index in range(50_000)}, {"note": "x" * 900_000}):
            payload["config"]["explicit_configurations"] = [entry | extra]
            response = _post(client, "/runs", json.dumps(payload))
            assert response.status_code == 400, response.text[:500]
            assert response.json()["error"]["code"] == "invalid_definition"
