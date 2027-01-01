"""Shared batching helpers for the ERN success grid."""

from __future__ import annotations

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from decimal import Decimal
from functools import lru_cache

import numpy as np
from numpy.typing import NDArray

from fbf.core.application import (
    OpenStudy,
    open_study,
    plan_workers,
    run_cohort_batch,
    split_cohorts,
)
from fbf.core.domain.model.money import Currency, Money
from fbf.core.study import StudyConfiguration
from fbf.core.study.definition import StudyDefinition
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml

type Cell = tuple[Decimal, Decimal, int, Decimal]

STUDIES = CANONICAL_DATA_DIR.parents[2] / "examples" / "studies"


@lru_cache
def open_success_study(name: str) -> OpenStudy:
    """Open one grid or separate 2016 ERN study."""
    if name not in {"grid", "part1", "part2", "part3"}:
        raise ValueError(f"Unknown success study: {name}")

    filenames = {
        "grid": "ern_success_grid_2016.yaml",
        "part1": "ern_grid_2016.yaml",
        "part2": "ern_part2_2016.yaml",
        "part3": "ern_part3_replication.yaml",
    }
    config = StudyConfiguration.from_mapping(load_yaml(STUDIES / filenames[name]))
    if name == "part3":
        grid_config = StudyConfiguration.from_mapping(
            load_yaml(STUDIES / filenames["grid"])
        )
        config = replace(
            config,
            projection_config=grid_config.projection_config,
            data_files=grid_config.data_files,
        )
    definition = StudyDefinition(
        config=config,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
    )
    return open_study(definition, str(CANONICAL_DATA_DIR), files=article_files())


def cells(study: OpenStudy) -> tuple[Cell, ...]:
    """Return every parameter cell in configuration order."""
    return tuple(
        (
            Decimal(str(config.values["equity_allocation"])),
            Decimal(str(config.values["withdrawal_rate"])),
            int(config.values["horizon_years"]),
            Decimal(str(config.values["final_value_target"])),
        )
        for config in study.param_configs
    )


def _run_batch(name: str, cohorts: range) -> NDArray[np.bool_]:
    """Successes of a batch, by cohort and configuration. Each process opens a study once."""
    study = open_success_study(name)
    # The outcomes stay here: those of the whole grid do not fit in the parent process.
    outcomes = run_cohort_batch(study, cohorts).outcomes
    received = np.zeros((len(cohorts), len(study.param_configs)), dtype=np.bool_)
    for outcome in outcomes:
        received[outcome.cohort_index - cohorts.start, outcome.configuration_index] = (
            outcome.success
        )
    assert len(outcomes) == received.size
    return received


def run_success_studies(names: tuple[str, ...]) -> dict[str, NDArray[np.bool_]]:
    """Run whole studies in batches with one process pool.

    Each array says if a simulation succeeded, by cohort and configuration.
    """
    batches = {name: split_cohorts(open_success_study(name)) for name in names}
    workers = min(
        plan_workers(open_success_study(name), memory_limit_bytes=2 * 2**30).workers
        for name in names
    )
    with ProcessPoolExecutor(
        max_workers=min(4, os.cpu_count() or 1, workers),
        mp_context=multiprocessing.get_context("spawn"),
    ) as pool:
        futures = {
            name: [pool.submit(_run_batch, name, cohorts) for cohorts in ranges]
            for name, ranges in batches.items()
        }
        try:
            results = {
                name: np.concatenate([future.result() for future in submitted])
                for name, submitted in futures.items()
            }
        except BaseException:
            # Without this, a failure shows only after all the other batches have run.
            pool.shutdown(cancel_futures=True)
            raise
    for name, result in results.items():
        # The ranges are consecutive, so equal sizes mean that no cohort is missing.
        study = open_success_study(name)
        assert result.shape == (len(study.cohorts), len(study.param_configs))
    return results
