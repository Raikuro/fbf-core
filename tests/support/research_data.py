"""Pytest collection guard for tests that require pinned research data."""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache
from pathlib import Path

import pytest

from tools.fetch_data import data_problems, pinned_version

_ROOT = Path(__file__).resolve().parents[2]


@cache
def _problems(root: Path) -> tuple[str, ...]:
    return tuple(data_problems(root))


def _message(root: Path, problems: tuple[str, ...]) -> str:
    shown = problems[:5]
    lines = [
        f"Research data {pinned_version(root)} is required by this test module:",
        *shown,
    ]
    remaining = len(problems) - len(shown)
    if remaining:
        lines.append(f"... and {remaining} more problem(s)")
    lines.append("Run tools/fetch_data.py to download the pinned data.")
    return "\n".join(lines)


class _MissingResearchDataModule(pytest.Module):
    def __init__(
        self, *, path: Path, parent: pytest.Collector, message: str
    ) -> None:
        super().__init__(path=path, parent=parent)
        self._message = message

    def collect(self) -> Iterator[pytest.Item]:
        raise self.CollectError(self._message)


def pytest_pycollect_makemodule(
    module_path: Path, parent: pytest.Collector
) -> pytest.Module | None:
    """Fail collection before importing a module when pinned data is unavailable."""
    problems = _problems(_ROOT)
    if not problems:
        return None
    return _MissingResearchDataModule.from_parent(
        parent, path=module_path, message=_message(_ROOT, problems)
    )
