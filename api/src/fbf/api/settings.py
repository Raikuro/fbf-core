"""Settings of the service, read from its configuration file and the environment."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
from psycopg.conninfo import conninfo_to_dict

_DEFAULT_FILE = "fbf-api.toml"
_DEFAULT_PORT = 8765
_DEFAULT_MAX_CONFIGURATIONS = 10_000
_TOPOLOGY = Path("/sys/devices/system/cpu")
_NAMES = {"data_dir", "port", "max_configurations", "memory_limit_mb", "max_workers"}


class SettingsError(ValueError):
    """A setting is missing or invalid."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Settings of the server, the supervisor, and the workers."""

    # Not in repr(), because it may hold the password.
    database_url: str = field(repr=False)
    data_dir: Path
    memory_limit_bytes: int
    max_workers: int
    port: int
    max_configurations: int = _DEFAULT_MAX_CONFIGURATIONS

    @classmethod
    def load(cls, environment: Mapping[str, str] = os.environ) -> Settings:
        """Read the configuration file, and the database URL from the environment.

        The file is ``FBF_API_CONFIG``, or ``fbf-api.toml`` in the current directory. Raises
        ``SettingsError`` for a wrong setting.
        """
        database_url = _database_url(environment)
        path = Path(environment.get("FBF_API_CONFIG") or _DEFAULT_FILE)
        values = _read(path)
        return cls(
            database_url=database_url,
            data_dir=_data_dir(values, path),
            memory_limit_bytes=_positive(
                values, "memory_limit_mb", _physical_memory_bytes() // 2 // 2**20
            )
            * 2**20,
            max_workers=_positive(values, "max_workers", _cores()),
            port=_port(values),
            max_configurations=_positive(
                values, "max_configurations", _DEFAULT_MAX_CONFIGURATIONS
            ),
        )


def _cores() -> int:
    """Count the cores that this process may use, each one once even if it has two threads (D011).

    Without the topology of the processor, which some systems do not give, count its threads.
    """
    threads = os.process_cpu_count() or 1
    try:
        cores = {
            (_TOPOLOGY / f"cpu{number}/topology/thread_siblings_list").read_text(encoding="ascii")
            for number in os.sched_getaffinity(0)
        }
    except (AttributeError, OSError):
        return threads
    return min(len(cores), threads)


def _physical_memory_bytes() -> int:
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def _read(path: Path) -> dict[str, Any]:
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise SettingsError(
            f"cannot read the configuration file {path.absolute()}: {error.strerror}. "
            "Set FBF_API_CONFIG to its path"
        ) from error
    except ValueError as error:  # also text that is not UTF-8
        raise SettingsError(f"{path} is not a valid TOML file: {error}") from error
    unknown = sorted(values.keys() - _NAMES)
    if unknown:
        raise SettingsError(
            f"{path} has an unknown setting, {unknown[0]!r}. The settings are "
            + ", ".join(sorted(_NAMES))
        )
    return values


def _database_url(environment: Mapping[str, str]) -> str:
    url = environment.get("FBF_API_DATABASE_URL", "")
    if not url:
        raise SettingsError("FBF_API_DATABASE_URL is not set")
    try:
        conninfo_to_dict(url)
    except psycopg.Error:
        # The original error may quote the URL with its password.
        raise SettingsError(
            "FBF_API_DATABASE_URL is not a valid URL, such as "
            "postgresql://user:password@127.0.0.1:5432/database"
        ) from None
    return url


def _data_dir(values: Mapping[str, Any], file: Path) -> Path:
    value = values.get("data_dir")
    if not isinstance(value, str) or not value:
        raise SettingsError("data_dir must be the path of a directory, in quotes")
    path = file.absolute().parent / value
    if not path.is_dir():
        raise SettingsError(f"data_dir is not a directory: {path}")
    return path.resolve()


def _positive(values: Mapping[str, Any], name: str, default: int) -> int:
    value = values.get(name, default)
    if type(value) is not int or value <= 0:
        raise SettingsError(f"{name} must be a positive whole number, not {value!r}")
    return value


def _port(values: Mapping[str, Any]) -> int:
    port = _positive(values, "port", _DEFAULT_PORT)
    if port > 65535:
        raise SettingsError(f"port must be at most 65535, not {port}")
    return port
