"""Integrity and reproducibility checks for the Part 19/20 comparison batch."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from fbf.core.research.part20_aggregation import unit_quantum
from fbf.core.research.part20_audit_spec import load_part20_audit_spec
from tests.support.ern import part1920_residual_batch as batch
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.ern.part20_market_first_counterfactual import (
    GrowthFactorCache,
    load_selectors,
)

BATCH_PATH = FIXTURE_DATA_DIR / "part1920_residual_attribution_batch.json"
MATRIX_PATH = FIXTURE_DATA_DIR / "part1920_residual_attribution_matrix.json"
SELECTORS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_anchors.yaml"
)
ARTIFACT_PATH = FIXTURE_DATA_DIR / "part20_market_first_counterfactual.json"
COHORTS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_cohorts.csv.gz"
)
CANONICAL_FIXTURE = FIXTURE_DATA_DIR.parent / "ern_part20_e2e_audit.yaml"
VINTAGE_PROVENANCE = FIXTURE_DATA_DIR / "cape_vintages" / "provenance.json"
_CLASSIFICATIONS = (
    "REPRODUCED",
    "EXPLAINED DIFFERENCE",
    "UNEXPLAINED DIFFERENCE",
    "CAPABILITY GAP",
)


def _batch() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(BATCH_PATH.read_text(encoding="utf-8")),
    )


def _matrix() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(MATRIX_PATH.read_text(encoding="utf-8")),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _assert_result_equals(
    actual: batch.VariantAnchorResult,
    expected: dict[str, Any],
) -> None:
    assert str(actual.displayed) == expected["displayed"]
    assert (
        str(actual.raw_percent.quantize(Decimal("0.000001")))
        == expected["raw_percent"]
    )
    assert str(actual.residual) == expected["residual"]
    assert str(actual.abs_residual) == expected["abs_residual"]
    assert actual.classification == expected["classification"]
    assert actual.cohort_count == expected["cohort_count"]
    assert actual.missing_outcomes == expected["missing_outcomes"]
    assert (
        None
        if actual.delta_vs_baseline is None
        else str(actual.delta_vs_baseline)
    ) == expected["delta_vs_baseline"]


def test_batch_provenance_and_frozen_baseline_integrity() -> None:
    payload = _batch()
    matrix = _matrix()
    provenance = cast(dict[str, Any], payload["provenance"])
    digest_paths = {
        "matrix_fixture_sha256": MATRIX_PATH,
        "selector_fixture_sha256": SELECTORS_PATH,
        "market_first_artifact_sha256": ARTIFACT_PATH,
        "market_first_cohorts_sha256": COHORTS_PATH,
        "canonical_audit_fixture_sha256": CANONICAL_FIXTURE,
        "cape_vintage_provenance_sha256": VINTAGE_PROVENANCE,
    }
    for key, path in digest_paths.items():
        assert _sha256(path) == provenance[key]
    dataset_files = cast(dict[str, str], provenance["dataset_files"])
    assert dataset_files
    for name, expected_hash in dataset_files.items():
        assert _sha256(CANONICAL_DATA_DIR / name) == expected_hash

    meta = cast(dict[str, Any], payload["meta"])
    assert meta["baseline_counts"] == batch.EXPECTED_BASELINE_COUNTS
    assert meta["residual_anchor_ids"] == list(batch.EXPECTED_RESIDUAL_IDS)
    matrix_baseline = cast(dict[str, Any], matrix["baseline"])
    assert matrix_baseline["classification_counts"] == meta["baseline_counts"]
    assert matrix_baseline["residual_anchor_ids"] == meta["residual_anchor_ids"]

    selectors = load_selectors(SELECTORS_PATH)
    spec_audit = load_part20_audit_spec(CANONICAL_FIXTURE)
    cohorts = batch.load_frozen_cohorts()
    baseline = batch.compute_baseline_results(selectors, spec_audit, cohorts)
    batch.validate_frozen_baseline(baseline)

    results = cast(
        dict[str, dict[str, dict[str, Any]]],
        payload["anchor_results"],
    )
    assert set(results["frozen_baseline"]) == {selector.id for selector in selectors}
    for anchor_id, result in baseline.items():
        _assert_result_equals(result, results["frozen_baseline"][anchor_id])
    residual_ledger = cast(list[dict[str, Any]], payload["residual_ledger"])
    assert [cast(str, entry["id"]) for entry in residual_ledger] == list(
        batch.EXPECTED_RESIDUAL_IDS
    )


def test_aggregate_controls_and_variant_consistency() -> None:
    payload = _batch()
    assumptions = cast(dict[str, Any], payload["assumptions"])
    variants = cast(dict[str, dict[str, Any]], assumptions["variants"])
    specs = {spec.id: spec for spec in batch.variant_specs()}
    assert set(variants) == set(specs)
    for variant_id, spec in specs.items():
        assert variants[variant_id]["family"] == spec.family
        assert variants[variant_id]["factor_id"] == spec.factor_id
        assert variants[variant_id]["source_supported"] is spec.source_supported

    results = cast(
        dict[str, dict[str, dict[str, Any]]],
        payload["anchor_results"],
    )
    controls = cast(dict[str, dict[str, Any]], payload["aggregate_controls"])
    assert set(results) == {"frozen_baseline", *specs}
    assert set(controls) == set(results)
    baseline = results["frozen_baseline"]
    residual_ids = list(batch.EXPECTED_RESIDUAL_IDS)
    other_ids = [anchor_id for anchor_id in baseline if anchor_id not in residual_ids]
    assert len(baseline) == 46
    assert len(residual_ids) == 20
    assert len(other_ids) == 26

    for variant_id, variant_results in results.items():
        assert set(variant_results) == set(baseline)
        counts = Counter(
            cast(str, result["classification"])
            for result in variant_results.values()
        )
        assert counts["CAPABILITY GAP"] == 0
        expected_counts = {
            kind: counts.get(kind, 0) for kind in _CLASSIFICATIONS
        }
        changed_ids = [
            anchor_id
            for anchor_id in baseline
            if variant_results[anchor_id]["displayed"]
            != baseline[anchor_id]["displayed"]
        ]
        assert all(
            cast(int, result["missing_outcomes"]) == 0
            for result in variant_results.values()
        )
        control = controls[variant_id]
        for subset_key, subset_ids in (
            ("all_46", list(baseline)),
            ("residual_20", residual_ids),
            ("other_26", other_ids),
        ):
            subset_control = cast(dict[str, Any], control[subset_key])
            assert subset_control["anchor_count"] == len(subset_ids)
            subset_counts = Counter(
                cast(str, variant_results[anchor_id]["classification"])
                for anchor_id in subset_ids
            )
            assert subset_control["classification_counts"] == {
                kind: subset_counts.get(kind, 0) for kind in _CLASSIFICATIONS
            }
            assert subset_control["changed_ids"] == [
                anchor_id
                for anchor_id in subset_ids
                if variant_results[anchor_id]["displayed"]
                != baseline[anchor_id]["displayed"]
            ]
            assert subset_control["changed_anchors"] == len(
                subset_control["changed_ids"]
            )
            assert subset_control["sum_abs_residual"] == str(
                sum(
                    (
                        Decimal(cast(str, variant_results[anchor_id]["abs_residual"]))
                        for anchor_id in subset_ids
                    ),
                    Decimal("0"),
                )
            )
        assert control["all_46"]["classification_counts"] == expected_counts
        assert control["all_46"]["changed_ids"] == changed_ids

    ledger = cast(list[dict[str, Any]], payload["residual_ledger"])
    for entry in ledger:
        anchor_id = cast(str, entry["id"])
        for variant_id, expected in cast(
            dict[str, dict[str, Any]], entry["variants"]
        ).items():
            assert results[variant_id][anchor_id] == expected
        baseline_entry = cast(dict[str, Any], entry["baseline"])
        assert baseline_entry == baseline[anchor_id]


def test_postprocess_variants_reproduce_from_frozen_cohorts() -> None:
    payload = _batch()
    selectors = load_selectors(SELECTORS_PATH)
    spec_audit = load_part20_audit_spec(CANONICAL_FIXTURE)
    cohorts = batch.load_frozen_cohorts()
    baseline = batch.compute_baseline_results(selectors, spec_audit, cohorts)
    baseline_displayed = {
        anchor_id: result.displayed for anchor_id, result in baseline.items()
    }
    expected_results = cast(
        dict[str, dict[str, dict[str, Any]]],
        payload["anchor_results"],
    )
    specs = batch.variant_specs()
    for spec in specs:
        if spec.cutoff is not None:
            continue
        recomputed = batch.compute_postprocess_variant(
            spec,
            selectors,
            spec_audit,
            baseline_displayed,
            cohorts,
        )
        assert set(recomputed) == set(expected_results[spec.id])
        for anchor_id, result in recomputed.items():
            _assert_result_equals(result, expected_results[spec.id][anchor_id])

    historical_complete = expected_results["population_historical_complete"]
    assert historical_complete["C02"]["cohort_count"] == 130
    assert historical_complete["C17"]["cohort_count"] == 203
    for anchor_id, baseline_entry in expected_results["frozen_baseline"].items():
        assert (
            expected_results["population_cape_observable_1881_plus"][anchor_id]
            ["displayed"]
            == baseline_entry["displayed"]
        )
        for identity_variant in (
            "aggregation_percentile_nearest_rank",
            "aggregation_display_half_up",
            "aggregation_drop_missing_outcomes",
            "aggregation_reverse_cohort_order",
        ):
            assert expected_results[identity_variant][anchor_id]["displayed"] == (
                baseline_entry["displayed"]
            )


def test_context_anchor_samples_reproduce() -> None:
    payload = _batch()
    selectors = {selector.id: selector for selector in load_selectors(SELECTORS_PATH)}
    spec_audit = load_part20_audit_spec(CANONICAL_FIXTURE)
    baseline = cast(dict[str, dict[str, Any]], payload["anchor_results"]["frozen_baseline"])
    baseline_displayed = {
        anchor_id: Decimal(cast(str, entry["displayed"]))
        for anchor_id, entry in baseline.items()
    }
    expected_results = cast(
        dict[str, dict[str, dict[str, Any]]],
        payload["anchor_results"],
    )
    specs = {spec.id: spec for spec in batch.variant_specs()}
    samples = {
        "cutoff_2017_07_canonical_cape": ("A03", "C02", "C11"),
        "cutoff_2017_07_cape_20170821": ("C02", "C08"),
        "projection_part3_2016_at_2017_cutoff": ("D04",),
    }
    for variant_id, anchor_ids in samples.items():
        spec = specs[variant_id]
        ctx, _prepared = batch.build_variant_context(spec)
        cache = GrowthFactorCache(ctx)
        for anchor_id in anchor_ids:
            recomputed = batch.evaluate_context_anchor(
                ctx=ctx,
                cache=cache,
                selector=selectors[anchor_id],
                spec_audit=spec_audit,
                variant_id=variant_id,
                baseline_displayed=baseline_displayed[anchor_id],
            )
            _assert_result_equals(
                recomputed,
                expected_results[variant_id][anchor_id],
            )


def test_context_membership_coverage_and_return_cpi_control() -> None:
    payload = _batch()
    contexts = cast(dict[str, dict[str, Any]], payload["variant_contexts"])
    assert contexts["cutoff_2017_07_canonical_cape"]["high_cohort_count"] == 416
    assert contexts["cutoff_2017_07_cape_20170821"]["high_cohort_count"] == 415
    assert (
        contexts["cutoff_2017_07_cape_20170821"]["high_cohorts"]
        == contexts["cutoff_2017_07_cape_20171013"]["high_cohorts"]
    )
    assert contexts["cutoff_2016_09_canonical_cape"]["high_cohort_count"] == 416
    assert (
        len(
            set(contexts["cutoff_2017_07_canonical_cape"]["high_cohorts"])
            ^ set(contexts["cutoff_2017_07_cape_20170821"]["high_cohorts"])
        )
        == 19
    )

    control = cast(dict[str, Any], payload["return_cpi_vintage_control"])
    assert control["status"] == "no_alternate_return_or_cpi_vintage_available"
    assert control["alternate_vintage_artifact"] is None
    assert control["available_vintages"] == [
        control["available_vintages"][0]
    ]
    canonical = cast(dict[str, Any], control["canonical_inputs"])
    for key, sidecar_name in (
        ("equity_returns", "spx_tr_real.provenance.json"),
        ("bond_returns", "bond_10y_tr_real.provenance.json"),
        ("cpi", "cpi.provenance.json"),
    ):
        recorded = cast(dict[str, Any], canonical[key])["provenance"]
        actual = cast(
            dict[str, Any],
            json.loads(
                (CANONICAL_DATA_DIR / sidecar_name).read_text(encoding="utf-8")
            ),
        )
        assert recorded == actual

    coverage_variants = cast(list[dict[str, Any]], control["coverage_variants_tested"])
    assert {entry["variant_id"] for entry in coverage_variants} == {
        "cutoff_2017_07_canonical_cape",
        "cutoff_2017_07_cape_20170821",
        "cutoff_2017_07_cape_20171013",
        "cutoff_2016_09_canonical_cape",
    }
    for entry in coverage_variants:
        cutoff = date.fromisoformat(cast(str, entry["cutoff"]))
        assert entry["coverage"] == batch.coverage_rows(CANONICAL_DATA_DIR, cutoff)
    cape_vintage_root = FIXTURE_DATA_DIR / "cape_vintages"
    assert not any(
        path.name in {"spx_tr_real.csv", "bond_10y_tr_real.csv", "cpi.csv"}
        for path in cape_vintage_root.rglob("*.csv")
    )


def test_residual_assessment_requires_source_supported_exact_match() -> None:
    payload = _batch()
    matrix = _matrix()
    variants = cast(dict[str, dict[str, Any]], payload["assumptions"]["variants"])
    ledger = cast(list[dict[str, Any]], payload["residual_ledger"])
    matrix_residuals = {
        cast(str, entry["id"]): entry
        for entry in cast(
            list[dict[str, Any]],
            cast(dict[str, Any], matrix["baseline"])["residual_anchors"],
        )
    }
    for entry in ledger:
        anchor_id = cast(str, entry["id"])
        matrix_entry = matrix_residuals[anchor_id]
        assert entry["published"] == matrix_entry["published"]
        assert entry["unit"] == matrix_entry["unit"]
        assert entry["baseline"]["displayed"] == matrix_entry["observed_displayed"]
        assert entry["baseline"]["residual"] == matrix_entry[
            "signed_residual_display_units"
        ]
        result_variants = cast(dict[str, dict[str, Any]], entry["variants"])
        quantum = unit_quantum(cast(str, entry["unit"]))
        baseline_abs = Decimal(cast(str, entry["baseline"]["abs_residual"]))
        source_supported = [
            spec.id
            for spec in batch.variant_specs()
            if spec.source_supported
            and variants[spec.id]["source_supported"] is True
        ]
        exact_supported = [
            variant_id
            for variant_id in source_supported
            if result_variants[variant_id]["classification"] == "REPRODUCED"
        ]
        partial_supported = [
            variant_id
            for variant_id in source_supported
            if variant_id not in exact_supported
            and Decimal(cast(str, result_variants[variant_id]["abs_residual"]))
            + quantum
            <= baseline_abs
        ]
        if exact_supported:
            expected_effect = "full_explanation"
            expected_attribution = (
                "DATA_VINTAGE_DIFFERENCE"
                if "cutoff_2017_07_canonical_cape" in exact_supported
                else "EXPLAINED_COMBINED_EFFECT"
            )
        elif partial_supported:
            expected_effect = "partial_explanation"
            expected_attribution = "UNATTRIBUTED"
        else:
            expected_effect = "no_meaningful_source_explanation"
            expected_attribution = "UNATTRIBUTED"
        assert entry["effect"] == expected_effect
        assert entry["proposed_attribution"] == expected_attribution
        assert entry["source_supported_full_variants"] == exact_supported
        assert entry["source_supported_partial_variants"] == partial_supported
        assert set(cast(dict[str, Any], entry["variant_assessments"])) == set(
            result_variants
        )
