"""YAML loading helper for tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from tests.support.study_files import file_hash


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML mapping from *path*.

    As a client does, it gives the hash of each data file in place of its path.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise yaml.YAMLError(
            f"Expected YAML mapping at root of {path}, got {type(data).__name__}"
        )
    dataset = data.get("dataset")
    files = dataset.get("files") if isinstance(dataset, dict) else None
    if isinstance(files, dict):
        for name, value in files.items():
            files[name] = file_hash(path.parent / value)
    return data
