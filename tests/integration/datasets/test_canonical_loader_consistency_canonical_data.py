"""Canonical-data consistency test."""

from __future__ import annotations

from pathlib import Path

from fbf.core.datasets.ern import prepare_ern_dataset


def test_canonical_dataset_passes_validation() -> None:
    prepared = prepare_ern_dataset(Path("data/inputs/ern"))

    assert prepared.metadata.projection_end == prepared.dataset.end_date
