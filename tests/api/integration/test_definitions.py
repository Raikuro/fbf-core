"""The routes that read studies for the clients (D069).

``POST /definitions`` needs neither the database nor the data files, so its tests give it neither.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2
import psycopg
import pytest
import yaml
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.settings import Settings
from fbf.core import StudyConfiguration, StudyDefinition, count_configurations
from fbf.core.domain import Currency, Money
from tests.api.support import STUDIES, create_run, small_study
from tests.support.yaml import load_yaml

_BASE_URL = "http://127.0.0.1"
_SHIPPED = sorted(STUDIES.glob("*.yaml"))


@pytest.fixture
def offline(tmp_path: Path) -> Iterator[TestClient]:
    """A service whose database does not answer and whose data directory does not exist."""
    settings = Settings(
        database_url="postgresql://nobody@127.0.0.1:1/none",
        data_dir=tmp_path / "no-data",
        memory_limit_bytes=1024 * 2**20,
        max_workers=1,
        port=1,
    )
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        yield client


def _post(client: TestClient, body: dict[str, Any], path: str = "/definitions") -> httpx2.Response:
    # json.dumps writes Infinity and NaN, which the client of httpx refuses.
    response: httpx2.Response = client.post(
        path, content=json.dumps(body), headers={"Content-Type": "application/json"}
    )
    return response


def _study(**withdrawal: Any) -> dict[str, Any]:
    return {
        "metadata": {"name": "Small"},
        "cohorts": {"horizon_years": [30]},
        "allocation_policy": {
            "type": "ConstantAllocationPolicy",
            "equity_allocation": [0.75],
        },
        "withdrawal_policy": {
            "type": "FixedRealWithdrawalPolicy",
            "withdrawal_rate": [0.04],
        }
        | withdrawal,
    }


def _experiments() -> dict[str, Any]:
    study = _study()
    del study["withdrawal_policy"]["withdrawal_rate"]
    study["experiments"] = [{"id": "one", "withdrawal_rate": 0.04, "final_value_target": 0}]
    return study


def _direct(study: dict[str, Any], wealth: str = "1000000") -> StudyDefinition:
    return StudyDefinition(
        StudyConfiguration.from_mapping(study), Money(Decimal(wealth), Currency.EUR)
    )


def _explicit() -> dict[str, Any]:
    """Explicit configurations keep the type of each value, which is part of the definition."""
    study = _study()
    study["allocation_policy"] = {
        "type": "ConstantAllocationPolicy",
        "configurations": [
            {"equity_allocation": 0.6},
            {"equity_allocation": "0.70"},
            {"equity_allocation": 1},
            {"equity_allocation": 0.1 + 0.2},
        ],
    }
    return study


_ODD_STUDIES = {
    "quoted decimals": _study(
        withdrawal_rate=["0.0400000000000000000000000001", "4e-2", 0.1 + 0.2, 1e-7]
    ),
    "large integers": _study(withdrawal_rate=[2**53 + 1]),
    "explicit configurations": _explicit(),
    "experiments": _experiments(),
    "dates": _study()
    | {"cohorts": {"horizon_years": [30], "start_date": "1960-01", "end_date": "1970-12-01"}},
}


def _check_round_trip(client: TestClient, study: dict[str, Any], wealth: str) -> None:
    response = _post(client, {"study": study, "initial_wealth": wealth})
    assert response.status_code == 200, response.text
    answer = response.json()
    expected = _direct(study, wealth)
    assert answer["definition"] == expected.to_text()
    assert answer["definition_hash"] == expected.definition_hash
    assert answer["study_name"] == expected.config.name
    assert answer["configurations"] == count_configurations(expected.config)

    again = _post(client, {"study": answer["study"], "initial_wealth": wealth}).json()
    assert again["definition_hash"] == answer["definition_hash"]
    assert again["study"] == answer["study"]
    # A client can write the study in YAML, and read it back.
    written = yaml.safe_load(yaml.safe_dump(answer["study"]))
    assert _direct(written, wealth).definition_hash == answer["definition_hash"]


@pytest.mark.parametrize("path", _SHIPPED, ids=lambda path: path.name)
def test_every_study_of_core(path: Path, offline: TestClient) -> None:
    mapping = load_yaml(path)
    study = json.loads(json.dumps(mapping, default=date.isoformat))
    assert _direct(study).to_text() == _direct(mapping).to_text()
    _check_round_trip(offline, study, "1000000")


@pytest.mark.parametrize("name", _ODD_STUDIES)
def test_keeps_every_digit_and_type(name: str, offline: TestClient) -> None:
    _check_round_trip(offline, _ODD_STUDIES[name], "2500000.5")


def test_writes_decimals_as_texts_and_defaults(offline: TestClient) -> None:
    study = _study(withdrawal_rate=["0.0400000000000000000000000001", 1e-7, "1E+1"])
    answer = _post(offline, {"study": study}).json()

    assert answer["study"]["withdrawal_policy"]["withdrawal_rate"] == [
        "0.0400000000000000000000000001",
        "0.0000001",
        "10",
    ]
    assert answer["study"]["metadata"] == {"name": "Small", "description": "", "version": ""}
    assert answer["definition"] == _direct(study).to_text()  # the default capital


def test_a_search_has_the_rates_of_a_search(offline: TestClient) -> None:
    answer = _post(offline, {"study": _study(), "search_rates": True}).json()

    rates = tuple(Decimal(step).scaleb(-3) for step in range(101))
    config = replace(StudyConfiguration.from_mapping(_study()), withdrawal_policy_values=rates)
    expected = StudyDefinition(config, Money(Decimal(1000000), Currency.EUR))
    assert answer["definition"] == expected.to_text()
    assert answer["configurations"] == 101
    written = answer["study"]["withdrawal_policy"]["withdrawal_rate"]
    assert (written[0], written[1], written[50], written[100]) == ("0", "0.001", "0.05", "0.1")


def test_a_search_refuses_experiments(offline: TestClient) -> None:
    response = _post(offline, {"study": _experiments(), "search_rates": True})

    assert response.status_code == 400
    assert response.json()["error"] == {
        "code": "search_with_experiments",
        "message": "optimize replaces the withdrawal rates, and this study fixes one in each of "
        "its experiments",
    }


@pytest.mark.parametrize(
    "change",
    [
        {"cohorts": None},
        {"unknown": 1},
        {"expense_ratio": float("inf")},
        {"expense_ratio": float("nan")},
        {"expense_ratio": "words"},
        {"cohorts": {"horizon_years": [30], "start_date": "1960-13-01"}},
    ],
)
def test_refuses_a_study_with_the_words_of_core(
    change: dict[str, Any], offline: TestClient
) -> None:
    study = _study() | change
    with pytest.raises((ValueError, TypeError)) as refusal:
        _direct(study)

    response = _post(offline, {"study": study})

    assert response.status_code == 400
    assert response.json()["error"] == {
        "code": "invalid_definition",
        "message": str(refusal.value),
    }


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"initial_wealth": "0"}, "initial_wealth: must be above 0"),
        ({"initial_wealth": "words"}, "initial_wealth: must be a number above 0"),
        ({"initial_wealth": "NaN"}, "finite"),
        ({"study": _study() | {"metadata": {"name": "a\0b"}}}, "NUL"),
        ({"study": _study() | {"metadata": {"name": "a\ud800"}}}, "surrogate"),
        ({"study": _study() | {"bad\ud800": 1}}, "unknown keys: bad\\ud800"),
    ],
)
def test_refuses_what_cannot_be_a_definition(
    body: dict[str, Any], message: str, offline: TestClient
) -> None:
    response = _post(offline, {"study": _study()} | body)

    assert response.status_code == 400, response.text
    assert response.json()["error"]["code"] == "invalid_definition"
    assert message in response.json()["error"]["message"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"study": []},
        {"study": _study(), "capital": "1"},
        {"study": _study(), "initial_wealth": 1000000},
        {"study": _study(), "search_rates": "yes"},
    ],
)
def test_refuses_another_body(body: dict[str, Any], offline: TestClient) -> None:
    response = _post(offline, body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_the_body_has_the_checks_of_the_other_definitions(offline: TestClient) -> None:
    response = offline.post("/definitions", content=b"{}", headers={"Content-Type": "text/plain"})
    assert response.status_code == 415
    response = _post(offline, {"study": {"name": "x" * 2**20}})
    assert response.status_code == 413


def test_the_limit_of_configurations_is_not_checked_here(offline: TestClient) -> None:
    study = _study(withdrawal_rate=[0.04] * 200)
    study["allocation_policy"]["equity_allocation"] = [0.5] * 200

    answer = _post(offline, {"study": study}).json()

    assert answer["configurations"] == 40_000


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        yield client


def test_the_study_of_a_run(
    client: TestClient, connection: psycopg.Connection, settings: Settings
) -> None:
    # The service creates the tables at its first request.
    assert client.get("/runs").status_code == 200
    study = small_study("ern_part49.yaml")
    run = create_run(connection, study, settings)

    response = client.get(f"/runs/{run.uuid}/study")

    assert response.status_code == 200, response.text
    answer = response.json()
    assert set(answer) == {"study", "initial_wealth"}
    assert answer["initial_wealth"] == "1000000"
    assert _post(client, answer).json()["definition_hash"] == run.definition_hash

    connection.execute(
        "UPDATE studies SET definition = %s", ['{"format_version": 99}']
    )
    connection.commit()
    response = client.get(f"/runs/{run.uuid}/study")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "study_unreadable"


def test_the_study_of_no_run(client: TestClient) -> None:
    response = client.get(f"/runs/{uuid4()}/study")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "run_not_found"
