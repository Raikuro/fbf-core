"""Published failure rates against engine runs with the data of each article."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import ExecutionOptions, execute_study_plan
from fbf.core.study import StudyConfiguration
from fbf.core.study.builder import build_study_plan
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml
from tools.ern import compare_published_tables as comparison

STUDIES = CANONICAL_DATA_DIR.parents[2] / "examples" / "studies"

MODES = {"passive": "pass.", "active": "actv."}

type Values = Mapping[str, int | float | bool | str]


def _table(name: str) -> dict[str, Any]:
    path = FIXTURE_DATA_DIR / "article_published_tables.json"
    table: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["tables"][name]
    return table


def _failures[Key](
    study: str,
    key: Callable[[Values], Key],
    included: Callable[[date], bool],
) -> dict[Key, tuple[int, int]]:
    """Failures and cohorts of every cell of a study."""
    built = build_study_plan(
        StudyConfiguration.from_mapping(load_yaml(STUDIES / study)),
        str(CANONICAL_DATA_DIR),
        Money(Decimal(1000000), Currency.EUR),
        cohort_filter=lambda cohort: included(cohort.start_date),
        files=article_files(),
    )
    execution = execute_study_plan(built, ExecutionOptions(summary_only=True))
    counts: dict[Key, list[int]] = defaultdict(lambda: [0, 0])
    for unit, result in zip(built.plan.units, execution.results, strict=True):
        assert result.statistics is not None
        cell = counts[key(unit.parameter_config.values)]
        cell[0] += not result.statistics.success
        cell[1] += 1
    return {cell: (failed, total) for cell, (failed, total) in counts.items()}


def _number(value: object) -> float:
    return float(str(value))


@pytest.mark.ern_e2e
def test_glidepath_failure_rates_match_part20_and_the_independent_calculation() -> None:
    """Cohorts of CAPE above 20, target 0; compare all glidepaths independently."""
    with (CANONICAL_DATA_DIR / "cape_shiller.csv").open(newline="") as handle:
        # A run starts the month before the first month of retirement, whose CAPE counts.
        high = {row["date"][:7] for row in csv.DictReader(handle) if float(row["value"]) > 20}

    def strategy(values: Values) -> str:
        start, end = (round(100 * _number(values[f"{side}_equity"])) for side in ("start", "end"))
        slope = f"{100 * _number(values['slope']):.2f}".rstrip("0")
        return f"{start}->{end}%, {slope}%, {MODES[str(values['mode'])]}"

    counts = _failures(
        "ern_part20_2017.yaml",
        lambda values: (
            strategy(values),
            int(_number(values["horizon_years"])),
            round(100 * _number(values["withdrawal_rate"]), 2),
        ),
        lambda start: start.isoformat()[:7] in high,
    )
    published = _table("part20_table04")
    glidepaths = comparison.Glidepaths.load(
        comparison.Market.of_article(comparison.PART19), comparison.PART19, nominal_peak=True
    )
    in_group = np.array(
        [
            comparison.month_label(comparison.month_index(cohort) - 1) in high
            for cohort in comparison.COHORTS
        ]
    )
    differences = []
    checked = 0
    for (name,), shares in published["rows"]:
        if name.endswith("fixed"):
            continue
        # The study writes the slope of 40 points in 30 years as 0.00111, which decides one cohort.
        rates_of_cohorts = glidepaths.rates(name.replace(" 0.11%", " 0.111%"))
        for column, rate in zip(published["columns"], shares, strict=True):
            horizon, withdrawal = column.split(" ")
            failed, total = counts[name, int(horizon[:-1]), float(withdrawal[:-1])]
            assert total == 416
            limit = float(withdrawal[:-1]) - 1e-10
            expected = rates_of_cohorts(int(horizon[:-1]), 0)[in_group] < limit
            assert failed == int(np.sum(expected)), (name, column)
            checked += 1
            if name.endswith("pass."):
                differences.append(abs(round(100 * failed / total, 1) - rate))
    assert checked == len(counts) == 320
    assert len(differences) == 200
    assert max(differences) < 3.55
    assert sum(differences) / len(differences) < 0.2
