"""ERN Parts 1, 2, and 3 validation on the shared success grid."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from fbf.core.application import OpenStudy, UnitOutcome, run_cohort_batch
from fbf.core.datasets.ern import load_cape_rows
from fbf.core.domain.policies.cape_regime import CapeRegime
from fbf.core.research.cohort_manifest import build_effective_manifest
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.ern.success_grid import (
    cells,
    open_success_study,
    run_success_studies,
)

COHORT_MONTHS = ((1871, 1), (1929, 8), (1965, 10), (2015, 11))


@pytest.fixture(scope="module")
def success_grids() -> dict[str, NDArray[np.bool_]]:
    """Run all four studies once in one process pool."""
    return run_success_studies(("grid", "part1", "part2", "part3"))


def _outcomes_by_month(study: OpenStudy) -> dict[tuple[int, int], tuple[UnitOutcome, ...]]:
    """Complete outcomes of the cohorts that start in each of ``COHORT_MONTHS``."""
    months = [(cohort.start_date.year, cohort.start_date.month) for cohort in study.cohorts]
    positions = {month: months.index(month) for month in COHORT_MONTHS}
    return {
        month: run_cohort_batch(study, range(index, index + 1)).outcomes
        for month, index in positions.items()
    }


@pytest.fixture(scope="module")
def grid_outcomes() -> dict[tuple[int, int], tuple[UnitOutcome, ...]]:
    return _outcomes_by_month(open_success_study("grid"))


def _published_table(name: str) -> dict[str, Any]:
    path = FIXTURE_DATA_DIR / "article_published_tables.json"
    table: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["tables"][name]
    return table


@pytest.mark.ern_e2e
@pytest.mark.parametrize(
    ("table", "checked"),
    [("part01_table01", 180), ("part02_table01", 450)],
)
def test_success_tables_are_within_one_point(
    success_grids: dict[str, NDArray[np.bool_]],
    table: str,
    checked: int,
) -> None:
    grid = open_success_study("grid")
    grid_cells = cells(grid)
    columns = {cell: index for index, cell in enumerate(grid_cells)}
    published = _published_table(table)
    received = 0
    for (target, equity, years), shares in published["rows"]:
        for rate, published_share in zip(published["columns"], shares, strict=True):
            rate_decimal = Decimal(str(rate)) / Decimal("100")
            target_decimal = Decimal(str(target)) / Decimal("100")
            equity_decimal = Decimal(str(equity)) / Decimal("100")
            cell = (
                equity_decimal,
                rate_decimal,
                int(years),
                target_decimal,
            )
            index = columns[cell]
            successes = int(np.count_nonzero(success_grids["grid"][:, index]))
            difference = abs(
                round(100 * successes / 1739) - int(published_share)
            )
            assert difference <= 1, (target, equity, years, rate)
            received += 1
    assert received == checked


@pytest.mark.ern_e2e
@pytest.mark.parametrize(
    ("rate", "target", "years", "group", "successes", "total", "published"),
    [
        (Decimal("0.04"), Decimal("0"), 30, "HIGH", 321, 358, Decimal("0.89")),
        (Decimal("0.04"), Decimal("0"), 60, "HIGH", 258, 358, Decimal("0.72")),
        (Decimal("0.04"), Decimal("0.5"), 60, "HIGH", 255, 358, Decimal("0.71")),
        (Decimal("0.035"), Decimal("0.5"), 60, "all", 1674, 1739, Decimal("0.96")),
        (Decimal("0.035"), Decimal("0.5"), 60, "HIGH", 318, 358, Decimal("0.88")),
        (Decimal("0.0325"), Decimal("0.5"), 60, "HIGH", 348, 358, Decimal("0.97")),
    ],
)
def test_part3_success_counts_and_published_anchors(
    success_grids: dict[str, NDArray[np.bool_]],
    rate: Decimal,
    target: Decimal,
    years: int,
    group: str,
    successes: int,
    total: int,
    published: Decimal,
) -> None:
    grid = open_success_study("grid")
    grid_cells = cells(grid)
    index = grid_cells.index((Decimal("1"), rate, years, target))
    grid_inputs = grid.inputs
    assert grid_inputs.metadata is not None
    manifest = build_effective_manifest(
        dataset=grid_inputs.dataset,
        metadata=grid_inputs.metadata,
        cape_rows=load_cape_rows(CANONICAL_DATA_DIR),
        cohort_start=date(1871, 2, 1),
        cohort_end=date(2015, 12, 1),
        fee=Decimal("0.0005"),
    )
    by_month = {
        int(entry.cohort_date[0:4]) * 12 + int(entry.cohort_date[5:7]): entry
        for entry in manifest.cohorts
    }
    assert len(by_month) == 1739
    cohort_indexes: list[int] = []
    for cohort_index, cohort in enumerate(grid.cohorts):
        retirement_month = (
            cohort.start_date.year * 12 + cohort.start_date.month + 1
        )
        entry = by_month.get(retirement_month)
        assert entry is not None
        if group == "all" or entry.cape_regime == CapeRegime.HIGH.name:
            cohort_indexes.append(cohort_index)
    assert len(cohort_indexes) == total
    received_successes = int(
        np.count_nonzero(success_grids["grid"][cohort_indexes, index])
    )
    assert received_successes == successes
    anchor = Decimal(received_successes) / Decimal(total)
    assert abs(anchor - published) <= Decimal("0.01")


@pytest.mark.ern_e2e
@pytest.mark.parametrize("name", ["part1", "part2", "part3"])
def test_grid_equals_separate_study(
    success_grids: dict[str, NDArray[np.bool_]],
    name: str,
) -> None:
    grid = open_success_study("grid")
    separate = open_success_study(name)
    assert tuple(cohort.start_date for cohort in grid.cohorts) == tuple(
        cohort.start_date for cohort in separate.cohorts
    )
    expected_counts = {"part1": 180, "part2": 450, "part3": 168}
    assert len(cells(separate)) == expected_counts[name]
    grid_cells = cells(grid)
    columns = [grid_cells.index(cell) for cell in cells(separate)]
    assert np.array_equal(
        success_grids["grid"][:, columns],
        success_grids[name],
    )


@pytest.mark.parametrize("name", ["part1", "part2", "part3"])
def test_common_unit_outcomes_equal(
    grid_outcomes: dict[tuple[int, int], tuple[UnitOutcome, ...]],
    name: str,
) -> None:
    """Every value of a simulation is equal, and not only its success."""
    separate = open_success_study(name)
    grid_cells = cells(open_success_study("grid"))
    columns = [grid_cells.index(cell) for cell in cells(separate)]
    successes = set()
    for month, outcomes in _outcomes_by_month(separate).items():
        for column, outcome in zip(columns, outcomes, strict=True):
            shared = grid_outcomes[month][column]
            assert replace(shared, configuration_index=0) == replace(
                outcome, configuration_index=0
            )
            successes.add(outcome.success)
    assert successes == {True, False}
