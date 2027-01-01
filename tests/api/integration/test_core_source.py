"""A run does not mix the results of two codes of Core with the same version (D057)."""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import get_run
from fbf.api.settings import Settings
from fbf.core import run_cohort_batch
from tests.api.conftest import StartSupervisor
from tests.api.support import create_run, small_study, wait_for_state


@pytest.mark.parametrize("source", ["0" * 64, None], ids=("other-code", "saved-without-it"))
def test_a_run_of_other_code_runs_no_batch_but_keeps_its_trajectories(
    connection: psycopg.Connection,
    settings: Settings,
    start_supervisor: StartSupervisor,
    source: str | None,
) -> None:
    study = small_study()
    run = create_run(connection, study, settings)
    batch = claim_batch(connection, run.uuid, uuid4())
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
    connection.execute("UPDATE runs SET core_source_hash = %s", [source])
    start_supervisor()

    error = wait_for_state(connection, run, "failed").error
    assert error is not None
    assert "the code of fbf-core is not the one that created this run" in error
    assert get_run(connection, run.uuid).batches_completed == 1

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        response = client.get(
            f"/runs/{run.uuid}/trajectories",
            params={"configuration_index": 0, "first_cohort": batch.cohorts.start},
        )
    assert response.status_code == 200, response.text
