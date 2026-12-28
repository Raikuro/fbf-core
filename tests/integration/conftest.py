"""Shared dataset and configuration fixtures for integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from fbf.core.domain.model.dataset import Dataset

# ---------------------------------------------------------------------------
# ERN Part 49 fixtures (S5.0 / S5.1)
# ---------------------------------------------------------------------------


@pytest.fixture
def ern_dataset() -> Dataset:
    """Load the canonical ERN SWR h720 dataset."""
    from fbf.core.datasets import load_canonical_dataset

    return load_canonical_dataset(Path("data/inputs/ern"))
