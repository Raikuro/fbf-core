from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from fbf.api.database import connect
from fbf.api.settings import Settings
from tests.api.support import DATA_DIR, SupervisorProcess, service_environment


@pytest.fixture
def database_url() -> Iterator[str]:
    """Create an empty database for one test."""
    server = os.environ["FBF_API_TEST_DATABASE_URL"]
    name = f"test_{uuid4().hex}"
    with psycopg.connect(server, autocommit=True) as connection:
        connection.execute(f"CREATE DATABASE {name}")
        yield make_conninfo(server, dbname=name)
        connection.execute(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        database_url=database_url,
        data_dir=DATA_DIR,
        memory_limit_bytes=1024 * 2**20,
        max_workers=4,
        port=1,
    )


@pytest.fixture
def connection(settings: Settings) -> Iterator[psycopg.Connection]:
    with connect(settings.database_url) as connection:
        yield connection


type StartSupervisor = Callable[..., SupervisorProcess]


@pytest.fixture
def start_supervisor(settings: Settings, tmp_path: Path) -> Iterator[StartSupervisor]:
    """Start supervisors with the settings of the test, and kill them at its end.

    ``fault`` is the body of a function that every worker calls before it runs a batch, with
    ``study`` and ``cohorts``. It is loaded by the interpreter, not by the service.
    """
    started: list[SupervisorProcess] = []

    def start(settings: Settings = settings, fault: str = "pass") -> SupervisorProcess:
        shim = tmp_path / "shim"
        shim.mkdir(exist_ok=True)
        shim.joinpath("sitecustomize.py").write_text(
            "import os, signal, time\n"
            "from pathlib import Path\n"
            "import fbf.core\n"
            "run_cohort_batch = fbf.core.run_cohort_batch\n"
            "def fault(study, cohorts):\n    "
            + "\n    ".join(fault.strip().splitlines())
            + "\ndef run_with_fault(study, cohorts):\n"
            "    fault(study, cohorts)\n"
            "    return run_cohort_batch(study, cohorts)\n"
            "fbf.core.run_cohort_batch = run_with_fault\n"
        )
        environment = service_environment(settings, tmp_path) | {
            "PYTHONPATH": f"{shim}:{os.environ['PYTHONPATH']}"
        }
        supervisor = SupervisorProcess(environment, tmp_path / f"supervisor-{len(started)}.log")
        started.append(supervisor)
        return supervisor

    yield start
    for supervisor in started:
        if supervisor.process.poll() is None:
            supervisor.process.kill()
            supervisor.process.wait()
