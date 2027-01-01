"""The log of a real server process never holds the password of the database."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import httpx2
from psycopg.conninfo import conninfo_to_dict

from fbf.api.settings import Settings
from tests.api.support import free_port, server_process, service_environment, wait_for_health

_PASSWORD = "hunter2-in-the-url"


def test_an_unexpected_error_is_logged_once_without_the_password(
    settings: Settings, tmp_path: Path
) -> None:
    parts = conninfo_to_dict(settings.database_url)
    url = (
        f"postgresql://{parts['user']}:{_PASSWORD}@{parts['host']}:{parts['port']}/{parts['dbname']}"
    )
    # Loaded by the interpreter, not by the service: reading a run fails, quoting the URL.
    shim = tmp_path / "shim"
    shim.mkdir()
    shim.joinpath("sitecustomize.py").write_text(
        "import os\n"
        "import fbf.api.runs\n"
        "def get_run(*args):\n"
        "    raise RuntimeError('boom ' + os.environ['FBF_API_DATABASE_URL'])\n"
        "fbf.api.runs.get_run = get_run\n"
    )
    port = free_port()
    environment = service_environment(
        replace(settings, database_url=url, port=port), tmp_path
    )
    environment["PYTHONPATH"] = f"{shim}:{os.environ['PYTHONPATH']}"
    log = tmp_path / "serve.log"
    with server_process("serve", environment, log):
        wait_for_health(f"http://127.0.0.1:{port}")
        response = httpx2.get(f"http://127.0.0.1:{port}/runs/{uuid4()}", timeout=10)
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
    # The process has ended, so its log is whole.
    text = log.read_text()
    assert "RuntimeError: boom" in text
    assert _PASSWORD not in text
    assert text.count("Traceback (most recent call last)") == 1
