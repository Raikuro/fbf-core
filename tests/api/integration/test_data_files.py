"""Own data files: upload, download, persistence, and studies that use them."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from shutil import copytree

import psycopg
import pytest
from fastapi.testclient import TestClient

from fbf.api.app import create_app
from fbf.api.runs import RunStudyChanged, get_run, list_outcomes, open_run_study
from fbf.api.settings import Settings
from fbf.core import OpenStudy, StudyConfiguration, StudyDefinition, open_study
from tests.api.conftest import StartSupervisor
from tests.api.support import DATA_DIR, expected_outcomes, small_study, wait_until

_BASE_URL = "http://127.0.0.1"
_CSV = b"date,value\n1871-02-01,0.01\n1871-03-01,0.02\n"


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), base_url=_BASE_URL) as client:
        yield client


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _upload(client: TestClient, content: bytes = _CSV) -> str:
    response = client.post(
        "/files",
        content=content,
        headers={"Content-Type": "text/csv"},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["sha256"])


def _definition_with_file(study: OpenStudy, name: str, digest: str) -> str:
    mapping = study.definition.config.to_mapping()
    dataset = dict(mapping.get("dataset") or {})
    dataset["files"] = {name: digest}
    mapping["dataset"] = dataset
    definition = StudyDefinition(
        StudyConfiguration.from_mapping(mapping),
        study.definition.initial_wealth,
    )
    return definition.to_text()


def _changed_content(source: Path, change: str) -> bytes:
    lines = source.read_text().splitlines()
    header, first, *rest = lines
    day, raw = first.split(",", 1)
    lines = [header, f"{day},{raw}{change}", *rest]
    return ("\n".join(lines) + "\n").encode()


def test_a_file_can_be_uploaded_and_downloaded(
    client: TestClient, connection: psycopg.Connection
) -> None:
    digest = _upload(client)
    assert digest == _digest(_CSV)
    assert connection.execute("SELECT sha256, content FROM data_files").fetchall() == [
        (digest, _CSV)
    ]

    response = client.get(f"/files/{digest}")
    assert response.status_code == 200
    assert response.content == _CSV
    assert response.headers["content-type"] == "text/csv; charset=utf-8"

    missing = client.get(f"/files/{hashlib.sha256(b'other').hexdigest()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "file_not_found"
    assert client.get("/files/%00").status_code == 422


def test_uploading_the_same_file_twice_stores_it_once(
    client: TestClient, connection: psycopg.Connection
) -> None:
    first = _upload(client)
    second = _upload(client)
    assert first == second
    assert connection.execute("SELECT count(*) FROM data_files").fetchone() == (1,)


def test_damaged_file_is_rejected_and_not_stored(
    client: TestClient, connection: psycopg.Connection
) -> None:
    for content in (
        b"",
        b"\xff",
        b"date,value\n",
        b"date,value\n1871-02-01,NaN\n",
        b"other,header\n1871-02-01,0.01\n",
    ):
        response = client.post(
            "/files",
            content=content,
            headers={"Content-Type": "text/csv"},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "invalid_file"
    assert connection.execute("SELECT count(*) FROM data_files").fetchone() == (0,)


def test_files_require_csv_content_type(client: TestClient) -> None:
    for headers in (
        {},
        {"Content-Type": "application/json"},
        {"Content-Type": "text/plain"},
    ):
        response = client.post("/files", content=_CSV, headers=headers)
        assert response.status_code == 415
        assert response.json()["error"]["code"] == "unsupported_media_type"


def test_files_respect_the_body_limit(client: TestClient) -> None:
    too_large = b" " * (1024 * 1024 + 1)
    response = client.post(
        "/files",
        content=too_large,
        headers={"Content-Type": "text/csv"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_estimates_do_not_need_the_database_without_files(settings: Settings) -> None:
    study = small_study(last=date(1928, 12, 1))
    text = study.definition.to_text()
    missing = replace(settings, database_url="postgresql://fbf:secret@127.0.0.1:1/fbf")
    with TestClient(create_app(missing), base_url=_BASE_URL) as client:
        response = client.post(
            "/estimates",
            content=text.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
    assert response.status_code == 200, response.text
    assert response.json()["simulations"] >= 1


def test_estimates_use_stored_files_and_report_missing_ones(
    client: TestClient,
) -> None:
    content = _changed_content(DATA_DIR / "spx_tr_real.csv", "1")
    digest = _upload(client, content)
    study = small_study(last=date(1928, 12, 1))
    text = _definition_with_file(study, "equity", digest)
    response = client.post(
        "/estimates",
        content=text.encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["simulations"] >= 1

    missing = _definition_with_file(
        study, "equity", hashlib.sha256(b"not stored").hexdigest()
    )
    response = client.post(
        "/estimates",
        content=missing.encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "definition_cannot_run"


def test_a_run_uses_uploaded_files_even_after_current_data_changes(
    settings: Settings,
    connection: psycopg.Connection,
    start_supervisor: StartSupervisor,
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    copytree(DATA_DIR, data_dir)
    modified = _changed_content(DATA_DIR / "spx_tr_real.csv", "1")
    digest = _digest(modified)
    study = small_study("ern_part42.yaml", last=date(1928, 12, 1))
    text = _definition_with_file(study, "equity", digest)
    worker_settings = replace(settings, data_dir=data_dir)

    with TestClient(create_app(worker_settings), base_url=_BASE_URL) as client:
        assert _upload(client, modified) == digest
        response = client.post(
            "/runs",
            content=text.encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 202, response.text
        run_uuid = response.json()["uuid"]

        # The named file in the current data directory is no longer readable.
        (data_dir / "spx_tr_real.csv").write_bytes(b"garbage")
        supervisor = start_supervisor(worker_settings)
        supervisor.wait_for_log("ready")

        def completed() -> bool:
            run = get_run(connection, run_uuid)
            assert run.state != "failed", run
            return run.state == "completed"

        wait_until(completed, "the run with own files to complete")
        expected = open_study(
            StudyDefinition.from_text(text),
            str(DATA_DIR),
            files={digest: modified},
        )
        outcomes = sorted(
            list_outcomes(connection, run_uuid, limit=1_000_000),
            key=lambda item: (item.configuration_index, item.cohort_index),
        )
        assert tuple(outcomes) == expected_outcomes(expected)

        reopened = open_run_study(connection, run_uuid, data_dir)
        assert reopened.definition.config.data_files is not None
        assert reopened.definition.config.data_files.as_dict() == {"equity": digest}

        # A file that the study does not name still comes from current data.
        (data_dir / "bond_10y_tr_real.csv").write_bytes(
            _changed_content(DATA_DIR / "bond_10y_tr_real.csv", "1")
        )
        with pytest.raises(RunStudyChanged):
            open_run_study(connection, run_uuid, data_dir)
