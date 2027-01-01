"""A search for a withdrawal rate is a study with a grid of rates (D061)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import Run
from fbf.api.settings import Settings
from fbf.core import OpenStudy, run_cohort_batch
from tests.api.support import create_run, expected_outcomes, shipped_study

_RATES = tuple(Decimal(index) / 1000 for index in range(101))


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        yield client


def _search() -> OpenStudy:
    return shipped_study(
        "ern_grid.yaml",
        withdrawal_policy_values=_RATES,
        allocation_policy_values=(Decimal("0.5"), Decimal("0.75")),
        horizon_years=(30,),
        cohort_start_date=date(1964, 1, 1),
        cohort_end_date=date(1969, 12, 1),
    )


def _run_batch(connection: psycopg.Connection, study: OpenStudy, run: Run) -> None:
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))


def test_a_completed_search_gives_the_highest_rate_of_each_portfolio(
    client: TestClient, settings: Settings, connection: psycopg.Connection
) -> None:
    study = _search()
    cohorts = len(study.cohorts)
    run = create_run(connection, study, settings, cohorts_per_batch=cohorts // 2)
    path = f"/runs/{run.uuid}/highest-rates"

    _run_batch(connection, study, run)
    unfinished = client.get(path, params={"target": "0.95"})
    assert unfinished.status_code == 409
    assert unfinished.json()["error"]["code"] == "run_incomplete"
    _run_batch(connection, study, run)

    successes: dict[tuple[float, float], int] = {}
    for outcome in expected_outcomes(study):
        values = study.param_configs[outcome.configuration_index].values
        key = (float(values["equity_allocation"]), float(values["withdrawal_rate"]))
        successes[key] = successes.get(key, 0) + outcome.success

    for target in ("0.5", "0.95", "1"):
        response = client.get(path, params={"target": target})
        assert response.status_code == 200, response.text
        answer = response.json()
        assert answer["target"] == target
        assert [item["parameters"]["equity_allocation"] for item in answer["rates"]] == [
            "0.5",
            "0.75",
        ]
        for item in answer["rates"]:
            equity = float(item["parameters"]["equity_allocation"])
            assert "withdrawal_rate" not in item["parameters"]
            needed = Decimal(target) * cohorts
            reached = [
                rate for rate in _RATES if successes[equity, float(rate)] >= needed
            ]
            assert Decimal(item["withdrawal_rate"]) == max(reached)
            assert Decimal(item["next_rate"]) == max(reached) + Decimal("0.001")
            assert item["simulations"] == cohorts
            assert item["successes"] == successes[equity, float(max(reached))]
            values = study.param_configs[item["configuration_index"]].values
            assert (values["equity_allocation"], values["withdrawal_rate"]) == (
                equity,
                float(max(reached)),
            )


def test_wrong_targets_and_unknown_runs(client: TestClient) -> None:
    path = f"/runs/{uuid4()}/highest-rates"
    for target in ("0", "1.1", "-1", "NaN", "1E-999999999", "0.12345678", "x"):
        response = client.get(path, params={"target": target})
        assert response.status_code == 422, target
        assert response.json()["error"]["code"] == "validation_error"
    assert client.get(path).status_code == 422
    missing = client.get(path, params={"target": "0.95"})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "run_not_found"
