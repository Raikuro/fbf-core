"""Trajectories are recalculated from Core and compared with the stored outcomes."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from shutil import copytree
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import Run, get_run
from fbf.api.settings import Settings
from fbf.core import OpenStudy, run_cohort_batch, run_trajectories
from fbf.core.execution import MonthlyResult
from tests.api.support import create_run, small_study

_BASE_URL = "http://127.0.0.1"


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), base_url=_BASE_URL)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with _client(settings) as client:
        yield client


def _saved_run(connection: psycopg.Connection, settings: Settings, study: OpenStudy) -> Run:
    run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    return get_run(connection, run.uuid)


def _expected_month(month: MonthlyResult) -> dict[str, object]:
    prices = month.market_snapshot.index_levels
    wealth = Decimal(0)
    for holding in month.portfolio.holdings:
        wealth += holding.units * prices[holding.asset_class]
    allocation = month.allocation
    equity_weight = None
    if allocation is not None:
        for asset_class, weight in allocation.weights.items():
            if asset_class.id == "equity":
                equity_weight = weight
                break
    withdrawal = month.withdrawal_decision
    debt = month.debt_snapshot
    return {
        "date": month.date.isoformat(),
        "wealth": str(wealth),
        "withdrawal": None if withdrawal is None else str(withdrawal.nominal_amount.amount),
        "drawdown": month.drawdown,
        "equity_weight": None if equity_weight is None else str(equity_weight),
        "loan": None if debt is None else str(debt.loan_balance),
        "net_worth": None if debt is None else str(debt.net_worth),
    }


@pytest.mark.parametrize("name", ["ern_part2.yaml", "ern_part49.yaml"])
def test_trajectories_equal_cores_for_no_debt_and_with_debt(
    settings: Settings,
    connection: psycopg.Connection,
    name: str,
) -> None:
    study = small_study(name, last=date(1929, 2, 1))
    assert len(study.param_configs) > 1
    assert len(study.cohorts) == 3
    run = _saved_run(connection, settings, study)
    cores = run_trajectories(study, range(1, 3), 1)
    with _client(settings) as client:
        response = client.get(
            f"/runs/{run.uuid}/trajectories",
            params={"configuration_index": 1, "first_cohort": 1, "cohorts": 2},
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["configuration_index"] == 1
    assert body["first_cohort"] == 1
    for index, item, core in zip((1, 2), body["cohorts"], cores, strict=True):
        assert item["cohort_index"] == core.outcome.cohort_index == index
        assert item["cohort_date"] == study.cohorts[index].start_date.isoformat()
        assert item["outcome"]["configuration_index"] == 1
        assert item["outcome"]["final_wealth"] == str(core.outcome.final_wealth.amount)
        assert item["outcome"]["success"] == core.outcome.success
        assert item["outcome"]["months_simulated"] == core.outcome.months_simulated
        assert item["months"] == [_expected_month(month) for month in core.months]
        if name == "ern_part49.yaml":
            assert any(month["loan"] is not None for month in item["months"])
            assert any(month["net_worth"] is not None for month in item["months"])
        else:
            assert all(
                month["loan"] is None and month["net_worth"] is None for month in item["months"]
            )


def test_trajectories_refuse_missing_counts_and_invalid_limits(
    client: TestClient,
    connection: psycopg.Connection,
    settings: Settings,
) -> None:
    study = small_study("ern_part2.yaml", last=date(1928, 12, 1))
    run = create_run(connection, study, settings)
    response = client.get(
        f"/runs/{run.uuid}/trajectories",
        params={"configuration_index": 0, "first_cohort": 0},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "trajectories_not_available"

    missing = client.get(
        f"/runs/{run.uuid}/trajectories",
        params={"configuration_index": 0, "first_cohort": 0, "cohorts": 100},
    )
    assert missing.status_code == 422

    for params in (
        {"configuration_index": 0, "first_cohort": 0, "cohorts": 0},
        {"configuration_index": 0, "first_cohort": 0, "cohorts": 101},
        {"configuration_index": 0, "first_cohort": -1},
        {"configuration_index": 1_000_000, "first_cohort": 0},
    ):
        response = client.get(f"/runs/{run.uuid}/trajectories", params=params)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

    unknown = client.get(
        f"/runs/{uuid4()}/trajectories",
        params={"configuration_index": 0, "first_cohort": 0},
    )
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "run_not_found"


def test_a_changed_stored_outcome_gives_409_with_the_cohort(
    database_url: str,
    settings: Settings,
    connection: psycopg.Connection,
) -> None:
    study = small_study("ern_part2.yaml", last=date(1928, 12, 1))
    run = _saved_run(connection, settings, study)
    connection.execute(
        "UPDATE outcomes SET final_wealth = final_wealth + 1"
        " WHERE configuration_index = 0 AND cohort_index = 0"
    )
    with _client(settings) as client:
        response = client.get(
            f"/runs/{run.uuid}/trajectories",
            params={"configuration_index": 0, "first_cohort": 0},
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "trajectories_changed"
    assert "cohort 0" in response.json()["error"]["message"]


def test_changed_data_or_core_version_gives_409(
    settings: Settings,
    connection: psycopg.Connection,
    tmp_path: Path,
) -> None:
    study = small_study("ern_part2.yaml", last=date(1928, 12, 1))
    run = _saved_run(connection, settings, study)
    data = tmp_path / "data"
    copytree(settings.data_dir, data)
    with (data / "cape_shiller.csv").open("a") as file:
        file.write("\n")
    changed = replace(settings, data_dir=data)
    with _client(changed) as client:
        response = client.get(
            f"/runs/{run.uuid}/trajectories",
            params={"configuration_index": 0, "first_cohort": 0},
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "trajectories_changed"

    connection.execute("UPDATE runs SET core_version = '0.0.9' WHERE uuid = %s", [run.uuid])
    with _client(settings) as client:
        response = client.get(
            f"/runs/{run.uuid}/trajectories",
            params={"configuration_index": 0, "first_cohort": 0},
        )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "trajectories_changed"
