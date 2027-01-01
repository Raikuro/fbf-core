"""Which workers the supervisor starts, without starting them."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest

from fbf.api import supervisor
from fbf.api.queue import ActiveRun
from fbf.api.settings import Settings

_SETTINGS = Settings("", Path(), memory_limit_bytes=1000, max_workers=8, port=1)


def _run(worker_bytes: int, *, workers: int, unfinished: int, paused: bool = False) -> ActiveRun:
    return ActiveRun(uuid4(), paused, worker_bytes, workers, unfinished)


@pytest.fixture
def choose(monkeypatch: pytest.MonkeyPatch) -> Any:
    failed = Mock()
    monkeypatch.setattr(supervisor, "fail_run", failed)
    monkeypatch.setattr(
        supervisor,
        "_start_worker",
        lambda run, worker_id, data_dir: SimpleNamespace(
            run=run.uuid, memory_bytes=run.worker_bytes
        ),
    )

    def choose(
        *active: ActiveRun, alive: tuple[ActiveRun, ...] = (), settings: Settings = _SETTINGS
    ) -> list[int]:
        """Return how many workers each run has at the end."""
        workers: dict[UUID, Any] = {
            uuid4(): SimpleNamespace(run=run.uuid, memory_bytes=run.worker_bytes) for run in alive
        }
        supervisor._start_workers(Mock(), settings, workers, active)
        choose.failed = [call.args[1] for call in failed.call_args_list]  # type: ignore[attr-defined]
        return [sum(worker.run == run.uuid for worker in workers.values()) for run in active]

    return choose


def test_a_run_has_as_many_workers_as_its_plan_its_batches_and_the_limits_allow(
    choose: Any,
) -> None:
    assert choose(_run(100, workers=3, unfinished=5)) == [3]
    assert choose(_run(100, workers=5, unfinished=2)) == [2]
    assert choose(_run(400, workers=5, unfinished=5)) == [2]
    assert choose(_run(500, workers=5, unfinished=5)) == [2]
    few = replace(_SETTINGS, max_workers=2)
    assert choose(_run(100, workers=5, unfinished=5), settings=few) == [2]


def test_the_workers_alive_count_for_the_limits_and_for_their_run(choose: Any) -> None:
    ending = _run(700, workers=1, unfinished=0)
    run = _run(200, workers=4, unfinished=4)
    assert choose(run, alive=(ending, run)) == [1]
    assert choose(run, alive=(run, run)) == [4]


def test_a_later_run_waits_while_an_earlier_one_has_a_batch_without_worker(choose: Any) -> None:
    small = _run(100, workers=1, unfinished=1)
    # Waiting for memory, for a slot, and for its own plan.
    assert choose(_run(400, workers=3, unfinished=3), small) == [2, 0]
    two = replace(_SETTINGS, max_workers=2)
    assert choose(_run(100, workers=3, unfinished=3), small, settings=two) == [2, 0]
    assert choose(_run(100, workers=2, unfinished=3), small) == [2, 0]
    # Every batch of the first one has its worker.
    assert choose(_run(400, workers=2, unfinished=2), small, small) == [2, 1, 1]


def test_a_paused_run_and_one_that_never_fits_do_not_block_the_queue(choose: Any) -> None:
    paused = _run(100, workers=1, unfinished=3, paused=True)
    too_large = _run(1001, workers=1, unfinished=3)
    assert choose(paused, too_large, _run(1000, workers=1, unfinished=1)) == [0, 0, 1]
    assert choose.failed == [too_large.uuid]
