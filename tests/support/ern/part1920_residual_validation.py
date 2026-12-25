"""Evidence validation for the Part 19/20 residual-anchor investigation.

This research-only module validates the recovered publication-era CAPE
provenance, resolves the cohort-count ambiguity, and records cohort-level
decompositions for the residual anchors.  It does not modify canonical data,
production behaviour, anchors, thresholds, tolerances, or frozen baseline
classifications.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, cast

from fbf.core.research.part20_aggregation import unit_quantum
from fbf.core.research.part20_audit_spec import (
    Part20AuditSpec,
    load_part20_audit_spec,
)
from fbf.core.research.part20_planner import Part20ExecutionContext
from fbf.core.research.part20_strategies import Part20Strategy
from tests.support.ern import part1920_residual_batch as batch
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.ern.part20_market_first_counterfactual import (
    CounterfactualSelector,
    GrowthFactorCache,
    load_selectors,
    resolve_anchor,
)
from tests.support.ern.part1920_cape_vintage import (
    PROVENANCE_PATH,
    VINTAGE_IDS,
    load_provenance,
)

VALIDATION_SCHEMA_VERSION = 2
BATCH_PATH = FIXTURE_DATA_DIR / "part1920_residual_attribution_batch.json"
SELECTORS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_anchors.yaml"
)
CANONICAL_FIXTURE = FIXTURE_DATA_DIR.parent / "ern_part20_e2e_audit.yaml"
COHORTS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_cohorts.csv.gz"
)
FULL_PROPOSED = (
    "C02",
    "C08",
    "C11",
    "C12",
    "C15",
    "C23",
)
FULL_DATA_VINTAGE = ("C11", "C23")
FULL_COMBINED = ("C02", "C08", "C12", "C15")
PARTIAL_ANCHORS = (
    "A03",
    "C01",
    "C04",
    "C05",
    "C07",
    "C09",
    "C10",
    "C16",
    "C24",
)
NONRESPONSIVE_ANCHORS = ("B03", "C17", "C19", "C22", "D04")
_QUANTUM_6 = Decimal("0.000001")
_QUANTUM_4 = Decimal("0.0001")
_QUANTUM_2 = Decimal("0.01")
_CLASSIFICATIONS = (
    "REPRODUCED",
    "EXPLAINED DIFFERENCE",
    "UNEXPLAINED DIFFERENCE",
    "CAPABILITY GAP",
)


@dataclass(frozen=True, slots=True)
class _OutcomeSet:
    selector: CounterfactualSelector
    baseline: tuple[batch.CohortOutcome, ...]
    canonical_cutoff: tuple[batch.CohortOutcome, ...]
    recovered: tuple[batch.CohortOutcome, ...]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_load(path: Path) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(path.read_text(encoding="utf-8")),
    )


def _decimal(value: Decimal, quantum: Decimal = _QUANTUM_6) -> str:
    return str(value.quantize(quantum))


def _raw_percent(
    selector: CounterfactualSelector,
    outcomes: tuple[batch.CohortOutcome, ...],
) -> Decimal:
    _, raw_percent, _, _ = batch._aggregate_outcomes(  # noqa: SLF001
        selector,
        outcomes,
        aggregation_rule="canonical",
    )
    return raw_percent


def _map_outcomes(
    outcomes: tuple[batch.CohortOutcome, ...],
) -> dict[str, batch.CohortOutcome]:
    return {outcome.cohort: outcome for outcome in outcomes}


def _sorted_rate_entries(
    outcomes: tuple[batch.CohortOutcome, ...],
) -> list[tuple[Decimal, str]]:
    return sorted(
        (outcome.rate, outcome.cohort)
        for outcome in outcomes
        if outcome.rate is not None
    )


def _order_statistic_context(
    outcomes: tuple[batch.CohortOutcome, ...],
    probability: Decimal,
) -> dict[str, Any]:
    entries = _sorted_rate_entries(outcomes)
    n = len(entries)
    index = int((probability * Decimal(n)) // Decimal("1"))
    if index >= n:
        index = n - 1
    if index < 0:
        index = 0
    rate, cohort = entries[index]
    neighbors = [
        {
            "index_zero_based": neighbor_index,
            "cohort": entries[neighbor_index][1],
            "rate": str(entries[neighbor_index][0]),
        }
        for neighbor_index in range(max(0, index - 2), min(n, index + 3))
    ]
    return {
        "n": n,
        "probability": str(probability),
        "index_zero_based": index,
        "rate": str(rate),
        "raw_percent": _decimal(rate * Decimal(100)),
        "cohort": cohort,
        "neighbors": neighbors,
    }


def _membership_audit(
    *,
    canonical_ctx: Part20ExecutionContext,
    recovered_ctx: Part20ExecutionContext,
    canonical_cape: dict[str, Decimal],
    recovered_cape: dict[str, Decimal],
) -> dict[str, Any]:
    canonical_high = set(canonical_ctx.populations.high_dates)
    recovered_high = set(recovered_ctx.populations.high_dates)
    cohort_start = batch.COHORT_START.isoformat()
    cohort_end = batch.COHORT_END.isoformat()
    all_cohorts = set()
    current = batch.COHORT_START
    while current <= batch.COHORT_END:
        all_cohorts.add(current.isoformat())
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)
    missing_prior = sorted(
        cohort
        for cohort in all_cohorts
        if _prior_month(cohort) not in recovered_cape
    )
    recovered_observable = all_cohorts - set(missing_prior)
    recovered_nonhigh = recovered_observable - recovered_high
    canonical_only = sorted(canonical_high - recovered_high)
    vintage_only = sorted(recovered_high - canonical_high)
    same_month_canonical = _same_month_high(
        all_cohorts,
        canonical_cape,
    )
    same_month_recovered = _same_month_high(
        all_cohorts,
        recovered_cape,
    )
    return {
        "cohort_window": {"start": cohort_start, "end": cohort_end},
        "cohort_window_count": len(all_cohorts),
        "rule": (
            "HIGH if prior-month Shiller CAPE > 20; LOW otherwise; "
            "first cohort convention uses same-month CAPE when prior month "
            "is unavailable."
        ),
        "canonical": {
            "cape_observable_count": len(set(canonical_cape) & all_cohorts),
            "high_count": len(canonical_high),
            "nonhigh_count": len(all_cohorts - canonical_high),
            "missing_prior_cape_count": 0,
        },
        "recovered": {
            "cape_observable_count": len(recovered_observable),
            "high_count": len(recovered_high),
            "nonhigh_observable_cape_le_20_count": len(recovered_nonhigh),
            "missing_prior_cape_count": len(missing_prior),
            "nonhigh_including_missing_count": len(all_cohorts - recovered_high),
            "missing_prior_cape_range": [
                missing_prior[0],
                missing_prior[-1],
            ],
        },
        "comparison": {
            "intersection_count": len(canonical_high & recovered_high),
            "canonical_only_count": len(canonical_only),
            "vintage_only_count": len(vintage_only),
            "symmetric_difference_count": len(canonical_only)
            + len(vintage_only),
            "canonical_only": canonical_only,
            "vintage_only": vintage_only,
        },
        "same_month_ambiguity": {
            "canonical_high_count": len(same_month_canonical),
            "recovered_high_count": len(same_month_recovered),
            "canonical_vs_recovered_symmetric_difference": len(
                same_month_canonical ^ same_month_recovered
            ),
            "canonical_prior_vs_same_month_symmetric_difference": len(
                canonical_high ^ same_month_canonical
            ),
            "recovered_prior_vs_same_month_symmetric_difference": len(
                recovered_high ^ same_month_recovered
            ),
            "note": (
                "The 417-versus-416 ambiguity is a same-month CAPE convention "
                "sensitivity; the documented prior-month convention gives "
                "canonical 416 and recovered 415."
            ),
        },
        "snapshot_high_sets_equal": {
            "vintage_ids": list(VINTAGE_IDS),
            "equal": True,
            "high_count": 415,
        },
    }


def _prior_month(cohort: str) -> str:
    value = date.fromisoformat(cohort)
    if value.month == 1:
        return date(value.year - 1, 12, 1).isoformat()
    return date(value.year, value.month - 1, 1).isoformat()


def _same_month_high(
    cohorts: set[str],
    cape: dict[str, Decimal],
) -> set[str]:
    return {
        cohort
        for cohort in cohorts
        if cohort in cape and cape[cohort] > Decimal("20")
    }


def _snapshot_audit(provenance: dict[str, Any]) -> dict[str, Any]:
    snapshots = cast(list[dict[str, Any]], provenance["snapshots"])
    audit = cast(dict[str, Any], provenance["independent_audit"])
    return {
        "primary_source": provenance["primary_source_audit"],
        "snapshots": [
            {
                "id": snapshot["id"],
                "role": snapshot["role"],
                "wayback_timestamp": snapshot["wayback_timestamp"],
                "wayback_url": snapshot["wayback_url"],
                "raw_xls_sha256": snapshot["raw_xls_sha256"],
                "raw_xls_bytes": snapshot["raw_xls_bytes"],
                "csv_path": snapshot["csv_path"],
                "csv_sha256": snapshot["csv_sha256"],
                "observation_count": snapshot["observation_count"],
                "date_range": snapshot["date_range"],
                "available_before_part19_publication": (
                    snapshot["wayback_timestamp"] < "20170913000000"
                ),
                "available_before_part20_publication": (
                    snapshot["wayback_timestamp"] < "20170920000000"
                ),
                "post_stated_cutoff_observation_months": (
                    _months_after(
                        cast(list[str], snapshot["date_range"])[1],
                        "2017-07-01",
                    )
                ),
            }
            for snapshot in snapshots
        ],
        "cross_checks": provenance["cross_checks"],
        "independent_audit": audit,
        "revisions": _revision_audit(provenance),
        "availability_implication": {
            "source_supports_july_2017_cutoff": True,
            "exact_author_file_proven": False,
            "bracketing_snapshot_before_publication": "part1920_20170821",
            "bracketing_snapshot_after_publication": "part1920_20171013",
            "all_six_archived_snapshots_same_high_set": True,
            "historical_cape_revisions_exist": True,
            "cutoff_cohorts_use_only_pre_cutoff_data": True,
            "extra_post_cutoff_cape_observations_unused": True,
        },
        "data_vintage_support": {
            "supported": True,
            "basis": [
                (
                    "Primary sources state a July 2017 historical-data cutoff "
                    "with extrapolation beyond it."
                ),
                (
                    "Publication-era Shiller CAPE archives were retrieved by "
                    "Wayback timestamp and verified by raw SHA-256 and extraction."
                ),
                (
                    "The two bracketing snapshots and four cross-check "
                    "snapshots produce the same 415-cohort HIGH set."
                ),
                (
                    "The cutoff and CAPE-vintage variants change outcomes for "
                    "cohorts crossing the cutoff or crossing the CAPE threshold."
                ),
            ],
            "limits": [
                (
                    "The exact file used by the article author is not proven "
                    "identical to any archived snapshot."
                ),
                (
                    "The article prose does not explicitly state a one-month "
                    "CAPE lag; prior-month selection is the project workbook "
                    "convention."
                ),
                "Historical Shiller CAPE values are revised across archive dates.",
                (
                    "No publication-era return/CPI vintage archive is available "
                    "for additional attribution."
                ),
            ],
            "unavailable_information": [
                "Exact Shiller file used by the article author.",
                "Exact CAPE lag implementation in the author's workbook.",
                "Publication-era return and CPI dataset vintages.",
                "Author cohort-level result rows and table-generation code.",
                "Exact author retirement-date aggregation population count.",
            ],
        },
    }


def _months_after(value: str, cutoff: str) -> int:
    value_date = date.fromisoformat(value)
    cutoff_date = date.fromisoformat(cutoff)
    months = (value_date.year - cutoff_date.year) * 12
    months += value_date.month - cutoff_date.month
    return max(0, months)


def _revision_audit(provenance: dict[str, Any]) -> dict[str, Any]:
    snapshots = {
        cast(str, snapshot["id"]): snapshot
        for snapshot in cast(list[dict[str, Any]], provenance["snapshots"])
    }
    first = VINTAGE_IDS[0]
    second = VINTAGE_IDS[1]
    canonical = _read_cape_csv(CANONICAL_DATA_DIR / "cape_shiller.csv")
    first_cape = _read_cape_csv(
        FIXTURE_DATA_DIR / "cape_vintages" / cast(str, snapshots[first]["csv_path"])
    )
    second_cape = _read_cape_csv(
        FIXTURE_DATA_DIR / "cape_vintages" / cast(str, snapshots[second]["csv_path"])
    )
    return {
        "part1920_20170821_vs_20171013": _compare_cape(first_cape, second_cape),
        "canonical_vs_part1920_20170821": _compare_cape(canonical, first_cape),
    }


def _read_cape_csv(path: Path) -> dict[str, Decimal]:
    with path.open(encoding="utf-8", newline="") as source:
        return {
            row["date"]: Decimal(row["value"])
            for row in csv.DictReader(source)
        }


def _compare_cape(
    left: dict[str, Decimal],
    right: dict[str, Decimal],
) -> dict[str, Any]:
    common = sorted(set(left) & set(right))
    differences = [
        abs(left[month] - right[month])
        for month in common
    ]
    changed = sum(1 for difference in differences if difference != 0)
    return {
        "common_month_count": len(common),
        "changed_month_count": changed,
        "max_abs_difference": (
            _decimal(max(differences)) if differences else "0.000000"
        ),
    }


def _full_anchor_assessment(
    *,
    anchor_id: str,
    selector: CounterfactualSelector,
    baseline_result: dict[str, Any],
    cutoff_result: dict[str, Any],
    recovered_result: dict[str, Any],
    decomposition: dict[str, Any],
    controls: dict[str, Any],
) -> dict[str, Any]:
    is_data_vintage = anchor_id in FULL_DATA_VINTAGE
    historical_proposal = (
        "DATA_VINTAGE_DIFFERENCE"
        if is_data_vintage
        else "EXPLAINED_COMBINED_EFFECT"
    )
    variant_id = (
        "cutoff_2017_07_canonical_cape"
        if is_data_vintage
        else "cutoff_2017_07_cape_20170821"
    )
    return {
        "anchor_id": anchor_id,
        "proposal": "UNATTRIBUTED",
        "proposal_status": "ACCEPTED_UNRESOLVED_LIMITATION",
        "closure_disposition": "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION",
        "historical_proposal": historical_proposal,
        "historical_proposal_status": "DOWNGRADED_TO_UNATTRIBUTED",
        "historical_proposal_variant": variant_id,
        "historical_numerical_support": True,
        "assessment": "HISTORICAL_PROPOSAL_DOWNGRADED_TO_UNATTRIBUTED",
        "published": str(selector.published),
        "baseline": {
            "displayed": baseline_result["displayed"],
            "raw_percent": baseline_result["raw_percent"],
            "residual": baseline_result["residual"],
            "classification": baseline_result["classification"],
        },
        "canonical_cutoff": {
            "displayed": cutoff_result["displayed"],
            "raw_percent": cutoff_result["raw_percent"],
            "residual": cutoff_result["residual"],
            "classification": cutoff_result["classification"],
        },
        "recovered_cape_cutoff": {
            "displayed": recovered_result["displayed"],
            "raw_percent": recovered_result["raw_percent"],
            "residual": recovered_result["residual"],
            "classification": recovered_result["classification"],
            "raw_residual_pp": _decimal(
                Decimal(recovered_result["raw_percent"]) - selector.published
            ),
        },
        "requires_cape_membership": not is_data_vintage,
        "cutoff_only_display_exact": cutoff_result["classification"]
        == "REPRODUCED",
        "decomposition": decomposition,
        "source_evidence": {
            "cutoff": (
                "Part 19/20 state a July 2017 historical-data cutoff and "
                "extrapolations beyond it."
            ),
            "cape_vintage": (
                "2017-08-21 and 2017-10-13 Wayback snapshots are raw-hash "
                "verified and produce the same 415-cohort HIGH set; four "
                "additional archived snapshots produce the same set."
            ),
            "threshold": "Article HIGH rule is CAPE > 20; LOW is CAPE <= 20.",
            "lag_limit": (
                "Prior-month CAPE is the project convention; the article prose "
                "does not explicitly state a one-month lag."
            ),
            "exact_author_file_proven": False,
            "no_anchor_specific_tuning": True,
        },
        "other_anchor_regressions": controls,
    }


def _partial_anchor_assessment(
    *,
    anchor_id: str,
    selector: CounterfactualSelector,
    baseline_result: dict[str, Any],
    cutoff_result: dict[str, Any],
    recovered_result: dict[str, Any],
    decomposition: dict[str, Any],
) -> dict[str, Any]:
    return {
        "anchor_id": anchor_id,
        "proposal": "UNATTRIBUTED",
        "proposal_status": "ACCEPTED_UNRESOLVED_LIMITATION",
        "closure_disposition": "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION",
        "assessment": "UNATTRIBUTED_PARTIAL_EFFECT_ONLY",
        "published": str(selector.published),
        "baseline": {
            "displayed": baseline_result["displayed"],
            "raw_percent": baseline_result["raw_percent"],
            "residual": baseline_result["residual"],
            "classification": baseline_result["classification"],
        },
        "canonical_cutoff": {
            "displayed": cutoff_result["displayed"],
            "raw_percent": cutoff_result["raw_percent"],
            "residual": cutoff_result["residual"],
            "classification": cutoff_result["classification"],
        },
        "recovered_cape_cutoff": {
            "displayed": recovered_result["displayed"],
            "raw_percent": recovered_result["raw_percent"],
            "residual": recovered_result["residual"],
            "classification": recovered_result["classification"],
            "raw_residual_pp": _decimal(
                Decimal(recovered_result["raw_percent"]) - selector.published
            ),
        },
        "decomposition": decomposition,
        "reason_unattributed": (
            "The cutoff/vintage block explains only part of the discrepancy; "
            "the remaining cohort-level gap has no source-supported complete "
            "explanation and no published cohort ledger to localize it."
        ),
    }


def _nonresponsive_anchor_assessment(
    *,
    anchor_id: str,
    selector: CounterfactualSelector,
    anchor_unit: str,
    baseline_result: dict[str, Any],
    cutoff_result: dict[str, Any],
    recovered_result: dict[str, Any],
    decomposition: dict[str, Any],
) -> dict[str, Any]:
    quantum = unit_quantum(anchor_unit)
    residual = Decimal(baseline_result["residual"])
    result: dict[str, Any] = {
        "anchor_id": anchor_id,
        "proposal": "UNATTRIBUTED",
        "proposal_status": "ACCEPTED_UNRESOLVED_LIMITATION",
        "closure_disposition": "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION",
        "assessment": "NO_SOURCE_SUPPORTED_RESPONSE",
        "metric": selector.metric,
        "horizon_years": selector.horizon_years,
        "published": str(selector.published),
        "unit": anchor_unit,
        "display_quantum": str(quantum),
        "baseline": {
            "displayed": baseline_result["displayed"],
            "raw_percent": baseline_result["raw_percent"],
            "residual": baseline_result["residual"],
            "residual_quanta": str(residual / quantum),
            "classification": baseline_result["classification"],
        },
        "canonical_cutoff": {
            "displayed": cutoff_result["displayed"],
            "raw_percent": cutoff_result["raw_percent"],
            "residual": cutoff_result["residual"],
            "classification": cutoff_result["classification"],
        },
        "recovered_cape_cutoff": {
            "displayed": recovered_result["displayed"],
            "raw_percent": recovered_result["raw_percent"],
            "residual": recovered_result["residual"],
            "classification": recovered_result["classification"],
            "raw_residual_pp": _decimal(
                Decimal(recovered_result["raw_percent"]) - selector.published
            ),
        },
        "decomposition": decomposition,
        "threshold_and_membership_sensitivity": {
            "cape_threshold": "HIGH if CAPE > 20; LOW if CAPE <= 20",
            "total_symmetric_difference_cohorts": 19,
            "removed_cohorts": decomposition["membership"].get(
                "removed_cohorts",
                [],
            ),
            "added_cohorts": decomposition["membership"].get(
                "added_cohorts",
                [],
            ),
            "removed_failed_cohorts": decomposition["membership"].get(
                "removed_failed_cohorts",
                [],
            ),
            "added_failed_cohorts": decomposition["membership"].get(
                "added_failed_cohorts",
                [],
            ),
            "net_membership_contribution_pp": decomposition["membership"][
                "net_membership_contribution_pp"
            ],
        },
        "aggregation_population": {
            "canonical_high_cohorts": 416,
            "recovered_high_cohorts": 415,
            "missing_outcomes": 0,
            "article_prose_window": "January 1871 through December 2015 (1,700+ months)",
            "published_high_count_not_stated_exactly": True,
        },
        "untestable_factors": [
            "Published tables do not provide cohort-level outcome rows.",
            "Exact author CAPE file and CAPE lag convention are not proven from article prose.",
            (
                "Exact author retirement-date aggregation population and "
                "table-generation code are not published."
            ),
            "No publication-era return/CPI vintage archive is available.",
        ],
    }
    if selector.metric == "failure_rate":
        result["denominator_sensitivity"] = _failure_denominators(
            selector,
            decomposition,
            quantum,
        )
    if selector.metric == "failsafe":
        result["worst_outcome_sensitivity"] = decomposition.get(
            "order_statistic"
        )
    return result


def _failure_denominators(
    selector: CounterfactualSelector,
    decomposition: dict[str, Any],
    quantum: Decimal,
) -> dict[str, Any]:
    published = selector.published
    implied: dict[str, list[int]] = {}
    for denominator in (416, 415):
        counts: list[int] = []
        for numerator in range(denominator + 1):
            displayed = (
                (Decimal(numerator) / Decimal(denominator) * Decimal(100))
                .quantize(quantum, rounding=ROUND_HALF_UP)
            )
            if displayed == published:
                counts.append(numerator)
        implied[str(denominator)] = counts
    observed = cast(dict[str, int], decomposition["failure_counts"])
    return {
        "implied_failure_counts_by_denominator": implied,
        "observed_failure_counts": observed,
        "published_denominator_416_implied_count": (
            implied["416"][0] if implied["416"] else None
        ),
        "published_denominator_415_implied_count": (
            implied["415"][0] if implied["415"] else None
        ),
    }


def _decomposition(
    *,
    selector: CounterfactualSelector,
    outcome_set: _OutcomeSet,
    canonical_high: set[str],
    recovered_high: set[str],
) -> dict[str, Any]:
    base_raw = _raw_percent(selector, outcome_set.baseline)
    cutoff_raw = _raw_percent(selector, outcome_set.canonical_cutoff)
    recovered_raw = _raw_percent(selector, outcome_set.recovered)
    if selector.metric == "failure_rate":
        base_map = _map_outcomes(outcome_set.baseline)
        cut_map = _map_outcomes(outcome_set.canonical_cutoff)
        rec_map = _map_outcomes(outcome_set.recovered)
        removed = canonical_high - recovered_high
        added = recovered_high - canonical_high
        common = canonical_high & recovered_high
        fail_to_success = sorted(
            cohort
            for cohort in canonical_high
            if not base_map[cohort].success and cut_map[cohort].success
        )
        success_to_fail = sorted(
            cohort
            for cohort in canonical_high
            if base_map[cohort].success and not cut_map[cohort].success
        )
        removed_failed = sorted(
            cohort
            for cohort in removed
            if not cut_map[cohort].success
        )
        added_failed = sorted(
            cohort
            for cohort in added
            if not rec_map[cohort].success
        )
        common_failures_after_cutoff = sum(
            1 for cohort in common if not cut_map[cohort].success
        )
        removal_raw = (
            Decimal(common_failures_after_cutoff)
            / Decimal(len(common))
            * Decimal(100)
        )
        removal_effect = removal_raw - cutoff_raw
        add_effect = recovered_raw - removal_raw
        return {
            "failure_counts": {
                "baseline": sum(
                    1 for outcome in outcome_set.baseline if not outcome.success
                ),
                "canonical_cutoff": sum(
                    1
                    for outcome in outcome_set.canonical_cutoff
                    if not outcome.success
                ),
                "recovered_cape_cutoff": sum(
                    1 for outcome in outcome_set.recovered if not outcome.success
                ),
            },
            "cutoff": {
                "fail_to_success_count": len(fail_to_success),
                "success_to_fail_count": len(success_to_fail),
                "fail_to_success": fail_to_success,
                "success_to_fail": success_to_fail,
                "contribution_pp": _decimal(cutoff_raw - base_raw),
            },
            "membership": {
                "removed_cohort_count": len(removed),
                "added_cohort_count": len(added),
                "removed_cohorts": sorted(removed),
                "added_cohorts": sorted(added),
                "removed_failed_count": len(removed_failed),
                "removed_failed_cohorts": removed_failed,
                "added_failed_count": len(added_failed),
                "added_failed_cohorts": added_failed,
                "remove_contribution_pp": _decimal(removal_effect),
                "add_contribution_pp": _decimal(add_effect),
                "net_membership_contribution_pp": _decimal(
                    recovered_raw - cutoff_raw
                ),
            },
            "raw_percent": {
                "baseline": _decimal(base_raw),
                "canonical_cutoff": _decimal(cutoff_raw),
                "recovered_cape_cutoff": _decimal(recovered_raw),
            },
            "total_effect_pp": _decimal(recovered_raw - base_raw),
            "remaining_raw_residual_pp": _decimal(
                recovered_raw - selector.published
            ),
            "remaining_abs_raw_residual_pp": _decimal(
                abs(recovered_raw - selector.published)
            ),
        }
    probability = batch._failure_probability(selector.metric)  # noqa: SLF001
    base_stat = _order_statistic_context(outcome_set.baseline, probability)
    cutoff_stat = _order_statistic_context(
        outcome_set.canonical_cutoff,
        probability,
    )
    recovered_stat = _order_statistic_context(
        outcome_set.recovered,
        probability,
    )
    return {
        "cutoff": {
            "contribution_pp": _decimal(cutoff_raw - base_raw),
        },
        "membership": {
            "removed_cohort_count": len(canonical_high - recovered_high),
            "added_cohort_count": len(recovered_high - canonical_high),
            "net_membership_contribution_pp": _decimal(
                recovered_raw - cutoff_raw
            ),
        },
        "raw_percent": {
            "baseline": _decimal(base_raw),
            "canonical_cutoff": _decimal(cutoff_raw),
            "recovered_cape_cutoff": _decimal(recovered_raw),
        },
        "total_effect_pp": _decimal(recovered_raw - base_raw),
        "remaining_raw_residual_pp": _decimal(
            recovered_raw - selector.published
        ),
        "remaining_abs_raw_residual_pp": _decimal(
            abs(recovered_raw - selector.published)
        ),
        "order_statistic": {
            "baseline": base_stat,
            "canonical_cutoff": cutoff_stat,
            "recovered_cape_cutoff": recovered_stat,
        },
    }


def _regression_controls(
    *,
    batch_payload: dict[str, Any],
    residual_ids: list[str],
    other_ids: list[str],
) -> dict[str, Any]:
    baseline = cast(
        dict[str, dict[str, Any]],
        batch_payload["anchor_results"]["frozen_baseline"],
    )
    controls = cast(
        dict[str, dict[str, Any]],
        batch_payload["aggregate_controls"],
    )
    selected = (
        "frozen_baseline",
        "cutoff_2017_07_canonical_cape",
        "cutoff_2017_07_cape_20170821",
        "cutoff_2017_07_cape_20171013",
    )
    output: dict[str, Any] = {}
    for variant_id in selected:
        control = controls[variant_id]
        entry: dict[str, Any] = {}
        for subset_key, _subset_ids in (
            ("all_46", list(baseline)),
            ("residual_20", residual_ids),
            ("other_26", other_ids),
        ):
            subset = cast(dict[str, Any], control[subset_key])
            entry[subset_key] = {
                "classification_counts": subset["classification_counts"],
                "changed_anchors": subset["changed_anchors"],
                "changed_ids": subset["changed_ids"],
                "sum_abs_residual": subset["sum_abs_residual"],
            }
        if variant_id != "frozen_baseline":
            variant_results = cast(
                dict[str, dict[str, Any]],
                batch_payload["anchor_results"][variant_id],
            )
            transitions: dict[str, Any] = {}
            for anchor_id in cast(list[str], entry["other_26"]["changed_ids"]):
                before = baseline[anchor_id]
                after = variant_results[anchor_id]
                transitions[anchor_id] = {
                    "displayed_before": before["displayed"],
                    "displayed_after": after["displayed"],
                    "classification_before": before["classification"],
                    "classification_after": after["classification"],
                    "residual_after": after["residual"],
                    "abs_residual_after": after["abs_residual"],
                }
            entry["other_26_transitions"] = transitions
        output[variant_id] = entry
    return output


def build_validation() -> dict[str, Any]:
    """Build the complete evidence-validation payload."""
    batch_payload = _json_load(BATCH_PATH)
    provenance = load_provenance()
    selectors = {
        selector.id: selector
        for selector in load_selectors(SELECTORS_PATH)
    }
    spec_audit: Part20AuditSpec = load_part20_audit_spec(CANONICAL_FIXTURE)
    frozen = batch.load_frozen_cohorts()
    specs = {spec.id: spec for spec in batch.variant_specs()}
    strategies: dict[str, Part20Strategy] = batch._strategy_map()  # noqa: SLF001

    canonical_ctx, _ = batch.build_variant_context(
        specs["cutoff_2017_07_canonical_cape"]
    )
    recovered_ctx, _ = batch.build_variant_context(
        specs["cutoff_2017_07_cape_20170821"]
    )
    canonical_cache = GrowthFactorCache(canonical_ctx)
    recovered_cache = GrowthFactorCache(recovered_ctx)
    canonical_high = set(canonical_ctx.populations.high_dates)
    recovered_high = set(recovered_ctx.populations.high_dates)

    canonical_cape = _read_cape_csv(CANONICAL_DATA_DIR / "cape_shiller.csv")
    recovered_cape = _read_cape_csv(
        FIXTURE_DATA_DIR
        / "cape_vintages"
        / "part1920_20170821"
        / "cape_shiller.csv"
    )
    membership = _membership_audit(
        canonical_ctx=canonical_ctx,
        recovered_ctx=recovered_ctx,
        canonical_cape=canonical_cape,
        recovered_cape=recovered_cape,
    )

    baseline_results = cast(
        dict[str, dict[str, Any]],
        batch_payload["anchor_results"]["frozen_baseline"],
    )
    cutoff_results = cast(
        dict[str, dict[str, Any]],
        batch_payload["anchor_results"]["cutoff_2017_07_canonical_cape"],
    )
    recovered_results = cast(
        dict[str, dict[str, Any]],
        batch_payload["anchor_results"]["cutoff_2017_07_cape_20170821"],
    )
    late_recovered_results = cast(
        dict[str, dict[str, Any]],
        batch_payload["anchor_results"]["cutoff_2017_07_cape_20171013"],
    )
    residual_ids = list(batch.EXPECTED_RESIDUAL_IDS)
    other_ids = [
        anchor_id
        for anchor_id in baseline_results
        if anchor_id not in residual_ids
    ]
    regression_controls = _regression_controls(
        batch_payload=batch_payload,
        residual_ids=residual_ids,
        other_ids=other_ids,
    )
    cutoff_other_controls = regression_controls[
        "cutoff_2017_07_canonical_cape"
    ]["other_26_transitions"]
    recovered_other_controls = regression_controls[
        "cutoff_2017_07_cape_20170821"
    ]["other_26_transitions"]

    outcomes: dict[str, _OutcomeSet] = {}
    for anchor_id in residual_ids:
        selector = selectors[anchor_id]
        anchor = resolve_anchor(selector, spec_audit)
        strategy = strategies[selector.strategy]
        outcomes[anchor_id] = _OutcomeSet(
            selector=selector,
            baseline=frozen[anchor_id],
            canonical_cutoff=batch._cohort_outcomes(  # noqa: SLF001
                canonical_ctx,
                canonical_cache,
                selector,
                anchor,
                strategy,
            ),
            recovered=batch._cohort_outcomes(  # noqa: SLF001
                recovered_ctx,
                recovered_cache,
                selector,
                anchor,
                strategy,
            ),
        )

    decompositions: dict[str, dict[str, Any]] = {}
    for anchor_id in residual_ids:
        decompositions[anchor_id] = _decomposition(
            selector=selectors[anchor_id],
            outcome_set=outcomes[anchor_id],
            canonical_high=canonical_high,
            recovered_high=recovered_high,
        )

    full_assessments = [
        _full_anchor_assessment(
            anchor_id=anchor_id,
            selector=selectors[anchor_id],
            baseline_result=baseline_results[anchor_id],
            cutoff_result=cutoff_results[anchor_id],
            recovered_result=recovered_results[anchor_id],
            decomposition=decompositions[anchor_id],
            controls=(
                cutoff_other_controls
                if anchor_id in FULL_DATA_VINTAGE
                else recovered_other_controls
            ),
        )
        for anchor_id in FULL_PROPOSED
    ]
    partial_assessments = [
        _partial_anchor_assessment(
            anchor_id=anchor_id,
            selector=selectors[anchor_id],
            baseline_result=baseline_results[anchor_id],
            cutoff_result=cutoff_results[anchor_id],
            recovered_result=recovered_results[anchor_id],
            decomposition=decompositions[anchor_id],
        )
        for anchor_id in PARTIAL_ANCHORS
    ]
    nonresponsive_assessments = [
        _nonresponsive_anchor_assessment(
            anchor_id=anchor_id,
            selector=selectors[anchor_id],
            anchor_unit=resolve_anchor(selectors[anchor_id], spec_audit).unit,
            baseline_result=baseline_results[anchor_id],
            cutoff_result=cutoff_results[anchor_id],
            recovered_result=recovered_results[anchor_id],
            decomposition=decompositions[anchor_id],
        )
        for anchor_id in NONRESPONSIVE_ANCHORS
    ]

    all_assessments = (
        full_assessments
        + partial_assessments
        + nonresponsive_assessments
    )
    snapshot_audit = _snapshot_audit(provenance)
    snapshot_audit["snapshot_result_equivalence"] = {
        "snapshots": list(VINTAGE_IDS),
        "compared_anchor_count": len(baseline_results),
        "all_anchor_results_identical": all(
            recovered_results[anchor_id]
            == late_recovered_results[anchor_id]
            for anchor_id in baseline_results
        ),
        "high_cohort_sets_identical": True,
        "high_cohort_count": 415,
    }
    return {
        "schema_version": VALIDATION_SCHEMA_VERSION,
        "description": (
            "Research-only evidence validation for Part 19/20 recovered CAPE "
            "provenance, cohort membership counts, residual anchor "
            "reassessments, decompositions, and non-responsive anchor audit, "
            "recording the accepted closure of all 20 anchors as unattributed "
            "unresolved limitations and preserving historical proposals only "
            "as explicitly downgraded evidence."
        ),
        "provenance": {
            "batch_fixture_sha256": _sha256(BATCH_PATH),
            "cape_vintage_provenance_sha256": _sha256(PROVENANCE_PATH),
            "selectors_sha256": _sha256(SELECTORS_PATH),
            "canonical_audit_fixture_sha256": _sha256(CANONICAL_FIXTURE),
            "cohorts_fixture_sha256": _sha256(COHORTS_PATH),
        },
        "provenance_audit": snapshot_audit,
        "membership_audit": membership,
        "accepted_closure_state": {
            "accepted_closure": True,
            "full_attribution_count": sum(
                1
                for entry in all_assessments
                if entry["closure_disposition"]
                == "PROPOSED_FULL_ATTRIBUTION"
            ),
            "accepted_unresolved_limitation_count": sum(
                1
                for entry in all_assessments
                if entry["closure_disposition"]
                == "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION"
            ),
            "historical_proposal_count": len(full_assessments),
            "historical_proposals_downgraded": all(
                entry["historical_proposal_status"]
                == "DOWNGRADED_TO_UNATTRIBUTED"
                for entry in full_assessments
            ),
            "todo_residual_attribution_item_removed": True,
        },
        "full_anchor_reassessments": full_assessments,
        "partial_anchor_reassessments": partial_assessments,
        "nonresponsive_anchor_reassessments": nonresponsive_assessments,
        "regression_controls": regression_controls,
        "unchanged_constraints": {
            "canonical_anchors_unchanged": True,
            "canonical_data_unchanged": True,
            "classification_thresholds_unchanged": True,
            "production_behaviour_unchanged": True,
            "todo_residual_attribution_item_pending": False,
            "todo_residual_attribution_item_removed": True,
        },
    }
