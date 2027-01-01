"""Studies that run an article with the data of its time."""

from __future__ import annotations

import csv
import shutil
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core.datasets.ern import ProjectionConfig, prepare_ern_dataset
from fbf.core.study import StudyConfiguration
from fbf.core.study.builder import load_study_inputs
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml
from tools.ern import compare_published_tables as comparison

STUDIES = Path("examples/studies")
DATA_DIR = Path("data/inputs/ern")


@dataclass(frozen=True)
class ArticleStudy:
    path: Path
    current: str
    data: comparison.Projection
    changes: dict[str, Any] = field(default_factory=dict)


ARTICLE_STUDIES = (
    ArticleStudy(STUDIES / "ern_grid_2016.yaml", "ern_grid.yaml", comparison.PART1),
    ArticleStudy(STUDIES / "ern_part2_2016.yaml", "ern_part2.yaml", comparison.PART1),
    ArticleStudy(STUDIES / "ern_part3_2016.yaml", "ern_part3_replication.yaml", comparison.PART1),
    ArticleStudy(STUDIES / "ern_part19_2017.yaml", "ern_part19.yaml", comparison.PART19),
    ArticleStudy(STUDIES / "ern_part20_2017.yaml", "ern_part20.yaml", comparison.PART19),
    ArticleStudy(
        STUDIES / "ern_part20_failure_rates_2017.yaml",
        "ern_part20_failure_rates.yaml",
        comparison.PART19,
    ),
    ArticleStudy(
        STUDIES / "ern_part20_final_targets_2017.yaml",
        "ern_part20_final_targets.yaml",
        comparison.PART19,
    ),
    ArticleStudy(
        STUDIES / "ern_part42_2020.yaml",
        "ern_part42.yaml",
        comparison.PART42,
        {
            "cohorts": {
                "start_date": "1871-01-01",
                "end_date": "2015-11-01",
                "horizon_years": [30],
            }
        },
    ),
)


def _projection(study: ArticleStudy) -> ProjectionConfig:
    projection = StudyConfiguration.from_mapping(load_yaml(study.path)).projection_config
    assert projection is not None
    return projection


@pytest.mark.parametrize("study", ARTICLE_STUDIES, ids=lambda study: study.path.stem)
def test_article_study_only_changes_the_data(study: ArticleStudy) -> None:
    current = load_yaml(STUDIES / study.current)
    article = load_yaml(study.path)
    for document in (current, article):
        document.pop("metadata")
    article.pop("dataset")
    assert "dataset" not in current
    assert article == current | study.changes


@pytest.mark.parametrize("study", ARTICLE_STUDIES, ids=lambda study: study.path.stem)
def test_current_and_article_studies_charge_the_fee_of_the_articles(
    study: ArticleStudy,
) -> None:
    for path in (STUDIES / study.current, study.path):
        config = StudyConfiguration.from_mapping(load_yaml(path))
        assert config.expense_ratio == Decimal("0.0005"), path


@pytest.mark.parametrize("study", ARTICLE_STUDIES, ids=lambda study: study.path.stem)
def test_article_study_and_independent_calculation_use_the_same_data(
    study: ArticleStudy,
) -> None:
    projection = _projection(study)
    assert projection.historical_data_cutoff == date.fromisoformat(f"{study.data.cutoff}-01")
    assert projection.phase_months == 120
    assert (projection.equity_annual, projection.equity_annual_after) == tuple(
        Decimal(str(rate)) for rate in study.data.equity
    )
    assert (projection.bond_annual, projection.bond_annual_after) == tuple(
        Decimal(str(rate)) for rate in study.data.bond
    )


@pytest.mark.parametrize("study", ARTICLE_STUDIES, ids=lambda study: study.path.stem)
def test_article_study_does_not_depend_on_the_current_data(
    study: ArticleStudy, tmp_path: Path
) -> None:
    altered = tmp_path / "data"
    shutil.copytree(DATA_DIR, altered)
    for name in ("spx_tr_real.csv", "bond_10y_tr_real.csv", "cpi.csv"):
        path = altered / name
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        for row in rows:
            row["value"] = str(Decimal(row["value"]) / 2 + 1)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    config = StudyConfiguration.from_mapping(load_yaml(study.path))
    original = load_study_inputs(config, str(DATA_DIR), files=article_files())
    changed = load_study_inputs(config, str(altered), files=article_files())
    assert original.metadata is not None
    assert original.metadata.historical_data_cutoff.isoformat() == f"{study.data.cutoff}-01"
    # A plain comparison: on failure, pytest would print both datasets.
    same = changed.dataset.snapshots == original.dataset.snapshots
    assert same, "the current data changes the dataset of the article"


def test_part3_projection_changes_phase_when_the_article_says() -> None:
    projection = _projection(
        next(study for study in ARTICLE_STUDIES if study.path.stem == "ern_part3_2016")
    )
    prepared = prepare_ern_dataset(
        DATA_DIR, config=projection, required_through=date(2075, 12, 1)
    )
    snapshots = {snapshot.date: snapshot for snapshot in prepared.dataset}

    def ratio(later: date, earlier: date, asset_id: str) -> float:
        levels = [
            next(
                value
                for asset, value in snapshots[when].index_levels.items()
                if asset.id == asset_id
            )
            for when in (later, earlier)
        ]
        return float(levels[0] / levels[1])

    assert ratio(date(2026, 9, 1), date(2026, 8, 1), "bond") == pytest.approx(1.0)
    assert ratio(date(2026, 10, 1), date(2026, 9, 1), "bond") == pytest.approx(
        1.026 ** (1 / 12), rel=1e-12
    )
    for later, earlier in (
        (date(2016, 10, 1), date(2016, 9, 1)),
        (date(2026, 9, 1), date(2026, 8, 1)),
        (date(2026, 10, 1), date(2026, 9, 1)),
    ):
        assert ratio(later, earlier, "equity") == pytest.approx(
            1.066 ** (1 / 12), rel=1e-12
        )
