"""Tests for SQLite repository lock retry behaviour."""

from __future__ import annotations

import sqlite3

import pytest

from fbf.core.persistence.studies.sqlite.sqlite_repository import SQLiteRepository


def _repository() -> SQLiteRepository:
    return SQLiteRepository.__new__(SQLiteRepository)


def test_retry_on_lock_recovers_from_transient_lock_contention(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository()
    attempts: list[int] = []
    delays: list[float] = []

    def operation() -> str:
        attempts.append(len(attempts) + 1)
        if len(attempts) < 3:
            raise sqlite3.OperationalError("database is locked")
        return "completed"

    def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)

    assert repository._retry_on_lock(operation) == "completed"
    assert len(attempts) == 3
    assert delays == [0.05, 0.1]


def test_retry_on_lock_raises_last_lock_error_after_exhausting_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository()
    attempts: list[int] = []
    delays: list[float] = []
    errors = [
        sqlite3.OperationalError(f"database is locked (attempt {index})")
        for index in range(5)
    ]

    def operation() -> str:
        attempts.append(len(attempts) + 1)
        raise errors[len(attempts) - 1]

    def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)

    with pytest.raises(sqlite3.OperationalError) as exc_info:
        repository._retry_on_lock(operation)

    assert exc_info.value is errors[-1]
    assert len(attempts) == 5
    assert delays == [0.05, 0.1, 0.2, 0.4, 0.4]


def test_retry_on_lock_forwards_arguments_and_keywords() -> None:
    repository = _repository()

    def operation(first: int, *, second: str) -> tuple[int, str]:
        return first, second

    assert repository._retry_on_lock(operation, 7, second="value") == (7, "value")


def test_retry_on_lock_does_not_retry_non_operational_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository()
    attempts: list[int] = []
    delays: list[float] = []

    def operation() -> str:
        attempts.append(len(attempts) + 1)
        raise ValueError("unexpected failure")

    def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr("time.sleep", fake_sleep)

    with pytest.raises(ValueError, match="unexpected failure"):
        repository._retry_on_lock(operation)

    assert len(attempts) == 1
    assert delays == []
