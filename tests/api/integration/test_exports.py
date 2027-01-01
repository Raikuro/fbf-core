"""The CSV of a completed run: its exact bytes, its refusals, and a body that is cut."""

from __future__ import annotations

import csv
import io
import os
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import partial
from http.client import HTTPResponse, IncompleteRead
from pathlib import Path
from urllib.error import HTTPError
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Json

from fbf.api import exports
from fbf.api.app import create_app
from fbf.api.database import connect
from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import Run, delete_run, get_run, list_outcomes
from fbf.api.settings import Settings
from fbf.core import run_cohort_batch
from tests.api.support import (
    create_run,
    free_port,
    server_process,
    service_environment,
    shipped_study,
    wait_for_health,
    wait_until,
)

_BASE_URL = "http://127.0.0.1"


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        yield client


def _completed(
    connection: psycopg.Connection, settings: Settings, *, months: int = 3
) -> Run:
    """Return a completed run of two configurations, over cohorts from December 1928."""
    last = date(1929 + (months - 2) // 12, (months - 2) % 12 + 1, 1)
    study = shipped_study(
        "ern_grid.yaml",
        withdrawal_policy_values=(Decimal("0.04"),),
        allocation_policy_values=(Decimal("0.5"), Decimal("0.75")),
        horizon_years=(30,),
        final_value_target_values=(Decimal(0),),
        cohort_start_date=date(1928, 12, 1),
        cohort_end_date=last,
    )
    assert (len(study.param_configs), len(study.cohorts)) == (2, months)
    run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    return get_run(connection, run.uuid)


def _set_known_figures(connection: psycopg.Connection, run: Run) -> None:
    """Give a run of three cohorts figures that show every way of writing a value."""
    connection.execute(
        "UPDATE runs SET configurations = %s WHERE uuid = %s",
        [
            Json(
                [
                    {"equity_allocation": "0.4", "ltv_enforcement": True},
                    {"withdrawal_rate": "0.04", "horizon_years": 30, "name": 'a,"b"'},
                ]
            ),
            run.uuid,
        ],
    )
    connection.execute(
        "UPDATE outcomes SET success = cohort_index <> 1,"
        " failure_month = CASE WHEN cohort_index = 1 THEN 12 END,"
        " failure_state = CASE WHEN cohort_index = 1 THEN 'depleted' END,"
        " final_wealth = 100000.50 + cohort_index,"
        " max_drawdown = CASE WHEN cohort_index < 2 THEN 0.25::double precision END,"
        " months_simulated = 360"
    )


_PARAMETERS = "equity_allocation,ltv_enforcement,withdrawal_rate,horizon_years,name"
_SUMMARY_COLUMNS = (
    "simulations,successes,success_rate,lowest_final_wealth,median_final_wealth,"
    "highest_final_wealth,currency"
)
_OUTCOME_COLUMNS = (
    "cohort_index,cohort_date,success,failure_month,failure_state,final_wealth,"
    "max_drawdown,months_simulated"
)
_FIRST = "0,0.4,true,,,"
_SECOND = '1,,,0.04,30,"a,""b"""'
_OUTCOMES = (
    "0,1928-12-01,true,,,100000.50,0.25,360",
    "1,1929-01-01,false,12,depleted,100001.50,0.25,360",
    "2,1929-02-01,true,,,100002.50,,360",
)


def test_the_csv_of_every_configuration_and_of_one(
    client: TestClient,
    connection: psycopg.Connection,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(exports, "_PAGE", 4)  # two pages, and one configuration in both
    run = _completed(connection, settings)
    _set_known_figures(connection, run)
    path = f"/runs/{run.uuid}"

    summary = client.get(f"{path}/summary.csv")
    figures = "3,2,0.6667,100000.50,100001.500,100002.50,EUR"
    assert summary.headers["content-type"] == "text/csv; charset=utf-8"
    assert summary.content == (
        f"configuration_index,{_PARAMETERS},{_SUMMARY_COLUMNS}\n"
        f"{_FIRST},{figures}\n{_SECOND},{figures}\n"
    ).encode()
    outcomes = client.get(f"{path}/outcomes.csv")
    assert outcomes.headers["content-type"] == "text/csv; charset=utf-8"
    assert outcomes.content == (
        f"configuration_index,{_PARAMETERS},{_OUTCOME_COLUMNS}\n"
        + "".join(f"{start},{line}\n" for start in (_FIRST, _SECOND) for line in _OUTCOMES)
    ).encode()

    # One configuration has only its own parameters.
    chosen = {"configuration_index": 1}
    names = "withdrawal_rate,horizon_years,name"
    own = '1,0.04,30,"a,""b"""'
    assert client.get(f"{path}/summary.csv", params=chosen).content == (
        f"configuration_index,{names},{_SUMMARY_COLUMNS}\n{own},{figures}\n"
    ).encode()
    assert client.get(f"{path}/outcomes.csv", params=chosen).content == (
        f"configuration_index,{names},{_OUTCOME_COLUMNS}\n"
        + "".join(f"{own},{line}\n" for line in _OUTCOMES)
    ).encode()


def test_the_csv_has_the_values_of_the_json_answers(
    client: TestClient, connection: psycopg.Connection, settings: Settings
) -> None:
    run = _completed(connection, settings)
    path = f"/runs/{run.uuid}"
    results = client.get(f"{path}/results").json()["configurations"]
    outcomes = client.get(f"{path}/outcomes").json()["outcomes"]

    def text(value: object) -> str:
        if value is None:
            return ""
        return str(value).lower() if isinstance(value, bool) else str(value)

    rows = list(csv.DictReader(io.StringIO(client.get(f"{path}/outcomes.csv").text)))
    assert rows == [
        {
            name: text(value)
            for name, value in (results[item["configuration_index"]]["parameters"] | item).items()
        }
        for item in outcomes
    ]
    rows = list(csv.DictReader(io.StringIO(client.get(f"{path}/summary.csv").text)))
    assert [row["lowest_final_wealth"] for row in rows] == [
        item["lowest_final_wealth"] for item in results
    ]
    assert [row["median_final_wealth"] for row in rows] == [
        item["median_final_wealth"] for item in results
    ]


@pytest.mark.parametrize("name", ["summary.csv", "outcomes.csv"])
def test_refusals_of_a_csv(
    client: TestClient, connection: psycopg.Connection, settings: Settings, name: str
) -> None:
    unfinished = create_run(connection, shipped_study("ern_part49.yaml"), settings)
    response = client.get(f"/runs/{unfinished.uuid}/{name}")
    assert response.status_code == 409
    assert response.json() == {
        "error": {
            "code": "run_incomplete",
            "message": f"run {unfinished.uuid} is queued, and it can be exported when it is "
            "completed",
        }
    }

    missing = client.get(f"/runs/{uuid4()}/{name}")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "run_not_found")

    run = _completed(connection, settings)
    for index in (2, -1, 2**31, "x"):
        response = client.get(f"/runs/{run.uuid}/{name}", params={"configuration_index": index})
        assert response.status_code == 422, index
        assert response.json()["error"]["code"] == "validation_error"


def test_the_simulations_are_read_as_they_are_sent(
    connection: psycopg.Connection, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _completed(connection, settings)
    monkeypatch.setattr(exports, "_PAGE", 2)
    pages: list[int] = []

    def counted(*args: object, **kwargs: object) -> object:
        page = list_outcomes(*args, **kwargs)  # type: ignore[arg-type]
        pages.append(len(page))
        return page

    monkeypatch.setattr(exports, "list_outcomes", counted)
    chunks = exports.outcomes_csv(partial(connect, settings.database_url), run.uuid, None)
    assert next(chunks).startswith(b"configuration_index,")
    assert pages == []
    assert next(chunks).count(b"\n") == 2
    assert pages == [2]
    assert b"".join(chunks).count(b"\n") == 4
    assert pages == [2, 2, 2, 0]


def test_only_some_connections_can_send_simulations_at_once(
    client: TestClient, connection: psycopg.Connection, settings: Settings
) -> None:
    run = _completed(connection, settings)
    connect_here = partial(connect, settings.database_url)
    taken = [
        exports.outcomes_csv(connect_here, run.uuid, None)
        for _ in range(exports.MAX_OUTCOME_STREAMS)
    ]
    try:
        for chunks in taken:
            next(chunks)
        response = client.get(f"/runs/{run.uuid}/outcomes.csv")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "busy"
        assert int(response.headers["retry-after"]) > 0
        assert client.get(f"/runs/{run.uuid}/summary.csv").status_code == 200
    finally:
        for chunks in taken:
            chunks.close()
    # Refusals give their place back too.
    for _ in range(2 * exports.MAX_OUTCOME_STREAMS):
        assert client.get(f"/runs/{uuid4()}/outcomes.csv").status_code == 404
    assert client.get(f"/runs/{run.uuid}/outcomes.csv").status_code == 200


@contextmanager
def _slow_server(settings: Settings, tmp_path: Path) -> Iterator[str]:
    """Run a real server that reads one simulation every 0.05 s, and yield its address."""
    # Loaded by the interpreter, not by the service.
    shim = tmp_path / "shim"
    shim.mkdir()
    shim.joinpath("sitecustomize.py").write_text(
        "import time\n"
        "import fbf.api.exports as exports\n"
        "list_outcomes = exports.list_outcomes\n"
        "def slow(*args, **kwargs):\n"
        "    time.sleep(0.05)\n"
        "    return list_outcomes(*args, **kwargs)\n"
        "exports.list_outcomes = slow\n"
        "exports._PAGE = 1\n"
    )
    port = free_port()
    environment = service_environment(replace(settings, port=port), tmp_path)
    environment["PYTHONPATH"] = f"{shim}:{os.environ['PYTHONPATH']}"
    base = f"{_BASE_URL}:{port}"
    with server_process("serve", environment, tmp_path / "serve.log"):
        wait_for_health(base)
        yield base


def _open(base: str, uuid: UUID) -> HTTPResponse:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    response: HTTPResponse = opener.open(
        f"{base}/runs/{uuid}/outcomes.csv", timeout=30
    )
    return response


def _transactions(connection: psycopg.Connection) -> int:
    row = connection.execute(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
        " AND pid <> pg_backend_pid() AND xact_start IS NOT NULL"
    ).fetchone()
    assert row is not None
    return int(row[0])


def test_a_client_that_goes_away_gives_the_connection_back(
    connection: psycopg.Connection, settings: Settings, tmp_path: Path
) -> None:
    run = _completed(connection, settings, months=24)  # 2.4 s to send it whole
    with _slow_server(settings, tmp_path) as base:
        # More times than there are places: one that stayed taken would give a 503.
        for _ in range(exports.MAX_OUTCOME_STREAMS + 1):
            response = _open(base, run.uuid)
            assert response.read(1)
            assert _transactions(connection) == 1
            response.close()
            wait_until(lambda: _transactions(connection) == 0, "the end of the transaction")


@pytest.mark.parametrize("failure", ["deleted_rows", "database"])
def test_a_client_sees_that_a_csv_was_cut(
    connection: psycopg.Connection, settings: Settings, tmp_path: Path, failure: str
) -> None:
    run = _completed(connection, settings, months=24)
    with _slow_server(settings, tmp_path) as base:
        if failure == "deleted_rows":
            # The figures are saved, and then there are fewer simulations than they say.
            urllib.request.urlopen(f"{base}/runs/{run.uuid}/summary.csv", timeout=30).close()
            connection.execute("DELETE FROM outcomes WHERE cohort_index = 3")
        with _open(base, run.uuid) as response:
            assert response.status == 200
            assert response.headers["transfer-encoding"] == "chunked"
            assert response.read(1)
            if failure == "database":
                connection.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                    " WHERE datname = current_database() AND pid <> pg_backend_pid()"
                )
            with pytest.raises(IncompleteRead):
                response.read()
        # The server goes on.
        with pytest.raises(HTTPError, match="404"):
            _open(base, uuid4())


def test_a_run_deleted_while_it_is_sent_gives_the_whole_file(
    connection: psycopg.Connection, settings: Settings
) -> None:
    run = _completed(connection, settings)
    chunks = exports.outcomes_csv(partial(connect, settings.database_url), run.uuid, None)
    first = next(chunks)
    delete_run(connection, run.uuid)
    assert (first + b"".join(chunks)).count(b"\n") == run.units + 1
