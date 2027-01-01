"""HTTP routes, errors, limits, and security, with the real PostgreSQL server."""

from __future__ import annotations

import logging
import signal
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from statistics import median
from uuid import UUID, uuid4

import httpx2
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

from fbf.api import app as app_module
from fbf.api.app import create_app
from fbf.api.database import connect, take_supervisor_lock
from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import Run, get_run
from fbf.api.settings import Settings
from fbf.core import OpenStudy, run_cohort_batch
from tests.api.conftest import StartSupervisor
from tests.api.support import create_run, expected_outcomes, small_study, wait_until

_BASE_URL = "http://127.0.0.1"


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        yield client


def _text(study: OpenStudy) -> str:
    text: str = study.definition.to_text()
    return text


def _post_definition(client: TestClient, text: str, path: str = "/runs") -> httpx2.Response:
    response: httpx2.Response = client.post(
        path,
        content=text.encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    return response


def _saved_run(
    connection: psycopg.Connection,
    settings: Settings,
    study: OpenStudy | None = None,
) -> tuple[OpenStudy, Run]:
    study = small_study(last=date(1928, 12, 1)) if study is None else study
    run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    return study, get_run(connection, run.uuid)


def test_health_reports_both_versions_and_503_without_database(settings: Settings) -> None:
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert set(response.json()) == {"version", "core_version", "supervisor_running"}
    assert response.json()["core_version"]

    missing = replace(settings, database_url="postgresql://fbf:secret@127.0.0.1:1/fbf")
    with TestClient(create_app(missing), base_url=_BASE_URL) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
    assert "secret" not in response.text


def test_health_says_whether_a_supervisor_is_running(
    client: TestClient, settings: Settings, start_supervisor: StartSupervisor
) -> None:
    def running() -> bool:
        return client.get("/health").json()["supervisor_running"] is True

    assert not running()
    # The advisory locks of another database, or with another key, are not a supervisor.
    with connect(settings.database_url) as same:
        same.execute("SELECT pg_advisory_lock(1)")
        assert not running()
    with psycopg.connect(make_conninfo(settings.database_url, dbname="postgres")) as other:
        assert take_supervisor_lock(other)
        assert not running()

    supervisor = start_supervisor()
    supervisor.wait_for_log("ready")
    assert running()
    supervisor.stop(signal.SIGKILL)
    wait_until(lambda: not running(), "the end of the lock")


def test_estimates_stores_nothing_and_reports_plan(
    client: TestClient, connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1929, 1, 1))
    response = _post_definition(client, _text(study), "/estimates")
    assert response.status_code == 200
    body = response.json()
    assert body["simulations"] == len(study.cohorts) * len(study.param_configs)
    assert body["batches"] >= 1
    assert body["workers"] >= 1
    assert body["batch_bytes"] > 0
    assert connection.execute("SELECT count(*) FROM runs").fetchone() == (0,)
    assert connection.execute("SELECT count(*) FROM studies").fetchone() == (0,)


def test_post_run_returns_202_at_once_and_is_readable_from_a_new_app(
    client: TestClient, settings: Settings
) -> None:
    study = small_study(last=date(1928, 12, 1))
    text = _text(study)
    response = _post_definition(client, text)
    assert response.status_code == 202
    run = response.json()
    assert run["state"] == "queued"
    assert run["uuid"]
    assert response.headers["location"] == f"/runs/{run['uuid']}"
    assert datetime.fromisoformat(run["created_at"]).tzinfo is not None
    assert run["started_at"] is None
    assert run["finished_at"] is None
    assert run["batches_total"] >= 1
    assert run["batches_completed"] == 0
    assert "progress" not in run
    assert "times" not in run
    assert run["estimate"]["batch_bytes"] > 0
    assert run["error"] is None

    with TestClient(create_app(settings), base_url=_BASE_URL) as other:
        read = other.get(f"/runs/{run['uuid']}")
        definition = other.get(f"/runs/{run['uuid']}/definition")
    assert read.status_code == 200
    assert read.json()["uuid"] == run["uuid"]
    assert read.json()["state"] == "queued"
    assert definition.status_code == 200
    assert definition.content == text.encode("utf-8")


def test_definition_is_returned_byte_for_byte(client: TestClient) -> None:
    study = small_study(last=date(1928, 12, 1))
    text = _text(study)
    response = _post_definition(client, text)
    assert response.status_code == 202
    uuid = response.json()["uuid"]
    assert client.get(f"/runs/{uuid}/definition").content == text.encode("utf-8")


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("not json", 400),
        ("{}", 400),
        ("[]", 400),
    ],
)
def test_bad_definition_text_is_400(client: TestClient, body: str, status: int) -> None:
    response = _post_definition(client, body)
    assert response.status_code == status
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message"}
    assert response.json()["error"]["code"] == "invalid_definition"


def test_a_nul_in_the_study_name_is_400_not_500(client: TestClient) -> None:
    study = small_study(
        last=date(1928, 12, 1),
    )
    config = replace(study.definition.config, name="bad\x00name")
    text = replace(study.definition, config=config).to_text()
    assert "\\u0000" in text
    response = _post_definition(client, text)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_definition"


def test_a_definition_that_cannot_run_is_422(client: TestClient, settings: Settings) -> None:
    study = small_study(last=date(1928, 12, 1))
    text = _text(study)
    small = replace(settings, memory_limit_bytes=100 * 2**20)
    with TestClient(create_app(small), base_url=_BASE_URL) as tiny:
        response = _post_definition(tiny, text)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "definition_cannot_run"

    # Its cohorts start in 1928, and no month from then on has 200 years of data after it.
    config = replace(
        study.definition.config,
        horizon_years=(200,),
        cohort_horizon_years=None,
        cohort_end_date=None,
    )
    too_long = replace(study.definition, config=config).to_text()
    for path in ("/runs", "/estimates"):
        response = _post_definition(client, too_long, path)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "definition_cannot_run"
        assert "1928-12-01" in response.json()["error"]["message"]


def test_runs_are_listed_newest_first_with_pages_and_state_filter(
    client: TestClient,
) -> None:
    text = _text(small_study(last=date(1928, 12, 1)))
    uuids = []
    for _ in range(3):
        response = _post_definition(client, text)
        assert response.status_code == 202
        uuids.append(response.json()["uuid"])

    cancelled = client.post(f"/runs/{uuids[1]}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "cancelled"

    first = client.get("/runs", params={"limit": 2})
    assert first.status_code == 200
    assert [run["uuid"] for run in first.json()["runs"]] == [uuids[2], uuids[1]]
    assert first.json()["next"] == uuids[1]

    second = client.get("/runs", params={"limit": 2, "before": first.json()["next"]})
    assert [run["uuid"] for run in second.json()["runs"]] == [uuids[0]]
    assert second.json()["next"] is None

    filtered = client.get("/runs", params={"state": "cancelled"})
    assert [run["uuid"] for run in filtered.json()["runs"]] == [uuids[1]]

    for params in ({"limit": 0}, {"limit": 201}, {"state": "unknown"}, {"before": "bad"}):
        bad = client.get("/runs", params=params)
        assert bad.status_code == 422
        assert bad.json()["error"]["code"] == "validation_error"
    missing = client.get("/runs", params={"before": str(uuid4())})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "run_not_found"


def test_pause_resume_cancel_and_state_errors(client: TestClient) -> None:
    text = _text(small_study(last=date(1928, 12, 1)))
    uuid = _post_definition(client, text).json()["uuid"]

    paused = client.post(f"/runs/{uuid}/pause")
    assert paused.status_code == 200
    assert paused.json()["state"] == "paused"
    again = client.post(f"/runs/{uuid}/pause")
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "run_state"

    resumed = client.post(f"/runs/{uuid}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["state"] == "queued"
    bad_resume = client.post(f"/runs/{uuid}/resume")
    assert bad_resume.status_code == 409

    cancelled = client.post(f"/runs/{uuid}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["state"] == "cancelled"
    assert client.post(f"/runs/{uuid}/cancel").status_code == 409
    assert client.post(f"/runs/{uuid}/resume").status_code == 409

    for suffix in ("", "/pause", "/resume", "/cancel", "/definition", "/results", "/outcomes"):
        response = client.get(f"/runs/{uuid4()}{suffix}")
        if suffix in ("", "/definition", "/results", "/outcomes"):
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "run_not_found"
    for suffix in ("/pause", "/resume", "/cancel"):
        response = client.post(f"/runs/{uuid4()}{suffix}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "run_not_found"


def test_results_and_outcomes_of_an_unfinished_run_and_exact_decimals(
    client: TestClient,
    connection: psycopg.Connection,
    settings: Settings,
) -> None:
    study = small_study(last=date(1929, 1, 1))
    uuid = _post_definition(client, _text(study)).json()["uuid"]

    empty = client.get(f"/runs/{uuid}/results").json()
    assert empty["complete"] is False
    assert len(empty["configurations"]) == len(study.param_configs)
    assert all(item["simulations"] == 0 for item in empty["configurations"])
    assert all(item["lowest_final_wealth"] is None for item in empty["configurations"])
    assert all(item["mean_final_wealth"] is None for item in empty["configurations"])
    assert all(item["worst_drawdown"] is None for item in empty["configurations"])
    assert all(item["mean_max_drawdown"] is None for item in empty["configurations"])
    assert all(item["currency"] == "EUR" for item in empty["configurations"])
    assert client.get(f"/runs/{uuid}/outcomes").json() == {
        "complete": False,
        "outcomes": [],
        "next": None,
    }

    run = get_run(connection, UUID(uuid))
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))

    results = client.get(f"/runs/{uuid}/results")
    assert results.status_code == 200
    body = results.json()
    assert body["complete"] is True
    assert len(body["configurations"]) == len(study.param_configs)
    expected = expected_outcomes(study)
    by_configuration: dict[int, list[Decimal]] = {}
    drawdowns: dict[int, list[float]] = {}
    outcomes = client.get(f"/runs/{uuid}/outcomes").json()
    assert outcomes["complete"] is True
    assert outcomes["next"] is None
    assert len(outcomes["outcomes"]) == len(expected)
    for outcome in outcomes["outcomes"]:
        by_configuration.setdefault(outcome["configuration_index"], []).append(
            Decimal(outcome["final_wealth"])
        )
        if outcome["max_drawdown"] is not None:
            drawdowns.setdefault(outcome["configuration_index"], []).append(
                outcome["max_drawdown"]
            )

    for index, item in enumerate(body["configurations"]):
        assert item["configuration_index"] == index
        assert item["simulations"] == len(study.cohorts)
        wealth = by_configuration[index]
        assert Decimal(item["lowest_final_wealth"]) == min(wealth)
        assert Decimal(item["median_final_wealth"]) == median(wealth)
        assert Decimal(item["mean_final_wealth"]) == sum(wealth) / len(wealth)
        assert Decimal(item["highest_final_wealth"]) == max(wealth)
        values = drawdowns.get(index, [])
        assert item["worst_drawdown"] == (max(values) if values else None)
        assert item["mean_max_drawdown"] == (
            None
            if not values
            else float(sum(Decimal(str(d)) for d in values) / len(values))
        )
        assert item["parameters"]

    for item, outcome in zip(outcomes["outcomes"], expected, strict=True):
        assert item["configuration_index"] == outcome.configuration_index
        assert item["cohort_index"] == outcome.cohort_index
        assert item["cohort_date"] == study.cohorts[outcome.cohort_index].start_date.isoformat()
        assert item["final_wealth"] == str(outcome.final_wealth.amount)
        assert item["success"] == outcome.success
        assert item["failure_month"] == outcome.failure_month
        assert item["failure_state"] == outcome.failure_state
        assert item["max_drawdown"] == outcome.max_drawdown
        assert item["months_simulated"] == outcome.months_simulated


def test_outcomes_are_paged_and_filtered(
    client: TestClient,
    connection: psycopg.Connection,
    settings: Settings,
) -> None:
    study = small_study("ern_grid.yaml", last=date(1929, 1, 1))
    study, run = _saved_run(connection, settings, study)
    uuid = str(run.uuid)
    expected = expected_outcomes(study)
    collected = []
    after = None
    while True:
        params = {"limit": 50}
        if after is not None:
            params["after"] = after
        page = client.get(f"/runs/{uuid}/outcomes", params=params)
        assert page.status_code == 200
        collected.extend(page.json()["outcomes"])
        after = page.json()["next"]
        if after is None:
            break
    assert [(item["configuration_index"], item["cohort_index"]) for item in collected] == [
        (item.configuration_index, item.cohort_index) for item in expected
    ]

    one = client.get(
        f"/runs/{uuid}/outcomes",
        params={"configuration_index": 7, "limit": 3, "after": "7,0"},
    ).json()
    assert [(item["configuration_index"], item["cohort_index"]) for item in one["outcomes"]] == [
        (7, 1)
    ]
    bad_params: tuple[dict[str, int | str], ...] = (
        {"limit": 0},
        {"limit": 10_001},
        {"configuration_index": -1},
        {"after": "bad"},
        {"after": "7:0"},
        {"after": "[7, 0]"},
        {"after": "7,0,1"},
        {"after": "99999999999999999999,0"},
        {"configuration_index": 10**30},
    )
    for bad in bad_params:
        response = client.get(f"/runs/{uuid}/outcomes", params=bad)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_security_host_origin_content_type_and_body_size(client: TestClient) -> None:
    foreign_host = client.get("/health", headers={"Host": "example.com"})
    assert foreign_host.status_code == 403
    assert foreign_host.json()["error"]["code"] == "forbidden_host"

    local_host = client.get("/health", headers={"Host": "localhost:8765"})
    assert local_host.status_code == 200
    assert "access-control-allow-origin" not in local_host.headers

    text = _text(small_study(last=date(1928, 12, 1)))
    foreign_origin = client.post(
        "/runs",
        content=text.encode(),
        headers={"Content-Type": "application/json", "Origin": "http://example.com"},
    )
    assert foreign_origin.status_code == 403
    assert foreign_origin.json()["error"]["code"] == "forbidden_origin"
    assert "access-control-allow-origin" not in foreign_origin.headers

    local_origin = client.post(
        "/estimates",
        content=text.encode(),
        headers={"Content-Type": "application/json", "Origin": "http://localhost:3000"},
    )
    assert local_origin.status_code == 200
    assert "access-control-allow-origin" not in local_origin.headers

    for path in ("/runs", "/estimates"):
        wrong_type = client.post(
            path, content=text.encode(), headers={"Content-Type": "text/plain"}
        )
        assert wrong_type.status_code == 415
        assert wrong_type.json()["error"]["code"] == "unsupported_media_type"

    too_large = b" " * (1024 * 1024 + 1)
    with_length = client.post(
        "/runs",
        content=too_large,
        headers={"Content-Type": "application/json"},
    )
    assert with_length.status_code == 413
    assert with_length.json()["error"]["code"] == "payload_too_large"

    def chunks() -> Iterator[bytes]:
        for offset in range(0, len(too_large), 65536):
            yield too_large[offset : offset + 65536]

    without_length = client.post(
        "/runs",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert without_length.status_code == 413
    assert without_length.json()["error"]["code"] == "payload_too_large"


def test_fastapi_errors_have_the_same_envelope(client: TestClient) -> None:
    missing = client.get("/does-not-exist")
    assert missing.status_code == 404
    assert set(missing.json()["error"]) == {"code", "message"}

    invalid_uuid = client.get("/runs/not-a-uuid")
    assert invalid_uuid.status_code == 422
    assert invalid_uuid.json()["error"]["code"] == "validation_error"

    method = client.delete("/runs")
    assert method.status_code == 405
    assert method.json()["error"]["code"] == "method_not_allowed"


def test_unexpected_error_is_500_without_details_and_logs_traceback(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = replace(
        settings, database_url=make_conninfo(settings.database_url, password="secret")
    )

    def explode(*args: object, **kwargs: object) -> None:
        raise RuntimeError(f"boom {settings.database_url}")

    monkeypatch.setattr(app_module, "get_run", explode)
    caplog.set_level(logging.ERROR, logger="fbf.api.app")
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        response = client.get(f"/runs/{uuid4()}")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "internal server error"}
    }
    assert "Traceback" in caplog.text
    assert settings.database_url not in caplog.text
    assert "secret" not in caplog.text
    assert "secret" not in response.text


def test_docs_describe_the_bodies_and_the_answers(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths, models = schema["paths"], schema["components"]["schemas"]

    def answer(path: str, method: str, status: str = "200") -> str:
        content = paths[path][method]["responses"][status]["content"]
        name: str = content["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
        return name

    for path in ("/runs", "/estimates"):
        assert "application/json" in paths[path]["post"]["requestBody"]["content"]
    assert answer("/runs", "post", "202") == "RunAnswer"
    assert answer("/runs/{uuid}/results", "get") == "ResultsAnswer"
    assert answer("/runs/{uuid}/outcomes", "get") == "OutcomePageAnswer"
    assert answer("/runs/{uuid}/trajectories", "get") == "TrajectoriesAnswer"
    assert models["MonthAnswer"]["properties"]["wealth"] == {"type": "string", "title": "Wealth"}
    assert paths["/runs/{uuid}/outcomes"]["get"]["description"]
