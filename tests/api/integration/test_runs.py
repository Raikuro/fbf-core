"""Runs without any process: states, lists, and results."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from shutil import copytree
from statistics import median
from uuid import uuid4

import psycopg
import pytest

from fbf.api.queue import claim_batch, fail_batch, save_batch
from fbf.api.runs import (
    Run,
    RunNotFound,
    RunStateError,
    RunStudyChanged,
    cancel_run,
    get_cohorts,
    get_configurations,
    get_definition,
    get_run,
    list_outcomes,
    list_runs,
    open_run_study,
    pause_run,
    resume_run,
    summarize_results,
)
from fbf.api.settings import Settings
from fbf.core import run_cohort_batch
from tests.api.support import create_run, expected_outcomes, small_study


def _count(connection: psycopg.Connection, table: str) -> int:
    row = connection.execute(f"SELECT count(*) FROM {table}").fetchone()
    assert row is not None
    count: int = row[0]
    return count


def test_a_new_run_is_queued_and_shares_its_study(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study()
    first = create_run(connection, study, settings, cohorts_per_batch=3, workers=2)
    second = create_run(connection, study, settings)

    assert first.uuid != second.uuid
    assert (first.state, first.batches_total, first.batches_completed) == ("queued", 3, 0)
    assert first.units == 7 * 450
    assert (first.workers, first.estimate.batch_units) == (2, 3 * 450)
    assert (first.started_at, first.finished_at, first.error) == (None, None, None)
    assert _count(connection, "studies") == 1


def test_a_study_that_does_not_fit_is_not_stored(
    connection: psycopg.Connection, settings: Settings
) -> None:
    from fbf.api import runs

    with pytest.raises(ValueError, match="One cohort needs"):
        runs.create_run(
            connection, small_study(), replace(settings, memory_limit_bytes=100 * 2**20)
        )
    assert _count(connection, "studies") == _count(connection, "runs") == 0


def test_runs_are_listed_newest_first_in_pages(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study()
    created = [create_run(connection, study, settings).uuid for _ in range(5)]
    cancel_run(connection, created[1])

    first = list_runs(connection, limit=2)
    create_run(connection, study, settings)  # does not move the next pages
    second = list_runs(connection, limit=2, before=first[-1].uuid)
    third = list_runs(connection, limit=2, before=second[-1].uuid)

    assert [run.uuid for run in (*first, *second, *third)] == created[::-1]
    assert [run.uuid for run in list_runs(connection, "cancelled")] == [created[1]]
    with pytest.raises(RunNotFound):
        list_runs(connection, before=uuid4())


def test_an_unknown_run_is_not_found(connection: psycopg.Connection, settings: Settings) -> None:
    for function in (
        get_run,
        pause_run,
        resume_run,
        cancel_run,
        get_configurations,
        get_cohorts,
        get_definition,
        summarize_results,
        list_outcomes,
    ):
        with pytest.raises(RunNotFound):
            function(connection, uuid4())
    with pytest.raises(RunNotFound):
        open_run_study(connection, uuid4(), settings.data_dir)


def _claim_and_fail(connection: psycopg.Connection, run: Run) -> None:
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    fail_batch(connection, batch, "broken\0 batch")


def test_states_allow_only_their_transitions(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1928, 12, 1))

    def run_all(run: Run) -> None:
        batch = claim_batch(connection, run.uuid, uuid4())
        assert batch is not None
        save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))

    reach: dict[str, Callable[[Run], object]] = {
        "queued": lambda run: None,
        "running": lambda run: claim_batch(connection, run.uuid, uuid4()),
        "paused": lambda run: pause_run(connection, run.uuid),
        "completed": run_all,
        "failed": lambda run: _claim_and_fail(connection, run),
        "cancelled": lambda run: cancel_run(connection, run.uuid),
    }
    allowed = {
        pause_run: ({"queued", "running"}, "paused"),
        resume_run: ({"paused", "failed"}, "queued"),
        cancel_run: ({"queued", "running", "paused"}, "cancelled"),
    }
    for state, prepare in reach.items():
        for change, (origins, result) in allowed.items():
            run = create_run(connection, study, settings)
            prepare(run)
            assert get_run(connection, run.uuid).state == state
            if state in origins:
                assert change(connection, run.uuid).state == result
            else:
                with pytest.raises(RunStateError, match=f"is {state}") as raised:
                    change(connection, run.uuid)
                assert raised.value.state == state
                assert get_run(connection, run.uuid).state == state


def test_a_failed_run_keeps_its_error_until_it_is_resumed(
    connection: psycopg.Connection, settings: Settings
) -> None:
    run = create_run(connection, small_study(), settings)
    _claim_and_fail(connection, run)

    failed = get_run(connection, run.uuid)
    assert failed.error == "broken batch"
    assert failed.started_at is not None
    assert failed.finished_at is not None

    resumed = resume_run(connection, run.uuid)
    assert (resumed.error, resumed.finished_at) == (None, None)
    assert claim_batch(connection, run.uuid, uuid4()) is not None
    assert get_run(connection, run.uuid).started_at == failed.started_at


def test_the_summary_is_exact_and_says_when_it_is_not_complete(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1929, 3, 1))  # an even number of cohorts
    run = create_run(connection, study, settings, cohorts_per_batch=2)
    summary = summarize_results(connection, run.uuid)
    assert (summary.complete, summary.cohorts, summary.configurations) == (False, 4, ())

    for saved_batches in (1, 2):
        batch = claim_batch(connection, run.uuid, uuid4())
        assert batch is not None
        save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
        summary = summarize_results(connection, run.uuid)
        assert summary.complete == (saved_batches == 2)
        assert {item.simulations for item in summary.configurations} == {2 * saved_batches}

    outcomes = expected_outcomes(study)
    assert [item.configuration_index for item in summary.configurations] == list(range(450))
    drawdowns_seen = False
    for item in summary.configurations:
        wealth = [
            outcome.final_wealth.amount
            for outcome in outcomes
            if outcome.configuration_index == item.configuration_index
        ]
        drawdowns = [
            outcome.max_drawdown
            for outcome in outcomes
            if outcome.configuration_index == item.configuration_index
            and outcome.max_drawdown is not None
        ]
        assert item.lowest_final_wealth.amount == min(wealth)
        assert item.median_final_wealth.amount == median(wealth)
        assert item.mean_final_wealth.amount == sum(wealth) / len(wealth)
        assert item.highest_final_wealth.amount == max(wealth)
        assert item.worst_drawdown == (max(drawdowns) if drawdowns else None)
        assert item.mean_max_drawdown == (
            None
            if not drawdowns
            else float(sum(Decimal(str(d)) for d in drawdowns) / len(drawdowns))
        )
        drawdowns_seen |= any(d > 0 for d in drawdowns)
        assert item.successes == sum(
            outcome.success
            for outcome in outcomes
            if outcome.configuration_index == item.configuration_index
        )
    assert drawdowns_seen


def test_the_median_keeps_every_decimal(connection: psycopg.Connection, settings: Settings) -> None:
    study = small_study(last=date(1929, 1, 1))
    run = create_run(connection, study, settings, cohorts_per_batch=2)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    amounts = Decimal("12345678901234567890.123456789"), Decimal("0.000000000000000000001")
    for cohort, amount in enumerate(amounts):
        connection.execute(
            "UPDATE outcomes SET final_wealth = %s"
            " WHERE cohort_index = %s AND configuration_index = 0",
            [amount, cohort],
        )

    summary = summarize_results(connection, run.uuid).configurations[0]
    assert summary.median_final_wealth.amount == Decimal(
        "6172839450617283945.0617283945000000000005"
    )
    assert summary.highest_final_wealth.amount == amounts[0]


def test_the_mean_keeps_28_digits_for_a_non_terminating_division(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1929, 2, 1))
    run = create_run(connection, study, settings, cohorts_per_batch=3)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    for cohort in range(3):
        connection.execute(
            "UPDATE outcomes SET final_wealth = %s"
            " WHERE cohort_index = %s AND configuration_index = 0",
            [Decimal(1 if cohort == 0 else 0), cohort],
        )

    summary = summarize_results(connection, run.uuid).configurations[0]
    assert summary.mean_final_wealth.amount == Decimal(1) / Decimal(3)


def test_missing_drawdowns_are_left_out_of_the_mean(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1929, 2, 1))
    before = expected_outcomes(study)
    run = create_run(connection, study, settings, cohorts_per_batch=3)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    connection.execute(
        "UPDATE outcomes SET max_drawdown = NULL"
        " WHERE configuration_index = 1"
    )
    connection.execute(
        "UPDATE outcomes SET final_wealth = 1000"
        " WHERE configuration_index = 1"
    )
    for cohort, drawdown in enumerate((None, 0.1, 0.2)):
        connection.execute(
            "UPDATE outcomes SET max_drawdown = %s"
            " WHERE cohort_index = %s AND configuration_index = 0",
            [drawdown, cohort],
        )

    configurations = summarize_results(connection, run.uuid).configurations
    first = configurations[0]
    assert (first.worst_drawdown, first.mean_max_drawdown) == (0.2, 0.15)
    second = configurations[1]
    assert (second.worst_drawdown, second.mean_max_drawdown) == (None, None)
    assert second.mean_final_wealth.amount == Decimal(1000)
    third = configurations[2]
    third_drawdowns = [
        outcome.max_drawdown
        for outcome in before
        if outcome.configuration_index == 2 and outcome.max_drawdown is not None
    ]
    assert third.worst_drawdown == (max(third_drawdowns) if third_drawdowns else None)
    assert third.mean_max_drawdown == (
        None
        if not third_drawdowns
        else float(sum(Decimal(str(d)) for d in third_drawdowns) / len(third_drawdowns))
    )


def test_outcomes_are_listed_in_pages(connection: psycopg.Connection, settings: Settings) -> None:
    study = small_study()
    run = create_run(connection, study, settings, cohorts_per_batch=7)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    expected = expected_outcomes(study)

    pages = [list_outcomes(connection, run.uuid, limit=1000)]
    while pages[-1]:
        last = pages[-1][-1]
        after = (last.configuration_index, last.cohort_index)
        pages.append(list_outcomes(connection, run.uuid, after=after, limit=1000))
    assert tuple(outcome for page in pages for outcome in page) == expected

    one = tuple(outcome for outcome in expected if outcome.configuration_index == 7)
    assert list_outcomes(connection, run.uuid, configuration_index=7) == one
    page = list_outcomes(connection, run.uuid, configuration_index=7, after=(7, 2), limit=3)
    assert page == one[3:6]
    assert list_outcomes(connection, run.uuid, configuration_index=7, after=(7, 6)) == ()


def test_a_run_is_not_opened_with_other_data_or_another_core(
    connection: psycopg.Connection, settings: Settings, tmp_path: Path
) -> None:
    run = create_run(connection, small_study(), settings)
    data = tmp_path / "data"
    copytree(settings.data_dir, data)
    assert open_run_study(connection, run.uuid, data).provenance.data_hash == run.data_hash

    with (data / "cape_shiller.csv").open("a") as file:
        file.write("\n")
    with pytest.raises(RunStudyChanged, match=f"the data has changed.*{run.data_hash}"):
        open_run_study(connection, run.uuid, data)

    connection.execute("UPDATE runs SET core_version = '0.0.9'")
    with pytest.raises(RunStudyChanged, match=r"version 0\.0\.9 of fbf-core"):
        open_run_study(connection, run.uuid, settings.data_dir)


def test_a_run_whose_study_core_now_refuses_says_why(
    connection: psycopg.Connection, settings: Settings
) -> None:
    run = create_run(connection, small_study(), settings)
    # As if it had been stored by a Core that accepted this loan limit.
    definition = json.loads(get_definition(connection, run.uuid).to_text())
    definition["config"]["debt_ltv_limit"] = "2"
    connection.execute("UPDATE studies SET definition = %s", [json.dumps(definition)])
    with pytest.raises(RunStudyChanged, match=r"refuses the study.*debt\.ltv_limit"):
        open_run_study(connection, run.uuid, settings.data_dir)
