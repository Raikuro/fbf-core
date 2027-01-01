"""Connection to the database, and creation or check of its tables."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.resources import files
from typing import Any
from urllib.parse import quote

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import ConnectionPool

from fbf.api.settings import Settings

SCHEMA_VERSION = 5
# The older versions that are upgraded (D068).
_UPGRADABLE_VERSIONS = (2, 3, 4)

# Keys of the advisory locks of this service. They are arbitrary, but must not change.
_SCHEMA_LOCK = 4_602_001
_SUPERVISOR_LOCK = 4_602_002

# For the pool of the server. The slowest query is the first summary of a run: about 6 s for
# 6.5 million simulations. Deleting a run has no limit.
_STATEMENT_TIMEOUT = "60s"
# Short, so that the server answers again soon after PostgreSQL returns.
_RECONNECT_TIMEOUT_SECONDS = 2.0

_log = logging.getLogger("fbf.api.database")


class SchemaError(Exception):
    """The database holds other tables, or those of another version."""


def redact(text: str, database_url: str) -> str:
    """Remove the database URL and its password from a text for the log."""
    secrets = [database_url]
    try:
        password = conninfo_to_dict(database_url).get("password")
    except psycopg.Error:
        password = None
    if password:
        secrets += [str(password), quote(str(password), safe="")]
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def create_pool(settings: Settings) -> ConnectionPool[psycopg.Connection]:
    """Return the closed pool of the server. It replaces the connections that no longer work."""

    def check(connection: psycopg.Connection) -> None:
        try:
            ConnectionPool.check_connection(connection)
        except Exception:
            # PostgreSQL probably restarted: discard now all the others that are dead too. One by
            # one, with the delay of the pool between them, the request would time out.
            pool.check()
            raise

    pool: ConnectionPool[psycopg.Connection] = ConnectionPool(
        conninfo=settings.database_url,
        connection_class=_reporting_connection(settings.database_url),
        min_size=0,
        max_size=10,
        kwargs={"autocommit": True, "connect_timeout": 10},
        configure=_configure,
        check=check,
        reconnect_timeout=_RECONNECT_TIMEOUT_SECONDS,
        timeout=3.0,
        open=False,
    )
    return pool


def _configure(connection: psycopg.Connection) -> None:
    connection.execute(f"SET statement_timeout = '{_STATEMENT_TIMEOUT}'")


def _reporting_connection(database_url: str) -> type[psycopg.Connection]:
    """Return a connection class that logs why it cannot connect, once for each new reason.

    The pool only tells the requests that it has no connection for them.
    """
    reported: str | None = None

    class ReportingConnection(psycopg.Connection):
        @classmethod
        def connect(cls, conninfo: str = "", **kwargs: Any) -> ReportingConnection:
            nonlocal reported
            try:
                connection = super().connect(conninfo, **kwargs)
            except psycopg.OperationalError as error:
                reason = redact(str(error), database_url)
                if reason != reported:
                    reported = reason
                    _log.warning("cannot connect to the database: %s", reason)
                raise
            reported = None
            return connection

    return ReportingConnection


def connect(database_url: str) -> psycopg.Connection:
    """Open an autocommit connection, creating or checking the tables."""
    connection = psycopg.connect(database_url, autocommit=True, connect_timeout=10)
    try:
        prepare_schema(connection)
    except BaseException:
        connection.close()
        raise
    return connection


def prepare_schema(connection: psycopg.Connection) -> None:
    """Create the tables in an empty database, upgrade versions 2 to 4, or check the version."""
    with connection.transaction():
        # Two processes may start at once with an empty database.
        connection.execute("SELECT pg_advisory_xact_lock(%s)", [_SCHEMA_LOCK])
        tables = {
            name
            for (name,) in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"
            )
        }
        if not tables:
            schema = files("fbf.api").joinpath("schema.sql").read_bytes()
            connection.execute(schema)
            connection.execute("INSERT INTO schema_version VALUES (%s)", [SCHEMA_VERSION])
            return
        if "schema_version" not in tables:
            raise SchemaError("the database is not empty and was not created by fbf-api")
        found = [version for (version,) in connection.execute("SELECT version FROM schema_version")]
        if len(found) == 1 and found[0] in _UPGRADABLE_VERSIONS:
            if found == [2]:
                connection.execute(
                    "ALTER TABLE runs ADD COLUMN start_capes numeric[],"
                    " ADD COLUMN start_drawdowns numeric[]"
                )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS data_files ("
                " sha256 text PRIMARY KEY, content bytea NOT NULL)"
            )
            connection.execute("ALTER TABLE runs ADD COLUMN core_source_hash text")
            connection.execute("UPDATE schema_version SET version = %s", [SCHEMA_VERSION])
        elif found != [SCHEMA_VERSION]:
            raise SchemaError(
                f"the database has schema version {', '.join(map(str, found)) or 'unknown'}, but "
                f"this fbf-api needs version {SCHEMA_VERSION}, and only upgrades versions "
                f"{', '.join(map(str, _UPGRADABLE_VERSIONS))}. Use another database and run the "
                "studies again"
            )


@contextmanager
def snapshot(connection: psycopg.Connection) -> Iterator[None]:
    """Make several queries see one state, so a run deleted in between does not look empty."""
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        yield


def take_supervisor_lock(connection: psycopg.Connection) -> bool:
    """Take the lock of the only supervisor, held until this connection closes."""
    row = connection.execute("SELECT pg_try_advisory_lock(%s)", [_SUPERVISOR_LOCK]).fetchone()
    return row == (True,)


def is_supervisor_running(connection: psycopg.Connection) -> bool:
    """Say whether some process holds the lock of the supervisor of this database."""
    # PostgreSQL shows the key of an advisory lock in two halves of 32 bits.
    row = connection.execute(
        "SELECT EXISTS (SELECT FROM pg_locks WHERE locktype = 'advisory' AND granted"
        " AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
        " AND classid = 0 AND objid = %s AND objsubid = 1)",
        [_SUPERVISOR_LOCK],
    ).fetchone()
    return row == (True,)
