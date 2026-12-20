"""Publication-time CAPE vintage fixtures for Part 19/20 residual-anchor research.

The fixtures under ``tests/fixtures/ern/cape_vintages/`` are research evidence
only.  They replace only the CAPE series of a Part 20 context while leaving the
prepared market dataset, plan assumptions, fee, and manifestation rules fixed.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from fbf.core.datasets import load_canonical_dataset
from fbf.core.datasets.ern import (
    PreparedErnDataset,
    ProjectionConfig,
    load_cape_rows,
    prepare_ern_dataset,
)
from fbf.core.research.cohort_manifest import build_effective_manifest
from fbf.core.research.part20_planner import (
    PART20_EXPENSE_RATIO,
    PART20_INITIAL_WEALTH,
    Part20ExecutionContext,
    build_cohort_populations,
)
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.ern.verified_manifest import verified_manifest_path

VINTAGE_ROOT = FIXTURE_DATA_DIR / "cape_vintages"
VINTAGE_IDS = ("part1920_20170821", "part1920_20171013")
PROVENANCE_PATH = VINTAGE_ROOT / "provenance.json"

_COHORT_START = date(1871, 2, 1)
_COHORT_END = date(2015, 12, 1)
_REQUIRED_THROUGH = date(2075, 12, 1)


def fixture_dir(vintage_id: str) -> Path:
    """Return the directory holding one vintage fixture."""
    return VINTAGE_ROOT / vintage_id


def load_provenance() -> dict[str, Any]:
    """Load the fixture provenance document."""
    return cast(
        dict[str, Any],
        json.loads(PROVENANCE_PATH.read_text(encoding="utf-8")),
    )


def prepare_canonical_dataset(
    historical_cutoff: date | None = None,
) -> PreparedErnDataset:
    """Prepare the canonical market dataset used by all controlled contexts.

    When ``historical_cutoff`` is supplied, it is passed as the projection
    configuration's historical cutoff while keeping the same required
    projection horizon.  This isolates historical data coverage from the CAPE
    series.
    """
    config = (
        None
        if historical_cutoff is None
        else ProjectionConfig(historical_data_cutoff=historical_cutoff)
    )
    return prepare_ern_dataset(
        CANONICAL_DATA_DIR,
        config=config,
        required_through=_REQUIRED_THROUGH,
    )


def build_canonical_context() -> Part20ExecutionContext:
    """Return the canonical Part 20 context used for the audit baseline."""
    return Part20ExecutionContext.create(
        verified_manifest_path(),
        load_canonical_dataset(CANONICAL_DATA_DIR),
    )


def build_context_from_cape_dir(
    cape_dir: Path,
    *,
    prepared: PreparedErnDataset,
) -> Part20ExecutionContext:
    """Build a Part 20 context with only CAPE replaced from ``cape_dir``."""
    manifest = build_effective_manifest(
        dataset=prepared.dataset,
        metadata=prepared.metadata,
        cape_rows=load_cape_rows(cape_dir),
        cohort_start=_COHORT_START,
        cohort_end=_COHORT_END,
        fee=PART20_EXPENSE_RATIO,
        require_cape=False,
    )
    populations = build_cohort_populations(manifest)
    max_horizon = {
        entry.cohort_date: entry.max_horizon_months
        for entry in manifest.cohorts
        if entry.market_available
    }
    return Part20ExecutionContext(
        manifest=manifest,
        trajectory=prepared.dataset,
        initial_wealth=PART20_INITIAL_WEALTH,
        populations=populations,
        _max_horizon=max_horizon,
    )


def build_vintage_context(
    vintage_id: str,
    *,
    prepared: PreparedErnDataset | None = None,
) -> Part20ExecutionContext:
    """Build a Part 20 context using one recovered CAPE vintage fixture."""
    dataset = prepared if prepared is not None else prepare_canonical_dataset()
    return build_context_from_cape_dir(fixture_dir(vintage_id), prepared=dataset)


def high_cohorts(ctx: Part20ExecutionContext) -> set[str]:
    """Return the HIGH-CAPE cohort start-date strings for ``ctx``."""
    return set(ctx.populations.high_dates)


def cape_series_for_dir(cape_dir: Path) -> dict[str, Decimal]:
    """Return a date-string to CAPE value mapping for a CAPE source directory."""
    return dict(load_cape_rows(cape_dir))
