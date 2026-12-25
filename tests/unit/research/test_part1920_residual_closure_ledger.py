"""Closure-ledger integrity and regression tests for Part 19/20 residuals."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from tests.support.ern import part1920_residual_closure as closure
from tests.support.ern.constants import FIXTURE_DATA_DIR
from tests.support.ern.part1920_cape_vintage import PROVENANCE_PATH

LEDGER_PATH = (
    FIXTURE_DATA_DIR / "part1920_residual_closure_ledger.json"
)


def _payload() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(LEDGER_PATH.read_text(encoding="utf-8")),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _by_id(
    entries: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return {cast(str, entry["anchor_id"]): entry for entry in entries}


def test_closure_fixture_integrity_and_source_review() -> None:
    payload = _payload()
    assert payload["schema_version"] == closure.CLOSURE_SCHEMA_VERSION
    provenance = cast(dict[str, Any], payload["provenance"])
    dependency_paths = {
        "validation_fixture_sha256": closure.VALIDATION_PATH,
        "batch_fixture_sha256": closure.BATCH_PATH,
        "cape_vintage_provenance_sha256": PROVENANCE_PATH,
        "selectors_sha256": closure.SELECTORS_PATH,
        "canonical_audit_fixture_sha256": closure.CANONICAL_FIXTURE,
        "cohorts_fixture_sha256": closure.COHORTS_PATH,
    }
    for key, path in dependency_paths.items():
        assert provenance[key] == _sha256(path)
    assert closure.VALIDATION_PATH.is_file()

    review = cast(dict[str, Any], payload["primary_source_review"])
    sources = cast(dict[str, dict[str, Any]], review["sources"])
    assert sources["part_1"]["published"] == "2016-12-07"
    assert sources["part_19"]["published"] == "2017-09-13"
    assert sources["part_20"]["published"] == "2017-09-20"
    part_1_quotes = cast(dict[str, str], sources["part_1"]["quotes"])
    assert "February 1, 1871" in part_1_quotes["cohort_count"]
    assert "December 1, 2016" in part_1_quotes["cohort_count"]
    assert "6.6% real" in part_1_quotes["projection"]
    assert "2.6%" in part_1_quotes["projection"]
    assert "0.05%" in part_1_quotes["fee"]
    part_19_author = cast(dict[str, str], sources["part_19"]["author_comment"])
    assert part_19_author["date"] == "2024-10-13"
    assert "Matlab" in part_19_author["quote"]
    assert "not share the code" in part_19_author["quote"]
    part_19_quotes = cast(dict[str, str], sources["part_19"]["quotes"])
    assert "January 1871 to July 2017" in part_19_quotes["data_window"]
    assert "December 2015" in part_19_quotes["retirement_window"]
    assert "conservative return forecasts" in part_19_quotes[
        "retirement_window"
    ]
    assert "minimum historical safe withdrawal rate" in part_19_quotes[
        "failsafe"
    ]
    assert "1st percentile, 5th, 10th and 25th" in part_19_quotes["failsafe"]
    assert "failed 1% of the time" in part_19_quotes["percentile_example"]
    part_20_quotes = cast(dict[str, str], sources["part_20"]["quotes"])
    assert "high CAPE (>20) and low CAPE (<=20)" in part_20_quotes[
        "cape_split"
    ]
    assert "take the midpoints" in part_20_quotes["midpoint_guidance"]

    findings = cast(dict[str, dict[str, Any]], review["findings"])
    population = findings["cohort_population"]
    assert "1740 calendar months" in cast(str, population["reconciliation"])
    assert "1739 cohorts" in cast(str, population["reconciliation"])
    assert "exact HIGH-CAPE count" in cast(str, population["limits"])
    percentile = findings["percentile_failsafe_calculation"]
    assert "minimum historical safe withdrawal rate" in cast(
        str, percentile["failsafe_definition"]
    )
    assert "order-statistic" in cast(str, percentile["percentile_definition"])
    assert "tie-breaking" in cast(str, percentile["limits"])
    implementation = findings["author_implementation"]
    assert "Matlab" in cast(str, implementation["statement"])
    assert "code is unavailable" in cast(str, implementation["limit"])
    projection = findings["forward_projection"]
    assert "conservative return forecasts" in cast(
        str, projection["article_statement"]
    )
    assert "September 2016" in cast(
        str, projection["related_earlier_statement"]
    )
    assert "not published" in cast(str, projection["limits"])
    cape = findings["cape_conditioning"]
    assert "does not establish prior-month versus same-month" in cast(
        str, cape["lag_limit"]
    )
    diagnostic = cast(dict[str, Any], cape["same_month_diagnostic"])
    assert diagnostic["prior_month_high_counts"] == {
        "canonical": 416,
        "recovered": 415,
    }
    assert diagnostic["same_month_high_counts"] == {
        "canonical": 417,
        "recovered": 416,
    }
    assert diagnostic["cutoff_recovered_displayed_results"] == {
        "A03": "3.47",
        "C02": "26.2",
        "C08": "11.5",
        "C11": "0.7",
        "C12": "13.9",
        "C15": "27.4",
    }
    assert "not proposed replacement anchors" in cast(
        str, diagnostic["interpretation"]
    )
    assert len(cast(list[str], review["unavailable_primary_material"])) == 5

    independent = cast(dict[str, Any], payload["independent_review"])
    assert independent["matched_anchor_count"] == 20
    assert independent["matched_state_count"] == 60
    assert independent["raw_precision"] == "0.000001"
    assert independent["all_states_matched"] is True
    assert independent["mismatch_count"] == 0
    assert independent["temporary_script_committed"] is False
    assert independent["same_month_cape_diagnostic"] == diagnostic
    assert "arithmetic reproducibility only" in cast(
        str, independent["conclusion"]
    )


def test_all_twenty_anchors_have_complete_closure_classification() -> None:
    payload = _payload()
    ledger = cast(list[dict[str, Any]], payload["anchor_closure_ledger"])
    assert [entry["anchor_id"] for entry in ledger] == list(
        closure.RESIDUAL_ANCHORS
    )
    assert len(ledger) == 20
    by_id = _by_id(ledger)
    downgraded = set(closure.DOWNGRADED_ANCHORS)
    partial = set(closure.PARTIAL_ANCHORS)
    nonresponsive = set(closure.NONRESPONSIVE_ANCHORS)
    assert downgraded | partial | nonresponsive == set(by_id)
    for entry in ledger:
        category = cast(str, entry["proposed_category"])
        assert category == "UNATTRIBUTED"
        assert category in closure.ALLOWED_CATEGORIES
        assert entry["closure_disposition"] == (
            "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION"
        )
        assert entry["proposal_status"] == "ACCEPTED_UNRESOLVED_LIMITATION"
        assert entry["requires_user_acceptance"] is False
        assert entry["state"]["published"] == str(entry["state"]["published"])
        assert entry["rationale"]
        assert entry["unresolved_limitations"]
        assert entry["component_summary"]["remaining_raw_residual_pp"]
        anchor_id = cast(str, entry["anchor_id"])
        if anchor_id in downgraded:
            assert entry["group"] == "downgraded"
            assert entry["mechanism"] == (
                "unresolved_cape_lag_and_projection_conditioning"
            )
            prior = cast(
                dict[str, Any], entry["prior_full_attribution_proposal"]
            )
            assert prior["status"] == "DOWNGRADED_TO_UNATTRIBUTED"
            assert prior["proposed_category"] in {
                "EXPLAINED_COMBINED_EFFECT",
                "DATA_VINTAGE_DIFFERENCE",
            }
            assert "Matlab" not in cast(str, entry["rationale"])
        elif anchor_id in partial:
            assert entry["group"] == "partial"
        else:
            assert entry["group"] == "nonresponsive"

    summary = cast(dict[str, Any], payload["closure_summary"])
    assert summary == {
        "residual_anchor_count": 20,
        "full_attribution_count": 0,
        "accepted_unresolved_limitation_count": 20,
        "category_counts": {
            "DATA_VINTAGE_DIFFERENCE": 0,
            "METHODOLOGY_DIFFERENCE": 0,
            "IMPLEMENTATION_DEFECT": 0,
            "EXPLAINED_COMBINED_EFFECT": 0,
            "UNATTRIBUTED": 20,
        },
        "mechanism_counts": {
            "no_source_supported_response": 5,
            "partial_historical_cutoff_only": 9,
            "unresolved_cape_lag_and_projection_conditioning": 6,
        },
        "accepted_closure": True,
        "user_acceptance_recorded": True,
        "pending_user_acceptance": False,
        "todo_item_removed": True,
        "canonical_acceptance_status_unchanged": True,
    }
    prior_categories = {
        anchor_id: cast(
            dict[str, Any],
            by_id[anchor_id]["prior_full_attribution_proposal"],
        )["proposed_category"]
        for anchor_id in downgraded
    }
    assert prior_categories == {
        "C02": "EXPLAINED_COMBINED_EFFECT",
        "C08": "EXPLAINED_COMBINED_EFFECT",
        "C11": "DATA_VINTAGE_DIFFERENCE",
        "C12": "EXPLAINED_COMBINED_EFFECT",
        "C15": "EXPLAINED_COMBINED_EFFECT",
        "C23": "DATA_VINTAGE_DIFFERENCE",
    }


def test_downgraded_anchors_preserve_conditional_evidence_and_limits() -> None:
    payload = _payload()
    by_id = _by_id(
        cast(list[dict[str, Any]], payload["anchor_closure_ledger"])
    )
    audit_index = cast(
        dict[str, dict[str, Any]],
        payload["mechanism_classification_audit"],
    )
    assert set(audit_index) == {"C11", "C23"}
    assert audit_index["C11"]["mechanism_scope"] == (
        "historical_data_cutoff_coverage_diagnostic_only"
    )
    assert audit_index["C23"]["mechanism_scope"] == (
        "historical_data_cutoff_coverage_diagnostic_only"
    )
    for anchor_id in ("C11", "C23"):
        entry = by_id[anchor_id]
        assert entry["proposed_category"] == "UNATTRIBUTED"
        assert entry["mechanism"] == (
            "unresolved_cape_lag_and_projection_conditioning"
        )
        prior = cast(dict[str, Any], entry["prior_full_attribution_proposal"])
        assert prior["proposed_category"] == "DATA_VINTAGE_DIFFERENCE"
        assert prior["conditional_components"] == ["historical_data_cutoff"]
        assert entry["cutoff_only_display_exact"] is True
        assert entry["cape_membership_required_for_display"] is False
        assert entry["removed_failed_cohort_count"] == 0
        assert entry["added_failed_cohort_count"] == 0
        audit = cast(dict[str, Any], entry["mechanism_audit"])
        assert audit["closure_disposition"] == "UNATTRIBUTED"
        assert audit["causal_attribution_established"] is False
        assert audit["mechanism_scope"] == (
            "historical_data_cutoff_coverage_diagnostic_only"
        )
        assert audit["not_a_cape_vintage_attribution"] is True
        findings = cast(dict[str, Any], audit["findings"])
        assert findings["cutoff_with_canonical_cape_reproduces_displayed_value"]
        assert findings["historical_cape_vintage_required_for_display"] is False
        assert findings["historical_cape_vintage_changes_raw_value"] is True
        assert (
            findings["population_or_denominator_change_required_for_display"]
            is False
        )
        assert findings["cape_membership_failed_cohort_changes"] == 0
        assert (
            findings["methodology_convention_change_required_for_isolated_effect"]
            is False
        )
        assert findings["numeric_forward_projection_proven_from_article"] is False
        assert findings["projection_dependency_observed"] is True
        variants = cast(dict[str, dict[str, Any]], audit["variants"])
        assert variants["frozen_baseline"]["displayed"] != entry["state"][
            "published"
        ]
        assert variants["cutoff_2017_07_canonical_cape"]["displayed"] == entry[
            "state"
        ]["published"]
        assert variants["cutoff_2017_07_cape_20170821"]["displayed"] == entry[
            "state"
        ]["published"]
        assert (
            variants["projection_part3_2016_at_2017_cutoff"]["displayed"]
            == variants["frozen_baseline"]["displayed"]
        )
        projection = cast(dict[str, Any], entry["projection_dependency"])
        assert projection["part3_2016_projection_at_2017_cutoff"][
            "classification"
        ] == "UNEXPLAINED DIFFERENCE"
        interpretation = cast(str, projection["interpretation"])
        assert "does not establish a causal attribution" in interpretation
    assert "same-month CAPE diagnostic also gives 0.7" in cast(
        str, by_id["C11"]["rationale"]
    )
    assert "restores the baseline 3.8" in cast(
        str, by_id["C23"]["rationale"]
    )

    expected_same_month = {
        "C02": "26.2",
        "C08": "11.5",
        "C12": "13.9",
        "C15": "27.4",
    }
    for anchor_id in ("C02", "C08", "C12", "C15"):
        entry = by_id[anchor_id]
        assert entry["proposed_category"] == "UNATTRIBUTED"
        assert entry["cutoff_only_display_exact"] is False
        assert entry["cape_membership_required_for_display"] is True
        prior = cast(dict[str, Any], entry["prior_full_attribution_proposal"])
        assert prior["proposed_category"] == "EXPLAINED_COMBINED_EFFECT"
        assert prior["conditional_components"] == [
            "historical_data_cutoff",
            "cape_vintage_membership",
        ]
        assert expected_same_month[anchor_id] in cast(
            str, entry["rationale"]
        )
        assert "downgraded to UNATTRIBUTED" in cast(
            str, entry["rationale"]
        )
        decomposition = cast(dict[str, Any], entry["component_summary"])
        cutoff = Decimal(
            cast(str, decomposition["cutoff_contribution_pp"])
        )
        membership = Decimal(
            cast(str, decomposition["membership_net_contribution_pp"])
        )
        total = Decimal(cast(str, decomposition["total_effect_pp"]))
        assert abs(cutoff + membership - total) <= Decimal("0.000002")
    c02 = by_id["C02"]
    assert c02["removed_failed_cohort_count"] == 1
    assert c02["added_failed_cohort_count"] == 0
    assert c02["component_summary"]["cutoff_success_to_fail_count"] == 23
    c08 = by_id["C08"]
    assert c08["removed_failed_cohort_count"] == 0
    assert c08["added_failed_cohort_count"] == 0
    assert c08["component_summary"]["failure_counts"]["recovered_cape_cutoff"] == 48
    c12 = by_id["C12"]
    assert c12["removed_failed_cohort_count"] == 0
    assert c12["added_failed_cohort_count"] == 0
    assert c12["component_summary"]["failure_counts"]["recovered_cape_cutoff"] == 58
    c15 = by_id["C15"]
    assert c15["removed_failed_cohort_count"] == 2
    assert c15["added_failed_cohort_count"] == 1
    assert c15["component_summary"]["failure_counts"] == {
        "baseline": 111,
        "canonical_cutoff": 113,
        "recovered_cape_cutoff": 112,
    }


def test_partial_anchors_document_incomplete_cutoff_reduction() -> None:
    payload = _payload()
    by_id = _by_id(
        cast(list[dict[str, Any]], payload["anchor_closure_ledger"])
    )
    for anchor_id in closure.PARTIAL_ANCHORS:
        entry = by_id[anchor_id]
        assert entry["group"] == "partial"
        assert entry["mechanism"] == "partial_historical_cutoff_only"
        assert entry["source_supported_partial_components"] == [
            "historical_data_cutoff"
        ]
        assert entry["remaining_residual_status"] == (
            "unexplained_after_source_supported_partial_effect"
        )
        components = cast(dict[str, Any], entry["component_summary"])
        assert abs(Decimal(cast(str, components["remaining_raw_residual_pp"]))) > 0
    c16 = cast(dict[str, Any], by_id["C16"]["component_summary"])
    assert c16["cutoff_fail_to_success_count"] == 10
    assert c16["cutoff_success_to_fail_count"] == 5
    assert c16["cutoff_contribution_pp"] == "-1.201923"
    assert c16["removed_failed_count"] == 4
    assert c16["added_failed_count"] == 3
    assert c16["remaining_raw_residual_pp"] == "1.234940"
    a03 = cast(dict[str, Any], by_id["A03"]["component_summary"])
    assert a03["cutoff_contribution_pp"] == "-0.042725"
    assert a03["worst_cohort_by_variant"] == {
        "baseline": "1966-03-01",
        "canonical_cutoff": "1968-11-01",
        "recovered_cape_cutoff": "1968-11-01",
    }


def test_nonresponsive_anchors_document_specific_limits() -> None:
    payload = _payload()
    by_id = _by_id(
        cast(list[dict[str, Any]], payload["anchor_closure_ledger"])
    )
    for anchor_id in closure.NONRESPONSIVE_ANCHORS:
        entry = by_id[anchor_id]
        assert entry["group"] == "nonresponsive"
        assert entry["mechanism"] == "no_source_supported_response"
        assert abs(Decimal(cast(str, entry["baseline_residual_quanta"]))) >= 2
        assert entry["threshold_and_membership_sensitivity"]
    for anchor_id, implied, observed in (
        ("C17", 24, 23),
        ("C19", 23, 22),
        ("C22", 7, 8),
    ):
        entry = by_id[anchor_id]
        sensitivity = cast(dict[str, Any], entry["denominator_sensitivity"])
        assert sensitivity["published_denominator_416_implied_count"] == implied
        assert sensitivity["published_denominator_415_implied_count"] == implied
        counts = cast(dict[str, int], sensitivity["observed_failure_counts"])
        assert counts == {
            "baseline": observed,
            "canonical_cutoff": observed,
            "recovered_cape_cutoff": observed,
        }
        components = cast(dict[str, Any], entry["component_summary"])
        assert components["cutoff_contribution_pp"] == "0.000000"
        assert components["removed_failed_count"] == 0
        assert components["added_failed_count"] == 0

    b03 = by_id["B03"]
    b03_components = cast(dict[str, Any], b03["component_summary"])
    assert b03_components["cutoff_contribution_pp"] == "0.000000"
    assert b03_components["worst_cohort_by_variant"] == {
        "baseline": "1965-11-01",
        "canonical_cutoff": "1965-11-01",
        "recovered_cape_cutoff": "1965-11-01",
    }
    d04 = by_id["D04"]
    d04_components = cast(dict[str, Any], d04["component_summary"])
    assert d04_components["cutoff_contribution_pp"] == "-0.073486"
    assert d04_components["worst_cohort_by_variant"] == {
        "baseline": "1965-05-01",
        "canonical_cutoff": "1965-11-01",
        "recovered_cape_cutoff": "1965-11-01",
    }
    assert d04_components["remaining_raw_residual_pp"] == "-0.037998"


def test_todo_acceptance_criteria_are_complete_and_removed() -> None:
    payload = _payload()
    assert payload["acceptance_date"] == "2026-12-24"
    review = cast(dict[str, Any], payload["todo_acceptance_review"])
    assert review["item"] == "Attribute residual historical Part 19/20 anchors"
    assert review["repository_status"] == "Complete"
    assert review["decision_record"] == (
        "docs/DECISIONS.md#part-1920-residual-anchor-attribution-closure"
    )
    assert review["todo_item_retained"] is False
    criteria = cast(list[dict[str, Any]], review["criteria"])
    assert len(criteria) == 2
    assert all(criterion["satisfied"] is True for criterion in criteria)
    assert criteria[0]["assessment"] == (
        "SATISFIED_ACCEPTED_UNRESOLVED_LIMITATIONS"
    )
    assert criteria[1]["assessment"] == "SATISFIED_TODO_ITEM_REMOVED"
    required = cast(list[str], review["required_before_removal"])
    assert len(required) == 3
    assert any("Explicit user acceptance" in item for item in required)
    assert any("TODO item only after" in item for item in required)

    constraints = cast(dict[str, Any], payload["unchanged_constraints"])
    assert all(constraints.values())
    assert constraints["todo_residual_attribution_item_removed"] is True
