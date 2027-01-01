"""Data files stored in the database by SHA-256, and their lookup for studies."""

from __future__ import annotations

import hashlib

import psycopg

from fbf.core import StudyDefinition


class FileNotStored(Exception):
    """No stored data file has this SHA-256."""

    def __init__(self, sha256: str) -> None:
        super().__init__(f"there is no stored data file {sha256}")
        self.sha256 = sha256


def store_file(connection: psycopg.Connection, content: bytes) -> str:
    """Store *content* once by its SHA-256 and return the digest."""
    digest = hashlib.sha256(content).hexdigest()
    connection.execute(
        "INSERT INTO data_files (sha256, content) VALUES (%s, %s)"
        " ON CONFLICT (sha256) DO NOTHING",
        [digest, content],
    )
    return digest


def get_file(connection: psycopg.Connection, sha256: str) -> bytes:
    """Return the stored file with *sha256*."""
    row = connection.execute(
        "SELECT content FROM data_files WHERE sha256 = %s", [sha256]
    ).fetchone()
    if row is None:
        raise FileNotStored(sha256)
    content = row[0]
    return bytes(content)


def get_study_files(
    connection: psycopg.Connection, definition: StudyDefinition
) -> dict[str, bytes]:
    """Return the stored files named by *definition*, keyed by SHA-256."""
    data_files = definition.config.data_files
    if data_files is None:
        return {}
    hashes = list(dict.fromkeys(data_files.as_dict().values()))
    rows = connection.execute(
        "SELECT sha256, content FROM data_files WHERE sha256 = ANY(%s)", [hashes]
    ).fetchall()
    return {sha256: bytes(content) for sha256, content in rows}
