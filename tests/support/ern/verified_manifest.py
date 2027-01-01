"""Verified runtime cohort manifest for tests.

The manifest is derived from canonical historical inputs, for the cohorts of the
articles; no projected manifest is committed.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Any

from fbf.core.datasets.ern import load_cape_rows, prepare_ern_dataset
from tests.support.ern.cohort_manifest import CohortManifest, build_effective_manifest
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tools.ern.build_cohort_manifest import manifest_to_dict

ARTICLE_FEE = Decimal("0.0005")


@lru_cache(maxsize=1)
def verified_manifest() -> CohortManifest:
    """Return the effective manifest built from canonical historical inputs."""
    prepared = prepare_ern_dataset(
        CANONICAL_DATA_DIR,
        required_through=date(2075, 12, 1),
    )
    return build_effective_manifest(
        dataset=prepared.dataset,
        metadata=prepared.metadata,
        cape_rows=load_cape_rows(CANONICAL_DATA_DIR),
        cohort_start=date(1871, 2, 1),
        cohort_end=date(2015, 12, 1),
        fee=ARTICLE_FEE,
        require_cape=True,
    )


def verified_manifest_data() -> dict[str, Any]:
    """Return the effective manifest in its JSON-compatible shape."""
    return manifest_to_dict(verified_manifest())
