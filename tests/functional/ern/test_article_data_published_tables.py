"""Published success and failure rates against engine runs with the data of each article."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.application import run_study
from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import ExecutionOptions
from fbf.core.study import StudyConfiguration
from fbf.core.study.builder import load_yaml
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR

STUDIES = CANONICAL_DATA_DIR.parents[2] / "examples" / "studies"

type Values = Mapping[str, int | float | bool | str]


def _table(name: str) -> dict[str, Any]:
    path = FIXTURE_DATA_DIR / "article_published_tables.json"
    table: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["tables"][name]
    return table


def _failures[Key](
    study: str,
    key: Callable[[Values], Key],
    included: Callable[[date], bool] = lambda start: True,
) -> dict[Key, tuple[int, int]]:
    """Failures and cohorts of every cell of a study."""
    result = run_study(
        config=StudyConfiguration.from_yaml(load_yaml(STUDIES / study)),
        data_dir=str(CANONICAL_DATA_DIR),
        initial_wealth=Money(Decimal("1000000"), Currency.EUR),
        options=ExecutionOptions(summary_only=True),
    )
    counts: dict[Key, list[int]] = defaultdict(lambda: [0, 0])
    for unit, simulation in zip(
        result.plan.units, result.experiment_result.simulation_results, strict=True
    ):
        if included(unit.cohort.start_date):
            cell = counts[key(unit.parameter_config.values)]
            cell[0] += not simulation.statistics.success
            cell[1] += 1
    return {cell: (failed, total) for cell, (failed, total) in counts.items()}


def _number(value: object) -> float:
    return float(str(value))


@pytest.mark.ern_e2e
@pytest.mark.parametrize(
    ("study", "table"),
    [("ern_grid_2016.yaml", "part01_table01"), ("ern_part2_2016.yaml", "part02_table01")],
)
def test_success_tables_are_within_one_point(study: str, table: str) -> None:
    counts = _failures(
        study,
        lambda values: (
            round(100 * _number(values["final_value_target"])),
            round(100 * _number(values["equity_allocation"])),
            int(_number(values["horizon_years"])),
            round(100 * _number(values["withdrawal_rate"]), 2),
        ),
    )
    published = _table(table)
    checked = 0
    for (target, equity, years), shares in published["rows"]:
        for rate, share in zip(published["columns"], shares, strict=True):
            failed, total = counts[target, equity, years, rate]
            assert total == 1739
            difference = abs(round(100 * (total - failed) / total) - share)
            assert difference <= 1, (target, equity, years, rate)
            checked += 1
    assert checked == len(counts)


@pytest.mark.ern_e2e
def test_passive_glidepath_failure_rates_match_part20() -> None:
    """Cohorts of CAPE above 20, target 0.

    Active glidepaths are left out: the published ones follow another rule for the peak of
    the index (see improvement 027).
    """
    with (CANONICAL_DATA_DIR / "cape_shiller.csv").open(newline="") as handle:
        # A run starts the month before the first month of retirement, whose CAPE counts.
        high = {row["date"][:7] for row in csv.DictReader(handle) if float(row["value"]) > 20}

    def strategy(values: Values) -> str:
        start, end = (round(100 * _number(values[f"{side}_equity"])) for side in ("start", "end"))
        slope = f"{100 * _number(values['slope']):.2f}".rstrip("0")
        return f"{start}->{end}%, {slope}%, {str(values['mode'])[:4]}."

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
    differences = []
    for (name,), rates in published["rows"]:
        if not name.endswith("pass."):
            continue
        for column, rate in zip(published["columns"], rates, strict=True):
            horizon, withdrawal = column.split(" ")
            failed, total = counts[name, int(horizon[:-1]), float(withdrawal[:-1])]
            assert total == 416
            differences.append(abs(round(100 * failed / total, 1) - rate))
    assert len(differences) == 200
    assert max(differences) < 3.55
    assert sum(differences) / len(differences) < 0.2
