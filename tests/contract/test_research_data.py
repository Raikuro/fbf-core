"""Contracts for the external, versioned research-data pin."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_HASH_LINE = re.compile(r"[0-9a-f]{64}  [^\s].*\Z")


def test_no_research_data_path_is_tracked() -> None:
    paths = [
        line.split("  ", maxsplit=1)[1]
        for line in (_ROOT / "data" / "SHA256SUMS").read_text(
            encoding="utf-8"
        ).splitlines()
    ]
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z", "--", *paths],
            cwd=_ROOT,
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a Git checkout")
    tracked = [path for path in result.stdout.decode().split("\0") if path]

    assert not tracked, "\n".join(tracked)


def test_data_version_and_sha256_manifest_are_well_formed() -> None:
    version = (_ROOT / "data" / "VERSION").read_text(encoding="utf-8").splitlines()
    assert len(version) == 1
    assert re.fullmatch(r"v[1-9][0-9]*", version[0])

    lines = (_ROOT / "data" / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert lines
    assert all(_HASH_LINE.fullmatch(line) for line in lines)
