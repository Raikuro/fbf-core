"""Results of the cohorts that start in one state of the market (D068)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import Run
from fbf.api.settings import Settings
from fbf.core import OpenStudy, UnitOutcome, cohort_start_states, run_cohort_batch
from tests.api.support import create_run, saved_outcomes, shipped_study, small_study


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        yield client


def _run_batch(connection: psycopg.Connection, study: OpenStudy, uuid: UUID) -> None:
    batch = claim_batch(connection, uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))


def _completed(connection: psycopg.Connection, settings: Settings, study: OpenStudy) -> Run:
    run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
    _run_batch(connection, study, run.uuid)
    return run


def _get(client: TestClient, path: str, *start: str, **query: str) -> dict[str, Any]:
    response = client.get(path, params={**query, "start": list(start)})
    assert response.status_code == 200, response.text
    answer: dict[str, Any] = response.json()
    return answer


def _counts(answer: dict[str, Any]) -> list[tuple[int, int]]:
    return [(item["simulations"], item["successes"]) for item in answer["configurations"]]


def _assert_adds_up(whole: dict[str, Any], groups: Sequence[dict[str, Any]]) -> None:
    assert sum(group["cohorts"] for group in groups) == whole["cohorts"]
    assert [
        tuple(map(sum, zip(*items, strict=True)))
        for items in zip(*map(_counts, groups), strict=True)
    ] == _counts(whole)


def _figures(outcomes: Sequence[UnitOutcome]) -> dict[str, Any]:
    """The figures of some simulations of one configuration, calculated here."""
    wealth = sorted(item.final_wealth.amount for item in outcomes)
    falls = [item.max_drawdown for item in outcomes if item.max_drawdown is not None]
    return {
        "simulations": len(outcomes),
        "successes": sum(item.success for item in outcomes),
        "lowest_final_wealth": wealth[0],
        "median_final_wealth": (wealth[(len(wealth) - 1) // 2] + wealth[len(wealth) // 2]) / 2,
        "mean_final_wealth": sum(wealth, Decimal(0)) / len(wealth),
        "highest_final_wealth": wealth[-1],
        "worst_drawdown": max(falls),
        "mean_max_drawdown": float(sum(Decimal(str(fall)) for fall in falls) / len(falls)),
    }


def test_the_groups_of_the_articles_have_their_cohorts_and_add_up(
    client: TestClient, settings: Settings, connection: psycopg.Connection
) -> None:
    """The counts are those of the rules of ``fbf-core`` that reproduce Parts 3 and 42."""
    study = shipped_study("ern_part42_2020.yaml")
    assert len(study.cohorts) == 1739
    run = _completed(connection, settings, study)
    path = f"/runs/{run.uuid}/results"

    high = _get(client, path, "cape>20")
    # Before any request of all the cohorts, so nothing of a group has been saved.
    assert connection.execute("SELECT count(*) FROM summaries").fetchone() == (0,)
    whole = _get(client, path)
    low = _get(client, path, "cape<=20")

    assert (whole["cohorts"], low["cohorts"], high["cohorts"]) == (1739, 1323, 416)
    _assert_adds_up(whole, [low, high])
    assert client.get(path, params={"start": "cape=none"}).status_code == 422
    # The regimes of Part 3.
    assert _get(client, path, "cape<15")["cohorts"] == 803
    assert _get(client, path, "cape>=20", "cape<30")["cohorts"] == 358
    falls = [
        _get(client, path, *conditions)
        for conditions in (
            ("drawdown=0",),
            ("drawdown>0", "drawdown<=0.1"),
            ("drawdown>0.1", "drawdown<=0.2"),
            ("drawdown>0.2", "drawdown<=0.3"),
            ("drawdown>0.3",),
        )
    ]
    assert [group["cohorts"] for group in falls] == [371, 580, 289, 211, 288]
    _assert_adds_up(whole, falls)

    states = cohort_start_states(study)
    by_configuration: dict[int, list[UnitOutcome]] = {}
    for outcome in saved_outcomes(connection, run):
        cape = states[outcome.cohort_index].cape
        assert cape is not None
        if cape > 20:
            by_configuration.setdefault(outcome.configuration_index, []).append(outcome)
    for item in high["configurations"]:
        expected = _figures(by_configuration[item["configuration_index"]])
        for name, value in expected.items():
            found = item[name]
            assert (Decimal(found) if name.endswith("wealth") else found) == value, name

    rates = _get(client, f"/runs/{run.uuid}/highest-rates", "cape>20", target="0.5")
    assert rates["cohorts"] == 416
    assert any(item["configuration_index"] is not None for item in rates["rates"])
    for item in rates["rates"]:
        assert item["simulations"] == 416
        if item["configuration_index"] is not None:
            group = high["configurations"][item["configuration_index"]]
            assert item["successes"] == group["successes"] >= 208


def test_the_cohorts_without_cape_are_a_group(
    client: TestClient, settings: Settings, connection: psycopg.Connection
) -> None:
    study = shipped_study(
        "ern_part42.yaml", cohort_start_date=date(2026, 1, 1), cohort_end_date=date(2027, 1, 1)
    )
    run = _completed(connection, settings, study)
    path = f"/runs/{run.uuid}/results"
    without = sum(state.cape is None for state in cohort_start_states(study))
    assert 0 < without < len(study.cohorts)

    none, some = _get(client, path, "cape=none"), _get(client, path, "cape>=0")

    assert none["cohorts"] == without
    _assert_adds_up(_get(client, path), [none, some])


def test_an_unfinished_run_covers_the_chosen_cohorts(
    client: TestClient, settings: Settings, connection: psycopg.Connection
) -> None:
    study = small_study()
    run = create_run(connection, study, settings, cohorts_per_batch=1)
    _run_batch(connection, study, run.uuid)
    path = f"/runs/{run.uuid}/results"

    whole, group = _get(client, path), _get(client, path, "cape>0")

    assert (whole["complete"], whole["cohorts"]) == (False, len(study.cohorts))
    assert (group["complete"], group["cohorts"]) == (False, len(study.cohorts))
    assert _counts(group) == _counts(whole)
    assert {simulations for simulations, _ in _counts(group)} == {1}
    rates = client.get(
        f"/runs/{run.uuid}/highest-rates", params={"target": "0.95", "start": "cape>0"}
    )
    assert (rates.status_code, rates.json()["error"]["code"]) == (409, "run_incomplete")


def test_the_errors_of_the_conditions(
    client: TestClient, settings: Settings, connection: psycopg.Connection
) -> None:
    run = _completed(connection, settings, small_study(last=date(1929, 1, 1)))
    routes: list[tuple[str, dict[str, str]]] = [
        (f"/runs/{run.uuid}/results", {}),
        (f"/runs/{run.uuid}/highest-rates", {"target": "0.95"}),
    ]

    def error(path: str, query: dict[str, str], *start: str) -> tuple[int, str, str]:
        response = client.get(path, params={**query, "start": list(start)})
        found = response.json()["error"]
        return response.status_code, found["code"], found["message"]

    for path, query in routes:
        status, code, message = error(path, query, "cape>0", "cape>-1")
        assert (status, code) == (422, "validation_error")
        assert "'cape>-1' is not a condition" in message
        assert error(path, query, "")[:2] == (422, "validation_error")
        status, code, message = error(path, query, "cape>0", "cape<1")
        assert (status, code) == (422, "no_matching_cohorts")
        assert message.endswith("cape>0 and cape<1")
        assert error(f"/runs/{uuid4()}/{path.rsplit('/', 1)[1]}", query, "cape>0")[:2] == (
            404,
            "run_not_found",
        )

    # A run saved without the states.
    connection.execute("UPDATE runs SET start_capes = NULL, start_drawdowns = NULL")
    for path, query in routes:
        status, code, message = error(path, query, "cape>0")
        assert (status, code) == (409, "no_start_states")
        assert "Run the study again" in message
        assert client.get(path, params=query).status_code == 200
