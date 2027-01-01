"""The server and its database: a restart, an outage, a wrong schema, and a slow query."""

from __future__ import annotations

import logging
import socket
import socketserver
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import replace

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from fbf.api.app import create_app
from fbf.api.settings import Settings
from tests.api.support import free_port

_BASE_URL = "http://127.0.0.1"
_PASSWORD = "outage-password"


def _client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings), base_url=_BASE_URL)


def _pipe(source: socket.socket, target: socket.socket) -> None:
    with suppress(OSError):
        while data := source.recv(65536):
            target.sendall(data)
    with suppress(OSError):
        target.shutdown(socket.SHUT_WR)


@contextmanager
def _forward(port: int, database_url: str) -> Iterator[None]:
    """Answer on a port by passing each connection to PostgreSQL."""
    parts = conninfo_to_dict(database_url)
    target = (str(parts["host"]), int(str(parts["port"])))

    class Forward(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            with socket.create_connection(target) as server:
                back = threading.Thread(target=_pipe, args=(server, self.request))
                back.start()
                _pipe(self.request, server)
                back.join()

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True
        daemon_threads = True

    with Server(("127.0.0.1", port), Forward) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith("fbf.api") and record.levelno == logging.WARNING
    ]


def test_the_next_request_works_after_postgresql_cuts_the_connections(
    settings: Settings, connection: psycopg.Connection
) -> None:
    with _client(settings) as client:
        assert client.get("/health").status_code == 200
        pool = client.app.state.pool  # type: ignore[attr-defined]
        with pool.connection(), pool.connection(), pool.connection(), pool.connection():
            pass
        cut = connection.execute(
            "SELECT count(pg_terminate_backend(pid, 5000)) FROM pg_stat_activity"
            " WHERE datname = current_database() AND pid <> pg_backend_pid()"
        ).fetchone()
        assert cut is not None
        assert cut[0] >= 4
        response = client.get("/health")
    assert response.status_code == 200, response.text


def test_the_server_answers_soon_after_a_long_outage_and_warns_once(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    port = free_port()
    url = make_conninfo(
        settings.database_url, host="127.0.0.1", port=port, password=_PASSWORD, sslmode="disable"
    )
    with _client(replace(settings, database_url=url)) as client:
        # Nothing listens yet. Each request waits for the pool, so this outage lasts 9 seconds, in
        # which the default delay between two attempts to connect grows to 8 seconds.
        for _ in range(3):
            assert client.get("/health").status_code == 503
        warnings = _warnings(caplog)
        with _forward(port, settings.database_url):
            response = client.get("/health")
            assert response.status_code == 200, response.text
    assert len(warnings) == 1, warnings
    assert "refused" in warnings[0]
    assert _PASSWORD not in caplog.text


def test_a_refused_login_is_logged_with_its_reason(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    url = make_conninfo(settings.database_url, user="nobody_here", password=_PASSWORD)
    with _client(replace(settings, database_url=url)) as client:
        assert client.get("/health").status_code == 503
    (warning,) = _warnings(caplog)
    assert "nobody_here" in warning
    assert _PASSWORD not in caplog.text


def test_a_wrong_schema_is_503_with_the_reason(
    settings: Settings, connection: psycopg.Connection
) -> None:
    connection.execute("UPDATE schema_version SET version = 99")
    with _client(settings) as client:
        for path in ("/health", "/runs"):
            response = client.get(path)
            assert response.status_code == 503
            assert response.json()["error"]["code"] == "wrong_schema"
            assert "99" in response.json()["error"]["message"]


def test_the_connections_of_the_server_limit_the_time_of_a_query(settings: Settings) -> None:
    with _client(settings) as client:
        pool = client.app.state.pool  # type: ignore[attr-defined]
        with pool.connection() as connection:
            assert connection.execute("SHOW statement_timeout").fetchone() == ("1min",)
