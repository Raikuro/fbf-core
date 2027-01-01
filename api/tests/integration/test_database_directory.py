"""The directory of the database: compose.yaml with and without compose.directory.yaml."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from uuid import uuid4

import pytest

_REPOSITORY = Path(__file__).resolve().parents[2]
_BOTH_FILES = "compose.yaml:compose.directory.yaml"

Compose = Callable[..., "subprocess.CompletedProcess[str]"]


@pytest.fixture
def compose(tmp_path: Path) -> Iterator[Compose]:
    """Run Docker Compose with some settings, and remove at the end what it created."""
    project = f"fbf-test-{uuid4().hex}"
    no_settings = tmp_path / "empty.env"  # the .env of the developer must not count
    no_settings.touch()

    def run(*arguments: str, **settings: str) -> subprocess.CompletedProcess[str]:
        environment = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("FBF_API_DB_", "COMPOSE_"))
        }
        return subprocess.run(
            ["docker", "compose", "--env-file", str(no_settings), "-p", project, *arguments],
            cwd=_REPOSITORY,
            env=environment | {"FBF_API_DB_PASSWORD": "test"} | settings,
            capture_output=True,
            text=True,
            check=False,
        )

    yield run
    run("down", "--volumes")


def test_the_default_is_a_volume_of_docker(compose: Compose) -> None:
    result = compose("config", "--format", "json")

    assert result.returncode == 0, result.stderr
    (mount,) = json.loads(result.stdout)["services"]["database"]["volumes"]
    assert (mount["type"], mount["source"]) == ("volume", "database")


def test_a_directory_replaces_the_volume(compose: Compose, tmp_path: Path) -> None:
    result = compose(
        "config", "--format", "json", COMPOSE_FILE=_BOTH_FILES, FBF_API_DB_DIRECTORY=str(tmp_path)
    )

    assert result.returncode == 0, result.stderr
    (mount,) = json.loads(result.stdout)["services"]["database"]["volumes"]
    assert (mount["type"], mount["source"]) == ("bind", str(tmp_path))


def test_one_setting_without_the_other_is_refused(compose: Compose, tmp_path: Path) -> None:
    directory_alone = compose("config", FBF_API_DB_DIRECTORY=str(tmp_path))
    file_alone = compose("config", COMPOSE_FILE=_BOTH_FILES)

    assert directory_alone.returncode != 0
    assert "COMPOSE_FILE" in directory_alone.stderr
    assert file_alone.returncode != 0
    assert "FBF_API_DB_DIRECTORY" in file_alone.stderr


def test_a_missing_directory_is_refused_and_not_created(compose: Compose, tmp_path: Path) -> None:
    directory = tmp_path / "disk"
    settings = {"COMPOSE_FILE": _BOTH_FILES, "FBF_API_DB_DIRECTORY": str(directory)}

    first_start = compose("create", **settings)
    assert first_start.returncode != 0
    assert "path does not exist" in first_start.stderr
    assert not directory.exists()

    # A container that already exists, as after a start of the computer without the disk.
    directory.mkdir()
    created = compose("create", **settings)
    assert created.returncode == 0, created.stderr
    directory.rmdir()
    later_start = compose("start", **settings)
    assert later_start.returncode != 0
    assert "path does not exist" in later_start.stderr
    assert not directory.exists()
