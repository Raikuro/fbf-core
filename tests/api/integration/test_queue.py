"""Batches with several workers at once, without processes."""

from __future__ import annotations

import random
from collections.abc import Callable
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from datetime import date
from threading import Event
from uuid import uuid4

import psycopg
import pytest

from fbf.api.database import connect
from fbf.api.queue import (
    Batch,
    BatchLost,
    claim_batch,
    fail_batch,
    list_active_runs,
    return_dead_worker_batch,
    return_running_batches,
    save_batch,
)
from fbf.api.runs import (
    Run,
    RunStateError,
    cancel_run,
    get_run,
    pause_run,
    resume_run,
)
from fbf.api.settings import Settings
from fbf.core import CohortBatchResult, OpenStudy, run_cohort_batch
from tests.api.support import create_run, expected_outcomes, saved_outcomes, small_study


def _claim(connection: psycopg.Connection, run: Run) -> Batch:
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    return batch


def test_workers_that_claim_at_once_never_take_the_same_batch(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1938, 11, 1))
    run = create_run(connection, study, settings)
    assert run.batches_total == 120

    def claim_all(_: int) -> list[int]:
        claimed = []
        with connect(settings.database_url) as own:
            while (batch := claim_batch(own, run.uuid, uuid4())) is not None:
                claimed.append(batch.index)
        return claimed

    with ThreadPoolExecutor(6) as pool:
        claimed = list(pool.map(claim_all, range(6)))

    assert sorted(index for each in claimed for index in each) == list(range(120))
    assert sum(bool(each) for each in claimed) > 1


@pytest.mark.parametrize(
    "take_away",
    [
        lambda connection, run: cancel_run(connection, run.uuid),
        lambda connection, run: return_running_batches(connection),
        lambda connection, run: (
            return_running_batches(connection),
            claim_batch(connection, run.uuid, uuid4()),
        ),
    ],
    ids=("cancelled", "returned", "claimed-by-another"),
)
def test_a_worker_that_lost_its_batch_cannot_change_it(
    connection: psycopg.Connection,
    settings: Settings,
    take_away: Callable[[psycopg.Connection, Run], object],
) -> None:
    study = small_study()
    run = create_run(connection, study, settings)
    batch = _claim(connection, run)
    take_away(connection, run)
    before = get_run(connection, run.uuid)

    with pytest.raises(BatchLost):
        save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    fail_batch(connection, batch, "too late")

    assert saved_outcomes(connection, run) == ()
    assert get_run(connection, run.uuid) == before


def test_a_batch_is_not_saved_twice(connection: psycopg.Connection, settings: Settings) -> None:
    study = small_study()
    run = create_run(connection, study, settings, cohorts_per_batch=7)
    batch = _claim(connection, run)
    result = run_cohort_batch(study, batch.cohorts)
    save_batch(connection, batch, result)

    with pytest.raises(BatchLost):
        save_batch(connection, batch, result)

    assert saved_outcomes(connection, run) == expected_outcomes(study)


def test_a_batch_that_was_running_when_the_run_was_paused_is_saved(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1929, 1, 1))
    run = create_run(connection, study, settings)
    first, second = _claim(connection, run), _claim(connection, run)
    pause_run(connection, run.uuid)
    assert claim_batch(connection, run.uuid, uuid4()) is None
    save_batch(connection, first, run_cohort_batch(study, first.cohorts))
    assert get_run(connection, run.uuid).state == "paused"

    # Resuming does not take the other one from its worker.
    assert resume_run(connection, run.uuid).state == "running"
    pause_run(connection, run.uuid)
    save_batch(connection, second, run_cohort_batch(study, second.cohorts))

    assert get_run(connection, run.uuid).state == "completed"


def test_a_failed_batch_takes_the_others_from_their_workers(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study()
    run = create_run(connection, study, settings)
    saved, failed, other = (_claim(connection, run) for _ in range(3))
    save_batch(connection, saved, run_cohort_batch(study, saved.cohorts))
    fail_batch(connection, failed, "broken")

    assert list_active_runs(connection) == ()
    with pytest.raises(BatchLost):
        save_batch(connection, other, run_cohort_batch(study, other.cohorts))

    resume_run(connection, run.uuid)
    assert [_claim(connection, run).index for _ in range(6)] == [1, 2, 3, 4, 5, 6]


def test_a_batch_fails_after_three_dead_workers(
    connection: psycopg.Connection, settings: Settings
) -> None:
    run = create_run(connection, small_study(), settings)

    def die() -> None:
        worker = uuid4()
        batch = claim_batch(connection, run.uuid, worker)
        assert batch is not None
        assert batch.index == 0
        assert return_dead_worker_batch(connection, run.uuid, worker, "was killed")

    die()
    die()
    # Neither a planned stop nor a worker without a batch counts.
    _claim(connection, run)
    return_running_batches(connection)
    assert not return_dead_worker_batch(connection, run.uuid, uuid4(), "was killed")
    assert get_run(connection, run.uuid).state == "running"
    die()

    failed = get_run(connection, run.uuid)
    assert failed.state == "failed"
    assert failed.error == "the worker of batch 0 died 3 times. The last one was killed"

    resume_run(connection, run.uuid)
    die()
    assert get_run(connection, run.uuid).state == "running"


def test_changes_at_once_do_not_block_each_other(
    connection: psycopg.Connection, settings: Settings
) -> None:
    """Workers, clients, and the supervisor change one run at random, until it is complete."""
    study = small_study(last=date(1930, 7, 1))
    run = create_run(connection, study, settings)
    results = {
        cohort: run_cohort_batch(study, range(cohort, cohort + 1))
        for cohort in range(len(study.cohorts))
    }

    stop = Event()

    def finished(own: psycopg.Connection) -> bool:
        return stop.is_set() or get_run(own, run.uuid).state == "completed"

    def work(_: int) -> None:
        with connect(settings.database_url) as own:
            while not finished(own):
                _work_once(own, study, run, results)

    def disturb(seed: int) -> None:
        chance = random.Random(seed)
        with connect(settings.database_url) as own:
            while not finished(own):
                try:
                    chance.choice((pause_run, resume_run, resume_run))(own, run.uuid)
                except RunStateError:
                    if chance.random() < 0.05:
                        return_running_batches(own)

    with ThreadPoolExecutor(6) as pool:
        futures = [
            *(pool.submit(work, number) for number in range(4)),
            *(pool.submit(disturb, seed) for seed in range(2)),
        ]
        wait(futures, timeout=30, return_when=FIRST_EXCEPTION)
        stop.set()
    for future in futures:
        future.result()

    assert saved_outcomes(connection, run) == expected_outcomes(study)


def _work_once(
    connection: psycopg.Connection,
    study: OpenStudy,
    run: Run,
    results: dict[int, CohortBatchResult],
) -> None:
    worker = uuid4()
    batch = claim_batch(connection, run.uuid, worker)
    if batch is None:
        return
    choice = random.random()
    if choice < 0.1:
        return_dead_worker_batch(connection, run.uuid, worker, "was killed")
    elif choice < 0.2:
        fail_batch(connection, batch, "broken")
    else:
        try:
            save_batch(connection, batch, results[batch.cohorts.start])
        except BatchLost:
            return
