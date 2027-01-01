from __future__ import annotations

import os
from pathlib import Path

import pytest

from fbf.api.settings import Settings, SettingsError

_SHIPPED = Path(__file__).resolve().parents[2] / "fbf-api.toml"


def _environment(tmp_path: Path, text: str = 'data_dir = "."') -> dict[str, str]:
    file = tmp_path / "service.toml"
    file.write_text(text, encoding="utf-8")
    return {
        "FBF_API_DATABASE_URL": "postgresql://fbf:secret@127.0.0.1/fbf",
        "FBF_API_CONFIG": str(file),
    }


def test_every_setting_is_read(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    settings = Settings.load(
        _environment(
            tmp_path,
            'data_dir = "data"\nport = 9000\nmax_configurations = 7\n'
            "memory_limit_mb = 300\nmax_workers = 3\n",
        )
    )

    assert settings.data_dir == (tmp_path / "data").resolve()
    assert settings.port == 9000
    assert settings.max_configurations == 7
    assert settings.memory_limit_bytes == 300 * 2**20
    assert settings.max_workers == 3


def test_defaults(tmp_path: Path) -> None:
    settings = Settings.load(_environment(tmp_path))

    physical = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    assert 0.49 * physical < settings.memory_limit_bytes <= physical / 2
    assert 1 <= settings.max_workers <= len(os.sched_getaffinity(0))
    assert (settings.port, settings.max_configurations) == (8765, 10_000)


@pytest.mark.parametrize(
    ("usable", "expected"),
    [({0, 1, 2, 3}, 2), ({0, 1}, 2), ({0, 2}, 1), ({3}, 1), ({0, 1, 3}, 2)],
)
def test_one_worker_for_each_core_that_the_process_may_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, usable: set[int], expected: int
) -> None:
    for number, siblings in enumerate(("0,2", "1,3", "0,2", "1,3")):
        topology = tmp_path / "cpus" / f"cpu{number}" / "topology"
        topology.mkdir(parents=True)
        (topology / "thread_siblings_list").write_text(siblings + "\n", encoding="ascii")
    monkeypatch.setattr("fbf.api.settings._TOPOLOGY", tmp_path / "cpus")
    monkeypatch.setattr(os, "sched_getaffinity", lambda _: usable)
    monkeypatch.setattr(os, "process_cpu_count", lambda: len(usable))

    assert Settings.load(_environment(tmp_path)).max_workers == expected


def test_without_the_topology_each_thread_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("fbf.api.settings._TOPOLOGY", tmp_path / "missing")
    monkeypatch.setattr(os, "process_cpu_count", lambda: 6)

    assert Settings.load(_environment(tmp_path)).max_workers == 6


def test_the_shipped_file_is_found_in_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = _SHIPPED.read_text(encoding="utf-8")
    # Its directory is that of a checkout of Core next to this one, which a worktree may not have.
    data = tmp_path / "fbf-core" / "data" / "inputs" / "ern"
    data.mkdir(parents=True)
    service = tmp_path / "fbf-api"
    service.mkdir()
    (service / "fbf-api.toml").write_text(text, encoding="utf-8")
    monkeypatch.chdir(service)

    settings = Settings.load({"FBF_API_DATABASE_URL": "postgresql://127.0.0.1/fbf"})
    assert settings.data_dir == data.resolve()
    assert settings.max_configurations == 10_000


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "data_dir must be"),
        ("data_dir = 3", "data_dir must be"),
        ('data_dir = "/does/not/exist"', "data_dir is not a directory"),
        ('data_dir = "."\nmemory_limit_mb = 0', "memory_limit_mb must be a positive"),
        ('data_dir = "."\nmemory_limit_mb = "2GB"', "memory_limit_mb must be a positive"),
        ('data_dir = "."\nmax_workers = -1', "max_workers must be a positive"),
        ('data_dir = "."\nmax_configurations = true', "max_configurations must be a positive"),
        ('data_dir = "."\nmax_configurations = 1.5', "max_configurations must be a positive"),
        ('data_dir = "."\nport = 65536', "port must be at most 65535"),
        ('data_dir = "."\nmax_configuration = 5', "unknown setting, 'max_configuration'"),
        ("data_dir = .", "not a valid TOML file"),
    ],
)
def test_a_wrong_setting_is_named(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(SettingsError, match=message):
        Settings.load(_environment(tmp_path, text))


def test_a_missing_file_or_url_is_reported(tmp_path: Path) -> None:
    environment = _environment(tmp_path)
    with pytest.raises(SettingsError, match="FBF_API_DATABASE_URL is not set"):
        Settings.load(environment | {"FBF_API_DATABASE_URL": ""})
    with pytest.raises(SettingsError, match=r"cannot read .*Set FBF_API_CONFIG"):
        Settings.load(environment | {"FBF_API_CONFIG": str(tmp_path / "missing.toml")})


@pytest.mark.parametrize(
    "url", ["postgresql://fbf:secret@[::1/fbf", "mysql://fbf:secret@host/fbf", "fbf:secret"]
)
def test_the_password_is_never_shown(tmp_path: Path, url: str) -> None:
    environment = _environment(tmp_path)
    assert "secret" not in repr(Settings.load(environment))
    with pytest.raises(SettingsError, match="not a valid URL") as raised:
        Settings.load(environment | {"FBF_API_DATABASE_URL": url})
    assert "secret" not in str(raised.value)
    assert raised.value.__suppress_context__
