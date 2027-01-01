"""Real server and supervisor processes: send a study, wait, read, restart."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import httpx2

from fbf.api.settings import Settings
from tests.api.support import (
    DEADLINE_SECONDS,
    free_port,
    server_process,
    service_environment,
    small_study,
    wait_for_health,
    wait_until,
)


def test_end_to_end_with_real_processes(
    database_url: str, settings: Settings, tmp_path: Path
) -> None:
    port = free_port()
    environment = service_environment(replace(settings, port=port), tmp_path)
    base_url = f"http://127.0.0.1:{port}"
    study = small_study("ern_grid.yaml", last=date(1928, 12, 1))
    text = study.definition.to_text()

    with (
        server_process("serve", environment, tmp_path / "serve.log") as serve,
        server_process("work", environment, tmp_path / "work.log") as work,
    ):
        wait_for_health(base_url)
        with httpx2.Client(base_url=base_url, timeout=10.0) as client:
            response = client.post(
                "/runs",
                content=text.encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            assert response.status_code == 202, response.text
            uuid = response.json()["uuid"]

            def completed() -> bool:
                state: str = client.get(f"/runs/{uuid}").json()["state"]
                assert state != "failed", client.get(f"/runs/{uuid}").text
                return state == "completed"

            wait_until(completed, "the run to complete")

            results = client.get(f"/runs/{uuid}/results")
            assert results.status_code == 200
            assert results.json()["complete"] is True
            assert len(results.json()["configurations"]) == len(study.param_configs)

            outcomes = client.get(f"/runs/{uuid}/outcomes")
            assert outcomes.status_code == 200
            assert len(outcomes.json()["outcomes"]) == len(study.param_configs)

            trajectory = client.get(
                f"/runs/{uuid}/trajectories",
                params={"configuration_index": 0, "first_cohort": 0, "cohorts": 1},
            )
            assert trajectory.status_code == 200, trajectory.text
            assert len(trajectory.json()["cohorts"]) == 1
            assert trajectory.json()["cohorts"][0]["months"]

            assert serve.poll() is None
            assert work.poll() is None
            serve.terminate()
            assert serve.wait(timeout=DEADLINE_SECONDS) is not None

        # Restart the server, and read the same run again.
        with server_process("serve", environment, tmp_path / "serve-2.log") as restarted:
            wait_for_health(base_url)
            with httpx2.Client(base_url=base_url, timeout=10.0) as client:
                state = client.get(f"/runs/{uuid}")
                assert state.status_code == 200
                assert state.json()["state"] == "completed"
            assert restarted.poll() is None
    assert serve.poll() is not None
    assert work.poll() is not None
