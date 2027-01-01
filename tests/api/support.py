"""Studies, databases, and processes for the tests."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx2
import psycopg

from fbf.api import runs
from fbf.api.files import store_file
from fbf.api.runs import Run, get_run, list_outcomes
from fbf.api.settings import Settings
from fbf.core import (
    OpenStudy,
    StudyConfiguration,
    StudyDefinition,
    UnitOutcome,
    WorkerPlan,
    estimate_memory,
    open_study,
    run_cohort_batch,
)
from fbf.core.domain import Currency, Money
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml

_REPOSITORY = Path(__file__).resolve().parents[2]
STUDIES = _REPOSITORY / "examples" / "studies"
DATA_DIR = _REPOSITORY / "data" / "inputs" / "ern"
DEADLINE_SECONDS = 30.0


def shipped_study(name: str, **changes: Any) -> OpenStudy:
    """Open a study of Core."""
    config = StudyConfiguration.from_mapping(load_yaml(STUDIES / name))
    wealth = Money(Decimal(1000000), Currency.EUR)
    return open_study(
        StudyDefinition(replace(config, **changes), wealth), str(DATA_DIR), files=article_files()
    )


def store_study_files(connection: psycopg.Connection, study: OpenStudy) -> None:
    """Store the data files that a study of Core names, as a client does before it sends it."""
    named = study.definition.config.data_files
    for digest in () if named is None else named.as_dict().values():
        store_file(connection, article_files()[digest])


def small_study(name: str = "ern_part2.yaml", *, last: date = date(1929, 6, 1)) -> OpenStudy:
    """Open a study of Core with a few cohorts from December 1928, before the crash."""
    return shipped_study(name, cohort_start_date=date(1928, 12, 1), cohort_end_date=last)


def create_run(
    connection: psycopg.Connection,
    study: OpenStudy,
    settings: Settings,
    *,
    cohorts_per_batch: int = 1,
    workers: int = 1,
) -> Run:
    """Create a run with small batches, which Core would only plan with very little memory."""
    max_units = cohorts_per_batch * len(study.param_configs)
    worker_bytes = estimate_memory(study, max_units=max_units).batch_bytes
    plan = WorkerPlan(max_units=max_units, workers=workers, worker_bytes=worker_bytes)
    store_study_files(connection, study)
    with patch.object(runs, "plan_workers", return_value=plan):
        return runs.create_run(connection, study, settings)


def expected_outcomes(study: OpenStudy) -> tuple[UnitOutcome, ...]:
    """Run the whole study here, without interruptions, in the order of ``list_outcomes``."""
    result = run_cohort_batch(study, range(len(study.cohorts)))
    return tuple(
        sorted(result.outcomes, key=lambda item: (item.configuration_index, item.cohort_index))
    )


def saved_outcomes(connection: psycopg.Connection, run: Run) -> tuple[UnitOutcome, ...]:
    """Return all the outcomes of a run."""
    return list_outcomes(connection, run.uuid, limit=1_000_000)


def wait_until(condition: Callable[[], object], what: str) -> None:
    """Wait for a condition, or fail after a time that no correct run needs."""
    end = time.monotonic() + DEADLINE_SECONDS
    while not condition():
        if time.monotonic() > end:
            raise AssertionError(f"waited too long for: {what}")
        time.sleep(0.01)


def wait_for_state(connection: psycopg.Connection, run: Run, state: runs.RunState) -> Run:
    """Wait until a run is in a state, failing at once if it ends in another one."""

    def reached() -> bool:
        current = get_run(connection, run.uuid)
        assert current.state == state or current.finished_at is None, current
        return current.state == state

    wait_until(reached, f"{state} run")
    return get_run(connection, run.uuid)


def running_workers(connection: psycopg.Connection, run: Run) -> list[UUID]:
    """Return the workers that hold a batch of a run."""
    return [
        worker
        for (worker,) in connection.execute(
            "SELECT worker FROM batches JOIN runs ON id = run_id"
            " WHERE uuid = %s AND batches.state = 'running' ORDER BY batch_index",
            [run.uuid],
        )
    ]


def worker_pids(of: UUID) -> list[int]:
    """Return the processes that have this run or worker in their arguments."""
    pids = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                command = (entry / "cmdline").read_bytes()
            except OSError:  # it has just ended
                continue
            if b"fbf.api.worker" in command and str(of).encode() in command:
                pids.append(int(entry.name))
    return pids


def _command(name: str) -> list[str]:
    """Return a command of fbf-api that also ends if these tests are killed."""
    code = (
        "import sys; from fbf.api.worker import _die_with_supervisor; "
        "_die_with_supervisor(int(sys.argv.pop(1))); from fbf.api.main import main; main()"
    )
    return [sys.executable, "-c", code, str(os.getpid()), name]


class SupervisorProcess:
    """A real ``fbf-api work``, with its log in a file."""

    def __init__(self, environment: dict[str, str], log: Path) -> None:
        self.log = log
        with log.open("ab") as output:
            self.process = subprocess.Popen(
                _command("work"),
                env=environment,
                stdout=output,
                stderr=output,
            )

    def stop(self, number: signal.Signals = signal.SIGTERM) -> int:
        """Send a signal and return the exit status."""
        self.process.send_signal(number)
        return self.process.wait(timeout=DEADLINE_SECONDS)

    def wait_for_log(self, text: str) -> None:
        """Wait until the log contains a text."""
        wait_until(lambda: text in self.log.read_text(), f"log with {text!r}")


def wait_at(gate: Path, cohort: int) -> str:
    """Return a fault that stops the batch of a cohort while a file exists."""
    return f"while cohorts.start == {cohort} and Path({str(gate)!r}).exists(): time.sleep(0.01)"


def write_cohorts(log: Path) -> str:
    """Return a fault that adds to a file the first cohort of each batch that is run."""
    return (
        f"with open({str(log)!r}, 'a') as file: "
        "file.write(f'{study.definition.config.name}:{cohorts.start}\\n')"
    )


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def service_environment(settings: Settings, directory: Path) -> dict[str, str]:
    """Write the configuration file of some settings, and return the environment that uses it."""
    file = directory / f"fbf-api-{uuid4().hex}.toml"
    file.write_text(
        f"data_dir = {json.dumps(str(settings.data_dir))}\n"
        f"port = {settings.port}\n"
        f"max_configurations = {settings.max_configurations}\n"
        f"memory_limit_mb = {settings.memory_limit_bytes // 2**20}\n"
        f"max_workers = {settings.max_workers}\n"
    )
    return os.environ | {
        "FBF_API_DATABASE_URL": settings.database_url,
        "FBF_API_CONFIG": str(file),
    }


@contextmanager
def server_process(
    command: str, environment: dict[str, str], log: Path
) -> Iterator[subprocess.Popen[bytes]]:
    output = log.open("ab")
    process: subprocess.Popen[bytes] = subprocess.Popen(
        _command(command),
        env=environment,
        stdout=output,
        stderr=output,
    )
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=DEADLINE_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        output.close()


def wait_for_health(base_url: str) -> None:
    def healthy() -> bool:
        try:
            response = httpx2.get(f"{base_url}/health", timeout=0.5)
        except httpx2.HTTPError:
            return False
        return response.status_code == 200

    wait_until(healthy, "the server to answer /health")
