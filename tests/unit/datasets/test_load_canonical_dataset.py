"""Tests of the public loader of the canonical dataset."""

from __future__ import annotations

from pathlib import Path

import pytest

from fbf.core import load_canonical_dataset


def test_missing_data_directory_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_canonical_dataset(tmp_path / "missing")
