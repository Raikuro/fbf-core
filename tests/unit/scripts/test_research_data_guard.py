"""Tests for the collection-time research-data guard."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from tests.support import research_data


def _root(tmp_path: Path, *, include_file: bool) -> Path:
    root = tmp_path / "repo"
    (root / "data").mkdir(parents=True)
    (root / "data" / "VERSION").write_text("v1\n", encoding="utf-8")
    content = b"pinned"
    (root / "data" / "SHA256SUMS").write_text(
        f"{hashlib.sha256(content).hexdigest()}  data/research.bin\n",
        encoding="utf-8",
    )
    if include_file:
        (root / "data" / "research.bin").write_bytes(content)
    return root


def test_missing_data_fails_module_collection_before_import_or_skip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _root(tmp_path, include_file=False)
    module_path = tmp_path / "test_requires_research.py"
    module_path.write_text(
        'raise FileNotFoundError("module import ran")\n'
        "import pytest\n"
        "@pytest.mark.skip\n"
        "def test_skipped():\n"
        "    pass\n",
        encoding="utf-8",
    )
    config = pytest.Config.fromdictargs({}, [])
    session = pytest.Session.from_config(config)
    monkeypatch.setattr(research_data, "_ROOT", root)
    research_data._problems.cache_clear()

    module = research_data.pytest_pycollect_makemodule(module_path, session)

    assert module is not None
    with pytest.raises(module.CollectError) as error:
        list(module.collect())
    assert "Research data v1" in str(error.value)
    assert "missing: data/research.bin" in str(error.value)
    assert "tools/fetch_data.py" in str(error.value)


def test_research_data_guard_returns_none_when_all_files_are_right(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _root(tmp_path, include_file=True)
    config = pytest.Config.fromdictargs({}, [])
    session = pytest.Session.from_config(config)
    monkeypatch.setattr(research_data, "_ROOT", root)
    research_data._problems.cache_clear()

    assert research_data.pytest_pycollect_makemodule(
        tmp_path / "test_synthetic.py", session
    ) is None
