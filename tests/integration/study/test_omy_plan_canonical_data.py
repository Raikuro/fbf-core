"""Canonical-data regression test for OMY duration loading."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from fbf.core.study.builder import build_omy_study_plan
from tests.unit.study.test_omy_plan import _make_omy_config


def test_omy_loads_its_own_duration_without_an_omy_section() -> None:
    """The base configuration may not declare the OMY months that the builder receives."""
    config = _make_omy_config()
    cohort = date(2060, 1, 1)
    config = replace(
        config,
        omy_duration_months=24,
        base_config=replace(
            config.base_config, cohort_start_date=cohort, cohort_end_date=cohort
        ),
    )

    built = build_omy_study_plan(config, "data/inputs/ern")

    assert built.dataset_metadata is not None
    assert built.dataset_metadata.projection_end == date(2092, 1, 1)
