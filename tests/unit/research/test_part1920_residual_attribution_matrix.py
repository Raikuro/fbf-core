"""Contract tests for the frozen Part 19/20 residual baseline and comparison matrix."""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from fbf.core.research.part20_aggregation import (
    percentile_swrs,
    to_displayed_failure_percent,
    to_displayed_percent,
)
from fbf.core.research.part20_anchors import compare_anchor
from fbf.core.research.part20_audit_spec import load_part20_audit_spec
from fbf.core.research.part20_strategies import part20_strategy_universe
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.ern.part20_market_first_counterfactual import (
    CounterfactualSelector,
    load_selectors,
    resolve_anchor,
)
from tests.support.ern.part1920_cape_vintage import (
    build_canonical_context,
    prepare_canonical_dataset,
)
from tests.support.ern.verified_manifest import verified_manifest_path

MATRIX_PATH = FIXTURE_DATA_DIR / "part1920_residual_attribution_matrix.json"
SELECTORS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_anchors.yaml"
)
ARTIFACT_PATH = FIXTURE_DATA_DIR / "part20_market_first_counterfactual.json"
COHORTS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_cohorts.csv.gz"
)
CANONICAL_FIXTURE = FIXTURE_DATA_DIR.parent / "ern_part20_e2e_audit.yaml"
_SOURCE_TABLES = {"A": "Table 02", "B": "Table 03", "C": "Table 04", "D": "Table 06"}
_EXPECTED_RESIDUAL_IDS = [
    "A03",
    "B03",
    "C01",
    "C02",
    "C04",
    "C05",
    "C07",
    "C08",
    "C09",
    "C10",
    "C11",
    "C12",
    "C15",
    "C16",
    "C17",
    "C19",
    "C22",
    "C23",
    "C24",
    "D04",
]
_TESTED_STATUSES = {
    "partially_tested",
    "tested_not_causal",
    "tested_no_anchor_effect",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _matrix() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(MATRIX_PATH.read_text(encoding="utf-8")),
    )


def _cohort_rows() -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = {}
    with gzip.open(COHORTS_PATH, "rt", encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            grouped.setdefault(row["anchor_id"], []).append(row)
    return grouped


def _baseline_displayed(
    selector: CounterfactualSelector,
    rows: list[dict[str, str]],
) -> Decimal:
    if selector.metric == "failure_rate":
        failures = sum(1 for row in rows if row["baseline_success"] != "true")
        rate = Decimal(failures) / Decimal(len(rows))
        return to_displayed_failure_percent(rate)
    probability = (
        Decimal(0)
        if selector.metric == "failsafe"
        else Decimal(selector.metric[1:]) / Decimal(100)
    )
    rates = [Decimal(row["baseline_rate"]) for row in rows]
    return to_displayed_percent(percentile_swrs(rates)[probability])


def test_matrix_provenance_hashes() -> None:
    provenance = cast(dict[str, Any], _matrix()["provenance"])
    for key in (
        "canonical_audit_fixture",
        "selector_fixture",
        "counterfactual_artifact",
        "counterfactual_cohorts",
    ):
        entry = cast(dict[str, Any], provenance[key])
        path = Path(str(entry["path"]))
        assert path.is_file()
        assert _sha256(path) == entry["sha256"]

    dataset_files = cast(dict[str, str], provenance["dataset_files"])
    assert dataset_files
    for name, expected_hash in dataset_files.items():
        assert _sha256(CANONICAL_DATA_DIR / name) == expected_hash
    assert (
        _sha256(verified_manifest_path()) == provenance["manifest_sha256"]
    )


def test_corrected_46_anchor_baseline_and_exact_residual_set() -> None:
    matrix = _matrix()
    baseline = cast(dict[str, Any], matrix["baseline"])
    artifact = cast(
        dict[str, Any],
        json.loads(ARTIFACT_PATH.read_text(encoding="utf-8")),
    )
    summary = cast(dict[str, Any], artifact["summary"])

    assert baseline["total_anchors"] == 46
    assert summary["total_anchors"] == 46
    expected_counts = {
        "REPRODUCED": 23,
        "EXPLAINED DIFFERENCE": 3,
        "UNEXPLAINED DIFFERENCE": 20,
        "CAPABILITY GAP": 0,
    }
    assert baseline["classification_counts"] == expected_counts
    assert summary["baseline_counts"] == expected_counts

    selectors = load_selectors(SELECTORS_PATH)
    spec = load_part20_audit_spec(CANONICAL_FIXTURE)
    strategies = {strategy.id: strategy for strategy in part20_strategy_universe()}
    rows_by_anchor = _cohort_rows()
    assert len(selectors) == 46
    assert Counter(selector.experiment for selector in selectors) == {
        "A": 10,
        "B": 7,
        "C": 25,
        "D": 4,
    }

    classifications: Counter[str] = Counter()
    residual_ids: list[str] = []
    for selector in selectors:
        rows = rows_by_anchor[selector.id]
        assert len(rows) == 416
        canonical = resolve_anchor(selector, spec)
        displayed = _baseline_displayed(selector, rows)
        comparison = compare_anchor(
            canonical,
            displayed,
            strategies[selector.strategy],
            len(rows),
            "frozen_baseline_check",
        )
        kind = comparison.classification.kind
        classifications[kind] += 1
        if kind == "UNEXPLAINED DIFFERENCE":
            residual_ids.append(selector.id)

    assert classifications["CAPABILITY GAP"] == 0
    assert dict(classifications) == {
        key: count for key, count in expected_counts.items() if count
    }
    assert residual_ids == _EXPECTED_RESIDUAL_IDS
    assert baseline["residual_anchor_ids"] == _EXPECTED_RESIDUAL_IDS
    assert [
        cast(str, anchor["id"])
        for anchor in cast(list[dict[str, Any]], artifact["anchors"])
        if anchor["baseline_classification"] == "UNEXPLAINED DIFFERENCE"
    ] == _EXPECTED_RESIDUAL_IDS


def test_dataset_vintage_matches_canonical_context() -> None:
    baseline = cast(dict[str, Any], _matrix()["baseline"])
    vintages = cast(dict[str, dict[str, Any]], baseline["dataset_vintages"])
    vintage = vintages["canonical_ern_workbook_2026_06"]

    prepared = prepare_canonical_dataset()
    metadata = prepared.metadata
    assert metadata.historical_data_cutoff.isoformat() == vintage["historical_data_cutoff"]
    assert metadata.projection_start.isoformat() == vintage["projection_start"]
    projection = cast(dict[str, Any], vintage["projection_construction"])
    assert metadata.phase_months == projection["phase_months"]
    assert str(metadata.equity_annual) == projection["equity_annual_first_phase"]
    assert str(metadata.equity_annual_after) == projection["equity_annual_after"]
    assert str(metadata.bond_annual) == projection["bond_annual_first_phase"]
    assert str(metadata.bond_annual_after) == projection["bond_annual_after"]
    assert metadata.inflation_mode == projection["inflation_mode"]

    ctx = build_canonical_context()
    populations = ctx.populations
    cohort_population = cast(dict[str, Any], vintage["cohort_population"])
    assert str(ctx.expense_ratio) == vintage["expense_ratio"]
    assert len(populations.all_dates) == cohort_population["all"] == 1739
    assert (
        len(populations.cape_available_dates)
        == cohort_population["cape_available"]
        == 1739
    )
    assert len(populations.high_dates) == cohort_population["high"] == 416
    assert len(populations.low_dates) == cohort_population["low"] == 1323
    assert populations.excluded_no_cape == cohort_population["excluded_no_cape"] == 0


def test_residual_evidence_ledger_recomputes_from_frozen_inputs() -> None:
    baseline = cast(dict[str, Any], _matrix()["baseline"])
    residuals = cast(list[dict[str, Any]], baseline["residual_anchors"])
    vintages = cast(dict[str, dict[str, Any]], baseline["dataset_vintages"])
    artifact = cast(
        dict[str, Any],
        json.loads(ARTIFACT_PATH.read_text(encoding="utf-8")),
    )
    artifact_by_id = {
        cast(str, anchor["id"]): anchor
        for anchor in cast(list[dict[str, Any]], artifact["anchors"])
    }
    selectors = {selector.id: selector for selector in load_selectors(SELECTORS_PATH)}
    spec = load_part20_audit_spec(CANONICAL_FIXTURE)
    strategies = {strategy.id: strategy for strategy in part20_strategy_universe()}
    rows_by_anchor = _cohort_rows()

    assert [cast(str, entry["id"]) for entry in residuals] == _EXPECTED_RESIDUAL_IDS
    for entry in residuals:
        anchor_id = cast(str, entry["id"])
        selector = selectors[anchor_id]
        canonical = resolve_anchor(selector, spec)
        rows = rows_by_anchor[anchor_id]
        displayed = _baseline_displayed(selector, rows)
        if selector.metric == "failure_rate":
            failures = sum(1 for row in rows if row["baseline_success"] != "true")
            raw = Decimal(failures) / Decimal(len(rows)) * Decimal(100)
            raw_entry = cast(dict[str, Any], entry["observed_raw"])
            assert raw_entry["failures"] == failures
            assert raw_entry["raw_percent"] == str(raw.quantize(Decimal("0.000001")))
        else:
            probability = (
                Decimal(0)
                if selector.metric == "failsafe"
                else Decimal(selector.metric[1:]) / Decimal(100)
            )
            rates = [Decimal(row["baseline_rate"]) for row in rows]
            raw = percentile_swrs(rates)[probability] * Decimal(100)
            raw_entry = cast(dict[str, Any], entry["observed_raw"])
            assert raw_entry["failures"] is None
            assert raw_entry["raw_percent"] == str(raw.quantize(Decimal("0.000001")))

        assert entry["experiment"] == canonical.experiment
        assert entry["source_table"] == _SOURCE_TABLES[canonical.experiment]
        assert entry["strategy"] == canonical.strategy == selector.strategy
        assert entry["metric"] == canonical.metric == selector.metric
        assert entry["horizon_years"] == canonical.horizon_years
        assert entry["final_value_target"] == str(canonical.final_value_target)
        assert entry["withdrawal_rate"] == (
            None if canonical.withdrawal_rate is None else str(canonical.withdrawal_rate)
        )
        assert entry["cape_regime"] == canonical.cape_regime == "HIGH"
        assert entry["unit"] == canonical.unit == selector.unit
        assert entry["published"] == str(canonical.published)
        assert entry["observed_displayed"] == str(displayed)
        assert entry["observed_displayed"] == artifact_by_id[anchor_id]["baseline_displayed"]
        raw_entry = cast(dict[str, Any], entry["observed_raw"])
        assert raw_entry["cohort_count"] == len(rows) == 416

        signed_residual = displayed - canonical.published
        absolute_error = abs(signed_residual)
        relative_error = (
            absolute_error / canonical.published * Decimal(100)
        ).quantize(Decimal("0.1"))
        assert entry["signed_residual_display_units"] == str(signed_residual)
        assert entry["absolute_error_display_units"] == str(absolute_error)
        assert entry["relative_error_percent"] == str(relative_error)

        comparison = compare_anchor(
            canonical,
            displayed,
            strategies[selector.strategy],
            len(rows),
            "frozen_residual_check",
        )
        assert comparison.classification.kind == entry["classification"]
        assert entry["classification"] == "UNEXPLAINED DIFFERENCE"
        assert entry["attribution"] == "UNATTRIBUTED"
        assert entry["dataset_vintage"] in vintages


def test_comparison_matrix_distinguishes_tested_and_outstanding_factors() -> None:
    matrix = _matrix()
    comparison = cast(dict[str, Any], matrix["comparison_matrix"])
    legend = cast(dict[str, str], comparison["status_legend"])
    required_groups = cast(
        dict[str, list[str]],
        comparison["required_todo_factor_groups"],
    )
    factors = cast(list[dict[str, Any]], comparison["factors"])
    factor_by_id = {cast(str, factor["id"]): factor for factor in factors}

    assert len(factor_by_id) == len(factors)
    assert set(factor_by_id) == {
        "return_cpi_coverage",
        "return_cpi_construction_vintage",
        "projection_construction",
        "cohort_population_definitions",
        "cape_conditioning_threshold_vintage",
        "withdrawal_return_rebalancing_ordering",
        "expense_ratio_convention",
        "ath_definition",
        "aggregation_conventions",
        "historical_cutoff_effects",
    }
    assert set(required_groups) == {
        "return_cpi_coverage_and_projection_construction",
        "cohort_population_definitions",
        "cape_conditioning_threshold_vintage",
        "withdrawal_return_rebalancing_ordering",
        "expense_ratio_convention",
        "ath_definition",
        "aggregation_and_historical_cutoff_effects",
    }
    assigned_ids = [
        factor_id
        for ids in required_groups.values()
        for factor_id in ids
    ]
    assert len(assigned_ids) == len(set(assigned_ids))
    assert set(assigned_ids) == set(factor_by_id)

    for factor_id, factor in factor_by_id.items():
        status = cast(str, factor["status"])
        previously_tested = cast(bool, factor["previously_tested"])
        assert status in legend
        assert factor["todo_group"] in required_groups
        assert factor_id in required_groups[cast(str, factor["todo_group"])]
        assert isinstance(previously_tested, bool)
        if status in _TESTED_STATUSES:
            assert previously_tested is True
        elif status in {"untested", "resolved_by_primary_source"}:
            assert previously_tested is False
        assert isinstance(factor["prior_evidence"], list)
        assert isinstance(factor["outstanding"], list)
        assert factor["outstanding"]
        assert isinstance(factor["controlled_comparison"], str)
        assert factor["controlled_comparison"].strip()

    batch = cast(list[dict[str, Any]], comparison["next_investigation_batch"])
    assert [entry["order"] for entry in batch] == [1, 2, 3, 4, 5]
    for entry in batch:
        factor_ids = cast(list[str], entry["factor_ids"])
        assert factor_ids
        assert set(factor_ids) <= set(factor_by_id)
        assert cast(str, entry["goal"]).strip()
        assert cast(str, entry["evidence_to_record"]).strip()
