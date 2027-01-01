from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.database import SCHEMA_VERSION, SchemaError, connect
from fbf.api.queue import claim_batch, save_batch
from fbf.api.settings import Settings
from fbf.core import run_cohort_batch
from tests.api.support import create_run, small_study


def _open_and_close(settings: Settings) -> None:
    connect(settings.database_url).close()


def test_processes_that_start_at_once_create_the_schema_once(settings: Settings) -> None:
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(_open_and_close, [settings] * 8))

    with connect(settings.database_url) as connection:
        versions = connection.execute("SELECT version FROM schema_version").fetchall()
    assert versions == [(SCHEMA_VERSION,)]


def _columns(connection: psycopg.Connection) -> list[tuple[object, ...]]:
    return connection.execute(
        "SELECT table_name, column_name, data_type, udt_name, is_nullable, column_default"
        " FROM information_schema.columns WHERE table_schema = 'public'"
        " ORDER BY table_name, ordinal_position"
    ).fetchall()


def test_a_database_of_version_2_is_upgraded_and_keeps_its_runs(settings: Settings) -> None:
    study = small_study(last=date(1929, 1, 1))
    with connect(settings.database_url) as connection:
        new_columns = _columns(connection)
        run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
        batch = claim_batch(connection, run.uuid, uuid4())
        assert batch is not None
        save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))
        # The tables of version 2 are these without three columns or the data files.
        connection.execute(
            "ALTER TABLE runs DROP COLUMN start_capes, DROP COLUMN start_drawdowns,"
            " DROP COLUMN core_source_hash"
        )
        connection.execute("DROP TABLE data_files")
        connection.execute("UPDATE schema_version SET version = 2")

    # The server upgrades it at the first request, while other processes start.
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(_open_and_close, [settings] * 4))
        response = client.get(f"/runs/{run.uuid}/results")

    assert response.status_code == 200, response.text
    answer = response.json()
    assert (answer["complete"], answer["cohorts"]) == (True, len(study.cohorts))
    assert [item["simulations"] for item in answer["configurations"]] == [
        len(study.cohorts)
    ] * len(study.param_configs)
    with connect(settings.database_url) as connection:
        assert _columns(connection) == new_columns
        assert connection.execute("SELECT version FROM schema_version").fetchall() == [
            (SCHEMA_VERSION,)
        ]
        assert connection.execute(
            "SELECT start_capes, start_drawdowns FROM runs"
        ).fetchall() == [(None, None)]


@pytest.mark.parametrize("version", [3, 4])
def test_a_database_of_a_later_version_is_upgraded_and_keeps_its_runs(
    settings: Settings, version: int
) -> None:
    study = small_study(last=date(1929, 1, 1))
    with connect(settings.database_url) as connection:
        new_columns = _columns(connection)
        run = create_run(connection, study, settings, cohorts_per_batch=len(study.cohorts))
        connection.execute("ALTER TABLE runs DROP COLUMN core_source_hash")
        if version == 3:
            connection.execute("DROP TABLE data_files")
        connection.execute("UPDATE schema_version SET version = %s", [version])

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        response = client.get(f"/runs/{run.uuid}")

    assert response.status_code == 200, response.text
    with connect(settings.database_url) as connection:
        assert _columns(connection) == new_columns
        assert connection.execute("SELECT version FROM schema_version").fetchall() == [
            (SCHEMA_VERSION,)
        ]


@pytest.mark.parametrize("version", [1, SCHEMA_VERSION + 1])
def test_another_schema_version_is_refused(settings: Settings, version: int) -> None:
    with connect(settings.database_url) as connection:
        connection.execute("UPDATE schema_version SET version = %s", [version])

    with pytest.raises(SchemaError, match=f"has schema version {version}, .* only upgrades"):
        connect(settings.database_url)


def test_a_database_of_another_program_is_refused_and_not_changed(settings: Settings) -> None:
    with psycopg.connect(settings.database_url, autocommit=True) as connection:
        connection.execute("CREATE TABLE runs (id int)")

        with pytest.raises(SchemaError, match="was not created by fbf-api"):
            connect(settings.database_url)

        tables = connection.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        assert tables.fetchall() == [("runs",)]
