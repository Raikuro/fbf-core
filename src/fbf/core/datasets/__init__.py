"""Dataset loaders and builders.

Provides:
- ``load_canonical_dataset`` — the single entry point from a CSV directory
  to a runtime ``Dataset``.

The canonical production source is the CSV files described in ``DATASETS.md``.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fbf.core.datasets.ern import (
    PreparedErnDataset,
    ProjectionConfig,
    check_data_file,
    prepare_ern_dataset,
)
from fbf.core.domain.model.dataset import Dataset


def load_canonical_dataset(
    data_dir: Path,
    *,
    config: ProjectionConfig | None = None,
    required_through: date | None = None,
) -> Dataset:
    """Load the standard ERN dataset from canonical CSV sources.

    Parameters
    ----------
    data_dir:
        Directory containing the canonical CSV files
        (``spx_tr_real.csv``, ``bond_10y_tr_real.csv``, ``cpi.csv``).
    config:
        Optional historical cutoff and runtime projection rules.  When omitted,
        canonical runtime defaults are used.  A configured ``end_date`` must be
        the first day of a month.
    required_through:
        Latest snapshot date required by a study.  When supplied and no
        explicit projection end is configured, the projection is extended to
        cover it.  Must be the first day of a month.

    Returns
    -------
    Dataset
        Immutable market observations ready for study planning and simulation.
    """
    return prepare_ern_dataset(
        data_dir,
        config=config,
        required_through=required_through,
    ).dataset


__all__ = [
    "PreparedErnDataset",
    "ProjectionConfig",
    "check_data_file",
    "load_canonical_dataset",
    "prepare_ern_dataset",
]
