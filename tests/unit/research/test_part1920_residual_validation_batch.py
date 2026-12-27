"""Evidence-validation integrity and regression tests for Part 19/20 residuals."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from tests.support.ern import part1920_residual_validation as validation
from tests.support.ern.constants import FIXTURE_DATA_DIR
from tests.support.ern.part1920_cape_vintage import PROVENANCE_PATH, VINTAGE_IDS

VALIDATION_PATH = (
    FIXTURE_DATA_DIR / "part1920_residual_validation_batch.json"
)
LEDGER_PATH = (
    FIXTURE_DATA_DIR / "part1920_residual_closure_ledger.json"
)
REPO_ROOT = FIXTURE_DATA_DIR.parents[2]
DECISIONS_PATH = REPO_ROOT / "docs" / "DECISIONS.md"
TODO_PATH = REPO_ROOT / "TODO.md"
IMPROVEMENTS_DIR = REPO_ROOT / "improvements"
CANONICAL_ONLY = [
    "1928-04-01",
    "1937-08-01",
    "1961-04-01",
    "1963-08-01",
    "1968-04-01",
    "1992-08-01",
    "1992-12-01",
    "1995-01-01",
    "2010-03-01",
    "2010-08-01",
]
VINTAGE_ONLY = [
    "1901-01-01",
    "1930-10-01",
    "1937-05-01",
    "1962-05-01",
    "1994-07-01",
    "1994-12-01",
    "2008-10-01",
    "2010-02-01",
    "2010-06-01",
]


def _payload() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(VALIDATION_PATH.read_text(encoding="utf-8")),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _by_id(
    entries: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    return {cast(str, entry["anchor_id"]): entry for entry in entries}


def test_validation_fixture_integrity_and_provenance_audit() -> None:
    payload = _payload()
    assert payload["schema_version"] == validation.VALIDATION_SCHEMA_VERSION
    provenance = cast(dict[str, Any], payload["provenance"])
    dependency_paths = {
        "batch_fixture_sha256": validation.BATCH_PATH,
        "cape_vintage_provenance_sha256": PROVENANCE_PATH,
        "selectors_sha256": validation.SELECTORS_PATH,
        "canonical_audit_fixture_sha256": validation.CANONICAL_FIXTURE,
        "cohorts_fixture_sha256": validation.COHORTS_PATH,
    }
    for key, path in dependency_paths.items():
        assert provenance[key] == _sha256(path)

    audit = cast(dict[str, Any], payload["provenance_audit"])
    source = cast(dict[str, Any], audit["primary_source"])
    assert source["part_19_published"] == "2017-09-13"
    assert source["part_20_published"] == "2017-09-20"
    assert "July 2017" in source["part_19_data_statement"]
    assert "January 1871" in source["part_19_retirement_window_statement"]
    assert "above 20" in source["part_19_cape_rule_statement"]
    assert "above 20" in source["part_20_cape_rule_statement"]
    assert source["part_19_author_code_statement_date"] == "2024-10-13"
    assert "Matlab" in source["part_19_author_code_statement"]
    assert "not share the code" in source["part_19_author_code_statement"]
    assert source["cape_lag_explicit_in_article_prose"] is False
    assert "does not establish prior-month versus same-month" in source[
        "cape_lag_evidence_limit"
    ]

    snapshots = cast(list[dict[str, Any]], audit["snapshots"])
    assert [snapshot["id"] for snapshot in snapshots] == [
        "part1920_20170821",
        "part1920_20171013",
    ]
    assert snapshots[0]["available_before_part19_publication"] is True
    assert snapshots[0]["available_before_part20_publication"] is True
    assert snapshots[1]["available_before_part19_publication"] is False
    assert snapshots[1]["available_before_part20_publication"] is False
    for snapshot in snapshots:
        assert len(snapshot["raw_xls_sha256"]) == 64
        assert snapshot["wayback_url"].startswith(
            "http://web.archive.org/web/"
        )
        assert snapshot["post_stated_cutoff_observation_months"] >= 1

    independent = cast(dict[str, Any], audit["independent_audit"])
    assert independent["wayback_cdx_http_status"] == 200
    assert len(independent["raw_xls_sha256_verified_for_cross_checks"]) == 4
    cross_checks = cast(list[dict[str, Any]], audit["cross_checks"])
    assert len(cross_checks) == 4
    assert all(check["high_cape_cohort_count"] == 415 for check in cross_checks)
    assert all(
        check["high_cape_set_equal_to"] == "part1920_20170821"
        for check in cross_checks
    )
    revisions = cast(dict[str, Any], audit["revisions"])
    assert revisions["part1920_20170821_vs_20171013"] == {
        "common_month_count": 1640,
        "changed_month_count": 1430,
        "max_abs_difference": "0.296765",
    }
    assert revisions["canonical_vs_part1920_20170821"] == {
        "common_month_count": 1640,
        "changed_month_count": 1640,
        "max_abs_difference": "3.973223",
    }
    data_vintage = cast(dict[str, Any], audit["data_vintage_support"])
    assert data_vintage["supported"] is True
    assert data_vintage["limits"]
    implication = cast(dict[str, Any], audit["availability_implication"])
    assert implication["exact_author_file_proven"] is False
    assert implication["all_six_archived_snapshots_same_high_set"] is True


def test_exact_membership_counts_and_same_month_resolution() -> None:
    payload = _payload()
    membership = cast(dict[str, Any], payload["membership_audit"])
    assert membership["cohort_window"] == {
        "start": "1871-02-01",
        "end": "2015-12-01",
    }
    assert membership["cohort_window_count"] == 1739
    canonical = cast(dict[str, Any], membership["canonical"])
    assert canonical == {
        "cape_observable_count": 1739,
        "high_count": 416,
        "nonhigh_count": 1323,
        "missing_prior_cape_count": 0,
    }
    recovered = cast(dict[str, Any], membership["recovered"])
    assert recovered["cape_observable_count"] == 1619
    assert recovered["high_count"] == 415
    assert recovered["nonhigh_observable_cape_le_20_count"] == 1204
    assert recovered["missing_prior_cape_count"] == 120
    assert recovered["nonhigh_including_missing_count"] == 1324
    assert recovered["missing_prior_cape_range"] == [
        "1871-02-01",
        "1881-01-01",
    ]

    comparison = cast(dict[str, Any], membership["comparison"])
    assert comparison["intersection_count"] == 406
    assert comparison["canonical_only_count"] == 10
    assert comparison["vintage_only_count"] == 9
    assert comparison["symmetric_difference_count"] == 19
    assert comparison["canonical_only"] == CANONICAL_ONLY
    assert comparison["vintage_only"] == VINTAGE_ONLY

    provenance = cast(
        dict[str, Any],
        json.loads(PROVENANCE_PATH.read_text(encoding="utf-8")),
    )
    comparison_provenance = cast(
        dict[str, Any],
        provenance["high_cape_comparison"],
    )
    assert comparison_provenance["cohort_window_count"] == 1739
    assert comparison_provenance["canonical_high_cohort_count"] == 416
    assert comparison_provenance["recovered_high_cohort_count"] == 415
    assert comparison_provenance["recovered_missing_prior_cape_range"] == [
        "1871-02-01",
        "1881-01-01",
    ]

    ambiguity = cast(dict[str, Any], membership["same_month_ambiguity"])
    assert ambiguity == comparison_provenance["same_month_ambiguity"]
    assert ambiguity["canonical_high_count"] == 417
    assert ambiguity["recovered_high_count"] == 416
    assert ambiguity["canonical_vs_recovered_symmetric_difference"] == 19
    assert ambiguity["canonical_prior_vs_same_month_symmetric_difference"] == 39
    assert ambiguity["recovered_prior_vs_same_month_symmetric_difference"] == 35
    diagnostic = cast(
        dict[str, Any],
        comparison_provenance["same_month_diagnostic_results"],
    )
    assert diagnostic["displayed_results"] == {
        "A03": "3.47",
        "C02": "26.2",
        "C08": "11.5",
        "C11": "0.7",
        "C12": "13.9",
        "C15": "27.4",
    }
    assert "not proposed replacement anchors" in cast(
        str, diagnostic["context"]
    )

    audit = cast(dict[str, Any], payload["provenance_audit"])
    equivalence = cast(dict[str, Any], audit["snapshot_result_equivalence"])
    assert equivalence["snapshots"] == list(VINTAGE_IDS)
    assert equivalence["compared_anchor_count"] == 46
    assert equivalence["all_anchor_results_identical"] is True
    assert equivalence["high_cohort_sets_identical"] is True
    assert equivalence["high_cohort_count"] == 415


def test_historical_full_proposals_are_downgraded_and_preserved() -> None:
    payload = _payload()
    entries = cast(list[dict[str, Any]], payload["full_anchor_reassessments"])
    assert [entry["anchor_id"] for entry in entries] == list(
        validation.FULL_PROPOSED
    )
    by_id = _by_id(entries)
    assert set(by_id) == {"C02", "C08", "C11", "C12", "C15", "C23"}
    for anchor_id in validation.FULL_DATA_VINTAGE:
        entry = by_id[anchor_id]
        assert entry["historical_proposal"] == "DATA_VINTAGE_DIFFERENCE"
        assert entry["historical_proposal_variant"] == (
            "cutoff_2017_07_canonical_cape"
        )
        assert entry["cutoff_only_display_exact"] is True
        assert entry["requires_cape_membership"] is False
    for anchor_id in validation.FULL_COMBINED:
        entry = by_id[anchor_id]
        assert entry["historical_proposal"] == "EXPLAINED_COMBINED_EFFECT"
        assert entry["historical_proposal_variant"] == (
            "cutoff_2017_07_cape_20170821"
        )
        assert entry["cutoff_only_display_exact"] is False
        assert entry["requires_cape_membership"] is True
    for entry in entries:
        assert entry["proposal"] == "UNATTRIBUTED"
        assert entry["proposal_status"] == "ACCEPTED_UNRESOLVED_LIMITATION"
        assert entry["closure_disposition"] == (
            "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION"
        )
        assert entry["historical_proposal_status"] == (
            "DOWNGRADED_TO_UNATTRIBUTED"
        )
        assert entry["historical_numerical_support"] is True
        assert entry["assessment"] == (
            "HISTORICAL_PROPOSAL_DOWNGRADED_TO_UNATTRIBUTED"
        )
        assert "proposal_supported" not in entry
        recovered = cast(dict[str, Any], entry["recovered_cape_cutoff"])
        assert recovered["displayed"] == entry["published"]
        assert recovered["classification"] == "REPRODUCED"
        evidence = cast(dict[str, Any], entry["source_evidence"])
        assert evidence["exact_author_file_proven"] is False
        assert evidence["no_anchor_specific_tuning"] is True

    no_membership = _by_id(entries)["C11"]
    assert "A07" in cast(dict[str, Any], no_membership[
        "other_anchor_regressions"
    ])
    combined = _by_id(entries)["C02"]
    combined_regressions = cast(
        dict[str, Any],
        combined["other_anchor_regressions"],
    )
    assert set(combined_regressions) == {"A05", "A07", "C14", "C25", "D03"}


def test_partial_anchors_remain_unattributed_with_complete_decomposition() -> None:
    payload = _payload()
    entries = cast(
        list[dict[str, Any]],
        payload["partial_anchor_reassessments"],
    )
    assert [entry["anchor_id"] for entry in entries] == list(
        validation.PARTIAL_ANCHORS
    )
    by_id = _by_id(entries)
    for entry in entries:
        assert entry["proposal"] == "UNATTRIBUTED"
        assert entry["proposal_status"] == "ACCEPTED_UNRESOLVED_LIMITATION"
        assert entry["closure_disposition"] == (
            "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION"
        )
        assert entry["assessment"] == "UNATTRIBUTED_PARTIAL_EFFECT_ONLY"
        assert "proposal_supported" not in entry
        assert entry["reason_unattributed"]
        decomposition = cast(dict[str, Any], entry["decomposition"])
        cutoff = cast(dict[str, Any], decomposition["cutoff"])
        membership = cast(dict[str, Any], decomposition["membership"])
        raw = cast(dict[str, Any], decomposition["raw_percent"])
        total = (
            Decimal(cutoff["contribution_pp"])
            + Decimal(membership["net_membership_contribution_pp"])
        )
        assert abs(
            total - Decimal(decomposition["total_effect_pp"])
        ) <= Decimal("0.000002")
        recovered_delta = Decimal(raw["recovered_cape_cutoff"]) - Decimal(
            raw["baseline"]
        )
        assert abs(
            recovered_delta - Decimal(decomposition["total_effect_pp"])
        ) <= Decimal("0.000002")

    c16 = cast(dict[str, Any], by_id["C16"]["decomposition"])
    c16_cutoff = cast(dict[str, Any], c16["cutoff"])
    c16_membership = cast(dict[str, Any], c16["membership"])
    assert c16_cutoff["fail_to_success_count"] == 10
    assert c16_cutoff["success_to_fail_count"] == 5
    assert c16_cutoff["contribution_pp"] == "-1.201923"
    assert c16_membership["removed_failed_count"] == 4
    assert c16_membership["added_failed_count"] == 3
    assert c16["remaining_raw_residual_pp"] == "1.234940"

    a03 = cast(dict[str, Any], by_id["A03"]["decomposition"])
    order = cast(dict[str, Any], a03["order_statistic"])
    assert order["baseline"]["cohort"] == "1966-03-01"
    assert order["baseline"]["index_zero_based"] == 20
    assert order["baseline"]["n"] == 416
    assert order["canonical_cutoff"]["cohort"] == "1968-11-01"
    assert order["recovered_cape_cutoff"]["cohort"] == "1968-11-01"
    assert order["canonical_cutoff"]["n"] == 416
    assert order["recovered_cape_cutoff"]["n"] == 415
    assert a03["cutoff"]["contribution_pp"] == "-0.042725"


def test_nonresponsive_anchors_have_no_supported_response() -> None:
    payload = _payload()
    entries = cast(
        list[dict[str, Any]],
        payload["nonresponsive_anchor_reassessments"],
    )
    assert [entry["anchor_id"] for entry in entries] == list(
        validation.NONRESPONSIVE_ANCHORS
    )
    by_id = _by_id(entries)
    for entry in entries:
        assert entry["proposal"] == "UNATTRIBUTED"
        assert entry["proposal_status"] == "ACCEPTED_UNRESOLVED_LIMITATION"
        assert entry["closure_disposition"] == (
            "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION"
        )
        assert entry["assessment"] == "NO_SOURCE_SUPPORTED_RESPONSE"
        assert "proposal_supported" not in entry
        assert entry["aggregation_population"] == {
            "canonical_high_cohorts": 416,
            "recovered_high_cohorts": 415,
            "missing_outcomes": 0,
            "article_prose_window": (
                "January 1871 through December 2015 (1,700+ months)"
            ),
            "published_high_count_not_stated_exactly": True,
        }
        assert entry["untestable_factors"]
        baseline = cast(dict[str, Any], entry["baseline"])
        assert abs(Decimal(baseline["residual_quanta"])) >= Decimal("2")

    for anchor_id in ("B03", "C17", "C19", "C22"):
        decomposition = cast(
            dict[str, Any],
            by_id[anchor_id]["decomposition"],
        )
        assert decomposition["cutoff"]["contribution_pp"] == "0.000000"
    for anchor_id in ("C17", "C19", "C22"):
        entry = by_id[anchor_id]
        denominator = cast(dict[str, Any], entry["denominator_sensitivity"])
        observed = cast(dict[str, int], denominator["observed_failure_counts"])
        assert observed["baseline"] == observed["canonical_cutoff"]
        assert observed["canonical_cutoff"] == observed[
            "recovered_cape_cutoff"
        ]
        decomposition = cast(dict[str, Any], entry["decomposition"])
        cutoff = cast(dict[str, Any], decomposition["cutoff"])
        assert cutoff["fail_to_success_count"] == 0
        assert cutoff["success_to_fail_count"] == 0
    assert cast(
        dict[str, Any],
        by_id["C17"]["denominator_sensitivity"],
    )["published_denominator_416_implied_count"] == 24
    assert cast(
        dict[str, Any],
        by_id["C19"]["denominator_sensitivity"],
    )["published_denominator_416_implied_count"] == 23
    assert cast(
        dict[str, Any],
        by_id["C22"]["denominator_sensitivity"],
    )["published_denominator_416_implied_count"] == 7

    b03_order = cast(
        dict[str, Any],
        cast(dict[str, Any], by_id["B03"]["decomposition"])[
            "order_statistic"
        ],
    )
    assert b03_order["baseline"]["cohort"] == "1965-11-01"
    assert b03_order["canonical_cutoff"]["cohort"] == "1965-11-01"
    d04 = by_id["D04"]
    d04_decomposition = cast(dict[str, Any], d04["decomposition"])
    assert d04_decomposition["cutoff"]["contribution_pp"] == "-0.073486"
    d04_order = cast(dict[str, Any], d04_decomposition["order_statistic"])
    assert d04_order["baseline"]["cohort"] == "1965-05-01"
    assert d04_order["canonical_cutoff"]["cohort"] == "1965-11-01"


def test_aggregate_controls_and_regressions_remain_visible() -> None:
    payload = _payload()
    controls = cast(dict[str, dict[str, Any]], payload["regression_controls"])
    assert set(controls) == {
        "frozen_baseline",
        "cutoff_2017_07_canonical_cape",
        "cutoff_2017_07_cape_20170821",
        "cutoff_2017_07_cape_20171013",
    }
    baseline = controls["frozen_baseline"]["all_46"]
    assert baseline["classification_counts"] == {
        "CAPABILITY GAP": 0,
        "EXPLAINED DIFFERENCE": 3,
        "REPRODUCED": 23,
        "UNEXPLAINED DIFFERENCE": 20,
    }
    assert baseline["sum_abs_residual"] == "36.55"

    canonical_cutoff = controls["cutoff_2017_07_canonical_cape"]
    assert canonical_cutoff["all_46"]["classification_counts"] == {
        "CAPABILITY GAP": 0,
        "EXPLAINED DIFFERENCE": 6,
        "REPRODUCED": 24,
        "UNEXPLAINED DIFFERENCE": 16,
    }
    assert canonical_cutoff["all_46"]["sum_abs_residual"] == "6.57"
    assert canonical_cutoff["residual_20"]["classification_counts"] == {
        "CAPABILITY GAP": 0,
        "EXPLAINED DIFFERENCE": 3,
        "REPRODUCED": 2,
        "UNEXPLAINED DIFFERENCE": 15,
    }
    assert canonical_cutoff["residual_20"]["sum_abs_residual"] == "6.50"
    assert canonical_cutoff["other_26"]["changed_ids"] == [
        "A05",
        "A07",
        "D03",
    ]
    canonical_regressions = cast(
        dict[str, Any],
        canonical_cutoff["other_26_transitions"],
    )
    assert canonical_regressions["A05"]["classification_before"] == (
        "EXPLAINED DIFFERENCE"
    )
    assert canonical_regressions["A05"]["classification_after"] == (
        "REPRODUCED"
    )
    assert canonical_regressions["A07"]["classification_before"] == (
        "REPRODUCED"
    )
    assert canonical_regressions["A07"]["classification_after"] == (
        "EXPLAINED DIFFERENCE"
    )
    assert canonical_regressions["D03"]["classification_before"] == (
        "REPRODUCED"
    )
    assert canonical_regressions["D03"]["classification_after"] == (
        "UNEXPLAINED DIFFERENCE"
    )

    recovered = controls["cutoff_2017_07_cape_20170821"]
    assert recovered["all_46"]["classification_counts"] == {
        "CAPABILITY GAP": 0,
        "EXPLAINED DIFFERENCE": 4,
        "REPRODUCED": 26,
        "UNEXPLAINED DIFFERENCE": 16,
    }
    assert recovered["all_46"]["sum_abs_residual"] == "6.17"
    assert recovered["residual_20"]["classification_counts"] == {
        "CAPABILITY GAP": 0,
        "EXPLAINED DIFFERENCE": 1,
        "REPRODUCED": 6,
        "UNEXPLAINED DIFFERENCE": 13,
    }
    assert recovered["residual_20"]["sum_abs_residual"] == "5.50"
    assert recovered["other_26"]["changed_ids"] == [
        "A05",
        "A07",
        "C14",
        "C25",
        "D03",
    ]
    assert controls["cutoff_2017_07_cape_20171013"] == recovered

    constraints = cast(dict[str, Any], payload["unchanged_constraints"])
    assert constraints["canonical_anchors_unchanged"] is True
    assert constraints["canonical_data_unchanged"] is True
    assert constraints["classification_thresholds_unchanged"] is True
    assert constraints["production_behaviour_unchanged"] is True
    assert constraints["todo_residual_attribution_item_pending"] is False
    assert constraints["todo_residual_attribution_item_removed"] is True


def test_accepted_closure_state_matches_ledger_docs_and_todo() -> None:
    payload = _payload()
    state = cast(dict[str, Any], payload["accepted_closure_state"])
    assert state == {
        "accepted_closure": True,
        "full_attribution_count": 0,
        "accepted_unresolved_limitation_count": 20,
        "historical_proposal_count": 6,
        "historical_proposals_downgraded": True,
        "todo_residual_attribution_item_removed": True,
    }
    constraints = cast(dict[str, Any], payload["unchanged_constraints"])
    assert constraints["todo_residual_attribution_item_pending"] is False
    assert constraints["todo_residual_attribution_item_removed"] is True

    entries = [
        *cast(list[dict[str, Any]], payload["full_anchor_reassessments"]),
        *cast(list[dict[str, Any]], payload["partial_anchor_reassessments"]),
        *cast(
            list[dict[str, Any]],
            payload["nonresponsive_anchor_reassessments"],
        ),
    ]
    assert len(entries) == 20
    assert len({entry["anchor_id"] for entry in entries}) == 20
    for entry in entries:
        assert entry["proposal"] == "UNATTRIBUTED"
        assert entry["proposal"] not in {
            "DATA_VINTAGE_DIFFERENCE",
            "EXPLAINED_COMBINED_EFFECT",
        }
        assert entry["proposal_status"] == "ACCEPTED_UNRESOLVED_LIMITATION"
        assert entry["closure_disposition"] == (
            "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION"
        )
    assert sum(
        1
        for entry in entries
        if entry["closure_disposition"] == "PROPOSED_FULL_ATTRIBUTION"
    ) == 0

    historical = [
        entry for entry in entries if "historical_proposal" in entry
    ]
    assert [entry["anchor_id"] for entry in historical] == list(
        validation.FULL_PROPOSED
    )
    for entry in historical:
        assert entry["historical_proposal"] in {
            "DATA_VINTAGE_DIFFERENCE",
            "EXPLAINED_COMBINED_EFFECT",
        }
        assert entry["historical_proposal_status"] == (
            "DOWNGRADED_TO_UNATTRIBUTED"
        )
        assert entry["historical_numerical_support"] is True
        assert entry["assessment"] == (
            "HISTORICAL_PROPOSAL_DOWNGRADED_TO_UNATTRIBUTED"
        )

    ledger = cast(
        dict[str, Any],
        json.loads(LEDGER_PATH.read_text(encoding="utf-8")),
    )
    summary = cast(dict[str, Any], ledger["closure_summary"])
    assert summary["full_attribution_count"] == 0
    assert summary["accepted_unresolved_limitation_count"] == 20
    assert summary["todo_item_removed"] is True
    ledger_provenance = cast(dict[str, Any], ledger["provenance"])
    assert ledger_provenance["validation_fixture_sha256"] == _sha256(
        VALIDATION_PATH
    )

    # Prose may wrap anywhere, so compare it with whitespace normalized.
    decisions = " ".join(DECISIONS_PATH.read_text(encoding="utf-8").split())
    assert "downgraded historical evidence" in decisions
    assert (
        "historical numerical support is not a current full attribution"
        in decisions
    )
    assert "not current full-attribution claims" in decisions
    open_work = [TODO_PATH, *sorted(IMPROVEMENTS_DIR.glob("*.md"))]
    assert len(open_work) > 1
    for path in open_work:
        assert (
            "Attribute residual historical Part 19/20 anchors"
            not in path.read_text(encoding="utf-8")
        ), path
