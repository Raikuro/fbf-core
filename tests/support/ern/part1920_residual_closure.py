"""Accepted closure-evidence ledger for the Part 19/20 residual investigation.

This research-only module consolidates the frozen controlled-comparison evidence,
the primary-source methodology review, and the accepted disposition of all twenty
residual anchors as unattributed unresolved limitations. It does not change
canonical anchors, data, acceptance rules, or production behaviour.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, cast

from tests.support.ern import (
    part1920_residual_batch as batch,
    part1920_residual_validation as validation,
)
from tests.support.ern.constants import FIXTURE_DATA_DIR
from tests.support.ern.part20_market_first_counterfactual import (
    CounterfactualSelector,
    load_selectors,
)
from tests.support.ern.part1920_cape_vintage import PROVENANCE_PATH

CLOSURE_SCHEMA_VERSION = 1
VALIDATION_PATH = (
    FIXTURE_DATA_DIR / "part1920_residual_validation_batch.json"
)
BATCH_PATH = validation.BATCH_PATH
SELECTORS_PATH = validation.SELECTORS_PATH
CANONICAL_FIXTURE = validation.CANONICAL_FIXTURE
COHORTS_PATH = validation.COHORTS_PATH
SOURCE_REVIEW_DATE = "2026-12-24"
ACCEPTANCE_DATE = "2026-12-24"

ALLOWED_CATEGORIES = (
    "DATA_VINTAGE_DIFFERENCE",
    "METHODOLOGY_DIFFERENCE",
    "IMPLEMENTATION_DEFECT",
    "EXPLAINED_COMBINED_EFFECT",
    "UNATTRIBUTED",
)
DOWNGRADED_ANCHORS = ("C02", "C08", "C11", "C12", "C15", "C23")
PARTIAL_ANCHORS = validation.PARTIAL_ANCHORS
NONRESPONSIVE_ANCHORS = validation.NONRESPONSIVE_ANCHORS
RESIDUAL_ANCHORS = tuple(batch.EXPECTED_RESIDUAL_IDS)

_SAME_MONTH_CAPE_DIAGNOSTIC: dict[str, Any] = {
    "prior_month_high_counts": {
        "canonical": 416,
        "recovered": 415,
    },
    "same_month_high_counts": {
        "canonical": 417,
        "recovered": 416,
    },
    "cutoff_recovered_displayed_results": {
        "A03": "3.47",
        "C02": "26.2",
        "C08": "11.5",
        "C11": "0.7",
        "C12": "13.9",
        "C15": "27.4",
    },
    "interpretation": (
        "Diagnostic only under the 2017-07 cutoff/recovered-CAPE contexts. "
        "These display results are not proposed replacement anchors and do not "
        "establish the author's CAPE-lag or projection convention."
    ),
}

_SOURCE_REVIEW: dict[str, Any] = {
    "retrieved_date": SOURCE_REVIEW_DATE,
    "sources": {
        "part_1": {
            "url": (
                "https://earlyretirementnow.com/2016/12/07/"
                "the-ultimate-guide-to-safe-withdrawal-rates-part-1-intro/"
            ),
            "published": "2016-12-07",
            "quotes": {
                "data_window": (
                    "We use monthly total return data (including dividends/interest) "
                    "for the S&P500 and 10-year Treasury Bonds from January 1871 to "
                    "September 2016."
                ),
                "fee": (
                    "We assume that the portfolio is subject to a 0.05% drag from "
                    "fees for low-cost mutual funds."
                ),
                "projection": (
                    "We extrapolate past the current history and append equity and "
                    "bond returns after September 2016. To this end, we assume "
                    "long-term average returns for equities going forward (about "
                    "6.6% real p.a.). For bonds, we assume a low real return over "
                    "the first 10 years: only 0% real p.a. ... After the initial 10 "
                    "years, bonds too will return their long-term average of 2.6% "
                    "real per year."
                ),
                "cohort_count": (
                    "1739 possible retirement start dates between February 1, "
                    "1871, and December 1, 2016."
                ),
            },
        },
        "part_8": {
            "url": (
                "https://earlyretirementnow.com/2017/02/01/"
                "the-ultimate-guide-to-safe-withdrawal-rates-part-8-technical-appendix/"
            ),
            "published": "2017-02-01",
            "quotes": {
                "cohort_count": (
                    "For 1,700+ retirement cohorts (starting between 1871 and 2015)!"
                ),
            },
        },
        "part_19": {
            "url": (
                "https://earlyretirementnow.com/2017/09/13/"
                "the-ultimate-guide-to-safe-withdrawal-rates-part-19-equity-glidepaths/"
            ),
            "published": "2017-09-13",
            "author_comment": {
                "date": "2024-10-13",
                "quote": (
                    "The Glidepath simulations in Part 19 and 20 were done with "
                    "Matlab. I will not share the code at this point."
                ),
                "context": (
                    "Author reply to a reader asking whether the analysis was "
                    "performed programmatically."
                ),
            },
            "quotes": {
                "data_window": "Monthly data from January 1871 to July 2017.",
                "retirement_window": (
                    "Retirement dates from January 1871 to December 2015 (with "
                    "extrapolations using conservative return forecasts for bonds "
                    "and stocks beyond July 2017)."
                ),
                "cohort_count": (
                    "For each of the 1,700+ cohorts, we calculate the safe "
                    "withdrawal rate, i.e., the initial withdrawal percentage that "
                    "exactly achieves the final target value after 60 years."
                ),
                "failsafe": (
                    "In the table below, I calculate the failsafe SWR, i.e., the "
                    "minimum historical safe withdrawal rate (60-year horizon, 0% "
                    "final value), as well as some other percentages (1st "
                    "percentile, 5th, 10th and 25th)."
                ),
                "percentile_example": (
                    "For example for the 80% fixed equity allocation, the absolute "
                    "lowest historical SWR would have been 3.14%. A 3.43% initial "
                    "SWR would have failed 1% of the time, 3.59% would have failed "
                    "5% of the time, 3.86% would have failed 10% of the time and "
                    "4.48% would have failed 25% of the time."
                ),
                "cape_population": (
                    "The right part of the table is for those months when the "
                    "Shiller CAPE ratio is above 20."
                ),
            },
        },
        "part_20": {
            "url": (
                "https://earlyretirementnow.com/2017/09/20/"
                "the-ultimate-guide-to-safe-withdrawal-rates-part-20-more-thoughts-on-equity-glidepaths/"
            ),
            "published": "2017-09-20",
            "quotes": {
                "cape_split": (
                    "Instead of high CAPE vs. all CAPE scenarios, I split the "
                    "percentile stats into high CAPE (>20) and low CAPE (<=20)."
                ),
                "cape_population": (
                    "Conditional on CAPE>20 at the start of the retirement. ... "
                    "Monthly data 1/1871-12/2015."
                ),
                "midpoint_guidance": (
                    "If you want the 2% and 4% SWR percentiles you simply take the "
                    "midpoints!"
                ),
            },
        },
    },
    "findings": {
        "cohort_population": {
            "article_statements": (
                "Part 1 says 1739 start dates between February 1, 1871 and "
                "December 1, 2016; Part 8 says 1,700+ cohorts starting between "
                "1871 and 2015; Part 19 says retirement dates from January 1871 "
                "to December 2015 and 1,700+ cohorts."
            ),
            "reconciliation": (
                "January 1871 through December 2015 contains 1740 calendar months. "
                "The workbook and executable FBF population begin at 1871-02, "
                "giving 1739 cohorts because the canonical return series starts "
                "in February 1871. Part 1's December 2016 endpoint is inconsistent "
                "with its 1739 count and with the workbook's December 2015 end."
            ),
            "limits": (
                "Article prose does not state an exact HIGH-CAPE count, an exact "
                "cohort ledger, or an explicit reason for excluding January 1871."
            ),
        },
        "return_cpi_coverage": {
            "article_statement": (
                "Part 1 uses monthly S&P 500 and 10-year Treasury total returns "
                "and monthly CPI through September 2016; Part 19 states monthly "
                "data through July 2017 and extrapolations beyond July 2017."
            ),
            "conversion": (
                "Part 1 states that monthly returns and monthly CPI inflation are "
                "translated into monthly real returns; withdrawals are CPI-adjusted."
            ),
            "limits": (
                "No article identifies a downloadable return or CPI file vintage, "
                "and the exact publication-era return/CPI vintages are unavailable."
            ),
        },
        "percentile_failsafe_calculation": {
            "failsafe_definition": (
                "Part 19 explicitly defines failsafe as the minimum historical safe "
                "withdrawal rate for the stated horizon and final-value target."
            ),
            "percentile_definition": (
                "Part 19 defines percentiles by failure frequency: an initial SWR "
                "of 3.43% fails 1% of the time, 3.59% fails 5% of the time, and so "
                "on. This is the inverse empirical failure-rate / order-statistic "
                "semantics implemented by the canonical aggregation."
            ),
            "limits": (
                "The article does not specify the finite-sample order-statistic "
                "index rule, interpolation, or tie-breaking algorithm. Part 20's "
                "midpoint sentence is reporting guidance for omitted table "
                "columns, not a defined quantile algorithm."
            ),
        },
        "table_rounding_and_tie_conventions": {
            "observed_precision": (
                "Failure-rate tables display one decimal place; failsafe SWR "
                "tables display two decimal places."
            ),
            "limits": (
                "The articles do not specify half-even versus half-up rounding or "
                "any other tie rule. Baseline diagnostic half-up rounding changes "
                "no displayed anchor; linear percentile interpolation changes only "
                "A03 and does not resolve its residual."
            ),
        },
        "author_implementation": {
            "source": "Part 19 author comment dated 2024-10-13.",
            "statement": (
                "The Glidepath simulations in Part 19 and 20 were done with "
                "Matlab. I will not share the code at this point."
            ),
            "limit": (
                "The publication-era simulation and table-generation code is "
                "unavailable, so the author's cohort rows, projection "
                "construction, CAPE lag, and aggregation implementation cannot "
                "be inspected."
            ),
        },
        "forward_projection": {
            "article_statement": (
                "Part 19 states only 'conservative return forecasts for bonds and "
                "stocks beyond July 2017'; Part 20 does not state numerical forward "
                "assumptions."
            ),
            "related_earlier_statement": (
                "Part 1 documents 2016-era projections of about 6.6% real equity, "
                "0% real bonds for ten years then 2.6% real bonds. That statement "
                "is tied to September 2016, not Part 19/20's July 2017 cutoff."
            ),
            "limits": (
                "The Part 19/20 numerical projection assumptions, phase lengths, "
                "and any volatility treatment are not published. Cutoff-sensitive "
                "controlled comparisons therefore hold canonical projection fixed "
                "and cannot establish the author's exact forward construction."
            ),
        },
        "cape_conditioning": {
            "threshold": "HIGH is CAPE > 20; LOW is CAPE <= 20.",
            "lag_limit": (
                "Article prose says CAPE at the start of retirement but does not "
                "establish prior-month versus same-month CAPE conditioning; "
                "prior-month CAPE is the project workbook convention."
            ),
            "same_month_diagnostic": _SAME_MONTH_CAPE_DIAGNOSTIC,
        },
    },
    "unavailable_primary_material": [
        "Author Matlab simulation/table-generation code and cohort outcome rows.",
        "Exact Shiller CAPE file downloaded by the author.",
        "Exact publication-era return and CPI file vintages.",
        "Part 19/20 numerical forward-projection parameters.",
        "Exact HIGH-CAPE retirement-date population count.",
    ],
}

_CATEGORY_DEFINITIONS: dict[str, str] = {
    "DATA_VINTAGE_DIFFERENCE": (
        "A historical-data coverage or source-vintage difference relative to the "
        "publication-era inputs. The mechanism field must distinguish historical "
        "data cutoff/coverage from historical CAPE revision/vintage; this category "
        "is not a generic label for every cutoff-sensitive result."
    ),
    "METHODOLOGY_DIFFERENCE": (
        "A documented or demonstrably necessary calculation or convention "
        "difference, such as a source-specified conditioning, aggregation, or "
        "projection rule, that is not an implementation defect."
    ),
    "IMPLEMENTATION_DEFECT": (
        "A deviation from documented intended behaviour in the implementation "
        "itself, supported by independent defect evidence."
    ),
    "EXPLAINED_COMBINED_EFFECT": (
        "At least two separately evidenced source-supported mechanisms are both "
        "required for the final displayed result."
    ),
    "UNATTRIBUTED": (
        "No source-supported complete causal explanation is established, or the "
        "remaining discrepancy lacks the evidence needed for attribution."
    ),
}

_DOWNGRADED_DETAILS: dict[str, dict[str, Any]] = {
    "C02": {
        "previous_proposal": "EXPLAINED_COMBINED_EFFECT",
        "previous_mechanism": (
            "historical_data_cutoff_plus_cape_vintage_membership"
        ),
        "conditional_components": (
            "historical_data_cutoff",
            "cape_vintage_membership",
        ),
        "rationale": (
            "The 2017-07 cutoff moves 23 cohorts from success to failure, and "
            "recovered CAPE membership removes one failed cohort, reproducing "
            "published 26.5 only while holding canonical forward projection and "
            "prior-month CAPE fixed. Same-month CAPE gives 26.2 and the Part 3 "
            "projection gives 23.1, so the match is conditional on unestablished "
            "conventions and is downgraded to UNATTRIBUTED."
        ),
    },
    "C08": {
        "previous_proposal": "EXPLAINED_COMBINED_EFFECT",
        "previous_mechanism": (
            "historical_data_cutoff_plus_cape_vintage_denominator"
        ),
        "conditional_components": (
            "historical_data_cutoff",
            "cape_vintage_membership",
        ),
        "rationale": (
            "The cutoff moves 20 cohorts from success to failure, and recovered "
            "CAPE membership changes the denominator to 415, reproducing published "
            "11.6 only while holding canonical forward projection and prior-month "
            "CAPE fixed. Same-month CAPE gives 11.5 and the Part 3 projection "
            "gives 7.5, so the match is conditional on unestablished conventions "
            "and is downgraded to UNATTRIBUTED."
        ),
    },
    "C11": {
        "previous_proposal": "DATA_VINTAGE_DIFFERENCE",
        "previous_mechanism": "historical_data_cutoff_coverage_only",
        "conditional_components": ("historical_data_cutoff",),
        "rationale": (
            "The 2017-07 cutoff reproduces the 1.0 display under canonical forward "
            "projection and prior-month CAPE, with recovered CAPE adding no failed "
            "cohorts. The Part 3 projection restores the baseline 0.7 display and "
            "the same-month CAPE diagnostic also gives 0.7. Because neither the "
            "projection nor CAPE lag is established by the article, the match is "
            "conditional and the prior cutoff-only category is downgraded to "
            "UNATTRIBUTED."
        ),
    },
    "C12": {
        "previous_proposal": "EXPLAINED_COMBINED_EFFECT",
        "previous_mechanism": (
            "historical_data_cutoff_plus_cape_vintage_denominator"
        ),
        "conditional_components": (
            "historical_data_cutoff",
            "cape_vintage_membership",
        ),
        "rationale": (
            "The cutoff moves four cohorts from success to failure, and recovered "
            "CAPE membership changes the denominator to 415, reproducing published "
            "14.0 only while holding canonical forward projection and prior-month "
            "CAPE fixed. Same-month CAPE gives 13.9 and the Part 3 projection "
            "gives 13.7, so the match is conditional on unestablished conventions "
            "and is downgraded to UNATTRIBUTED."
        ),
    },
    "C15": {
        "previous_proposal": "EXPLAINED_COMBINED_EFFECT",
        "previous_mechanism": (
            "historical_data_cutoff_plus_cape_vintage_failed_membership"
        ),
        "conditional_components": (
            "historical_data_cutoff",
            "cape_vintage_membership",
        ),
        "rationale": (
            "The cutoff moves two cohorts from success to failure, and recovered "
            "CAPE membership removes two failed cohorts and adds one, reproducing "
            "published 27.0 only while holding canonical forward projection and "
            "prior-month CAPE fixed. Same-month CAPE gives 27.4 and the Part 3 "
            "projection gives 27.2, so the match is conditional on unestablished "
            "conventions and is downgraded to UNATTRIBUTED."
        ),
    },
    "C23": {
        "previous_proposal": "DATA_VINTAGE_DIFFERENCE",
        "previous_mechanism": "historical_data_cutoff_coverage_only",
        "conditional_components": ("historical_data_cutoff",),
        "rationale": (
            "The 2017-07 cutoff reproduces published 4.6 with canonical or "
            "recovered CAPE under canonical forward projection and prior-month "
            "CAPE, with no failed-cohort membership change. The Part 3 projection "
            "restores the baseline 3.8 display, and the article does not establish "
            "the projection or CAPE-lag conventions. The match is conditional and "
            "the prior cutoff-only category is downgraded to UNATTRIBUTED."
        ),
    },
}

_PARTIAL_DETAILS: dict[str, str] = {
    "A03": (
        "Cutoff shifts the fifth-percentile order statistic and raw value but "
        "overshoots the published 3.47; remaining raw gap is -0.009062 pp."
    ),
    "C01": (
        "Cutoff raises the failure rate by 2.403846 pp and membership adds "
        "0.021432 pp, but 0.515663 pp remains unexplained."
    ),
    "C04": (
        "Cutoff raises the failure rate by 3.365385 pp and membership adds "
        "0.019694 pp, but 0.992771 pp remains unexplained."
    ),
    "C05": (
        "Cutoff raises the failure rate by 5.288462 pp and membership adds "
        "0.064296 pp, but 0.246988 pp remains unexplained."
    ),
    "C07": (
        "Cutoff raises the failure rate by 2.163462 pp and membership adds "
        "0.011585 pp, but 0.719277 pp remains unexplained."
    ),
    "C09": (
        "Cutoff raises the failure rate by 3.365385 pp and membership adds "
        "0.056766 pp, but 0.214458 pp remains unexplained."
    ),
    "C10": (
        "Cutoff raises the failure rate by 3.365385 pp and membership removes "
        "0.159291 pp, leaving 0.234940 pp unexplained."
    ),
    "C16": (
        "Cutoff moves ten cohorts to success and five to failure for a "
        "-1.201923 pp change; recovered membership removes four failed cohorts "
        "and adds three failed cohorts for -0.159291 pp, leaving 1.234940 pp "
        "unexplained."
    ),
    "C24": (
        "Cutoff raises the failure rate by 2.644231 pp and membership adds "
        "0.031279 pp, but -0.687952 pp remains unexplained."
    ),
}

_NONRESPONSIVE_DETAILS: dict[str, str] = {
    "B03": (
        "Failsafe minimum remains the same cohort under baseline, cutoff, and "
        "recovered CAPE; the -0.047544 pp raw gap is not explained by tested "
        "factors."
    ),
    "C17": (
        "Observed failures remain 23 versus 24 implied by the published 5.8% under "
        "either 416 or 415 denominators; zero cutoff effect and no failed-cohort "
        "membership change."
    ),
    "C19": (
        "Observed failures remain 22 versus 23 implied by the published 5.5% under "
        "either 416 or 415 denominators; zero cutoff effect and no failed-cohort "
        "membership change."
    ),
    "C22": (
        "Observed failures remain 8 versus 7 implied by the published 1.7% under "
        "either 416 or 415 denominators; zero cutoff effect and no failed-cohort "
        "membership change."
    ),
    "D04": (
        "Cutoff changes the worst cohort from 1965-05 to 1965-11 and lowers raw "
        "failsafe from 3.375488% to 3.302002%, but this overshoots the published "
        "3.34% and leaves -0.037998 pp; recovered CAPE adds no change."
    ),
}

_COMMON_LIMITATIONS = (
    "The author states Part 19/20 glidepath simulations were run in Matlab and "
    "the code is not shared.",
    "Author cohort-level rows and table-generation code are unavailable.",
    "The exact publication-era return and CPI file vintages are unavailable.",
    "Part 19/20 do not publish numerical forward-projection assumptions.",
    "The exact author Shiller CAPE file and CAPE-lag implementation are unproven.",
    "Article prose does not establish prior-month versus same-month CAPE "
    "conditioning.",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_load(path: Path) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(path.read_text(encoding="utf-8")),
    )


def _by_id(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {cast(str, entry["anchor_id"]): entry for entry in entries}


def _component_summary(entry: dict[str, Any]) -> dict[str, Any]:
    decomposition = cast(dict[str, Any], entry["decomposition"])
    cutoff = cast(dict[str, Any], decomposition["cutoff"])
    membership = cast(dict[str, Any], decomposition["membership"])
    summary: dict[str, Any] = {
        "cutoff_contribution_pp": cutoff["contribution_pp"],
        "membership_net_contribution_pp": (
            membership["net_membership_contribution_pp"]
        ),
        "total_effect_pp": decomposition["total_effect_pp"],
        "remaining_raw_residual_pp": decomposition["remaining_raw_residual_pp"],
    }
    if "failure_counts" in decomposition:
        summary["failure_counts"] = decomposition["failure_counts"]
        summary["cutoff_fail_to_success_count"] = cutoff[
            "fail_to_success_count"
        ]
        summary["cutoff_success_to_fail_count"] = cutoff[
            "success_to_fail_count"
        ]
        summary["removed_failed_count"] = membership["removed_failed_count"]
        summary["added_failed_count"] = membership["added_failed_count"]
    if "order_statistic" in decomposition:
        order = cast(dict[str, Any], decomposition["order_statistic"])
        summary["worst_cohort_by_variant"] = {
            name: cast(dict[str, Any], value)["cohort"]
            for name, value in order.items()
        }
    return summary


def _anchor_state(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "published": entry["published"],
        "baseline": entry["baseline"],
        "canonical_cutoff": entry["canonical_cutoff"],
        "recovered_cape_cutoff": entry["recovered_cape_cutoff"],
    }


def _downgraded_ledger_entry(
    *,
    anchor_id: str,
    entry: dict[str, Any],
    selector: CounterfactualSelector,
    batch_payload: dict[str, Any],
) -> dict[str, Any]:
    details = _DOWNGRADED_DETAILS[anchor_id]
    decomposition = cast(dict[str, Any], entry["decomposition"])
    membership = cast(dict[str, Any], decomposition["membership"])
    projection_result = cast(
        dict[str, Any],
        cast(
            dict[str, Any],
            batch_payload["anchor_results"]["projection_part3_2016_at_2017_cutoff"],
        )[anchor_id],
    )
    limitations = list(_COMMON_LIMITATIONS)
    limitations.append(
        "Exact reproduction holds canonical forward projection and prior-month "
        "CAPE fixed; Part 19/20 do not establish either convention."
    )
    result: dict[str, Any] = {
        "anchor_id": anchor_id,
        "group": "downgraded",
        "metric": selector.metric,
        "horizon_years": selector.horizon_years,
        "strategy": selector.strategy,
        "closure_disposition": "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION",
        "proposed_category": "UNATTRIBUTED",
        "mechanism": "unresolved_cape_lag_and_projection_conditioning",
        "prior_full_attribution_proposal": {
            "proposed_category": details["previous_proposal"],
            "mechanism": details["previous_mechanism"],
            "conditional_components": list(details["conditional_components"]),
            "status": "DOWNGRADED_TO_UNATTRIBUTED",
        },
        "proposal_status": "ACCEPTED_UNRESOLVED_LIMITATION",
        "requires_user_acceptance": False,
        "state": _anchor_state(entry),
        "component_summary": _component_summary(entry),
        "cutoff_only_display_exact": entry["cutoff_only_display_exact"],
        "cape_membership_required_for_display": entry["requires_cape_membership"],
        "removed_failed_cohort_count": membership["removed_failed_count"],
        "added_failed_cohort_count": membership["added_failed_count"],
        "rationale": details["rationale"],
        "projection_dependency": {
            "part3_2016_projection_at_2017_cutoff": {
                "displayed": projection_result["displayed"],
                "raw_percent": projection_result["raw_percent"],
                "classification": projection_result["classification"],
            },
            "interpretation": (
                "The Part 3 2016 projection is diagnostic for Part 19/20, not a "
                "source-supported Part 19/20 assumption. Its effect shows that "
                "the cutoff-based reproduction depends on unstated publication-era "
                "forward projection and CAPE-lag conventions; it does not "
                "establish a causal attribution."
            ),
        },
        "source_evidence": entry["source_evidence"],
        "other_anchor_regressions": entry["other_anchor_regressions"],
        "unresolved_limitations": limitations,
    }
    if anchor_id in validation.FULL_DATA_VINTAGE:
        result["mechanism_audit"] = _cutoff_mechanism_audit(
            anchor_id=anchor_id,
            entry=entry,
            batch_payload=batch_payload,
        )
    return result


def _cutoff_mechanism_audit(
    *,
    anchor_id: str,
    entry: dict[str, Any],
    batch_payload: dict[str, Any],
) -> dict[str, Any]:
    decomposition = cast(dict[str, Any], entry["decomposition"])
    membership = cast(dict[str, Any], decomposition["membership"])
    cutoff_result = cast(
        dict[str, Any],
        cast(
            dict[str, Any],
            batch_payload["anchor_results"]["cutoff_2017_07_canonical_cape"],
        )[anchor_id],
    )
    recovered_result = cast(
        dict[str, Any],
        cast(
            dict[str, Any],
            batch_payload["anchor_results"]["cutoff_2017_07_cape_20170821"],
        )[anchor_id],
    )
    baseline_result = cast(
        dict[str, Any],
        cast(
            dict[str, Any],
            batch_payload["anchor_results"]["frozen_baseline"],
        )[anchor_id],
    )
    projection_result = cast(
        dict[str, Any],
        cast(
            dict[str, Any],
            batch_payload["anchor_results"]["projection_part3_2016_at_2017_cutoff"],
        )[anchor_id],
    )
    return {
        "anchor_id": anchor_id,
        "previous_proposal": "DATA_VINTAGE_DIFFERENCE",
        "closure_disposition": "UNATTRIBUTED",
        "mechanism_scope": "historical_data_cutoff_coverage_diagnostic_only",
        "not_a_cape_vintage_attribution": True,
        "causal_attribution_established": False,
        "findings": {
            "cutoff_with_canonical_cape_reproduces_displayed_value": (
                cutoff_result["classification"] == "REPRODUCED"
                and cutoff_result["displayed"] == entry["published"]
            ),
            "historical_cape_vintage_required_for_display": False,
            "historical_cape_vintage_changes_raw_value": (
                recovered_result["raw_percent"] != cutoff_result["raw_percent"]
            ),
            "population_or_denominator_change_required_for_display": False,
            "cape_membership_failed_cohort_changes": (
                membership["removed_failed_count"] + membership["added_failed_count"]
            ),
            "methodology_convention_change_required_for_isolated_effect": False,
            "numeric_forward_projection_proven_from_article": False,
            "projection_dependency_observed": (
                projection_result["displayed"] != cutoff_result["displayed"]
            ),
        },
        "variants": {
            "frozen_baseline": {
                "displayed": baseline_result["displayed"],
                "raw_percent": baseline_result["raw_percent"],
            },
            "cutoff_2017_07_canonical_cape": {
                "displayed": cutoff_result["displayed"],
                "raw_percent": cutoff_result["raw_percent"],
            },
            "cutoff_2017_07_cape_20170821": {
                "displayed": recovered_result["displayed"],
                "raw_percent": recovered_result["raw_percent"],
            },
            "projection_part3_2016_at_2017_cutoff": {
                "displayed": projection_result["displayed"],
                "raw_percent": projection_result["raw_percent"],
            },
        },
        "interpretation": (
            "The displayed value is reproduced by the 2017-07 historical cutoff "
            "only while holding canonical forward projection and prior-month CAPE "
            "fixed; recovered CAPE changes no failed-cohort membership or "
            "denominator requirement for the display. The documented Part 3 "
            "projection restores the baseline value, so cutoff/coverage is a "
            "conditioning diagnostic rather than a causal attribution. The "
            "cutoff/coverage mechanism remains distinct from CAPE revision, and "
            "the previous DATA_VINTAGE_DIFFERENCE proposal is downgraded to "
            "UNATTRIBUTED."
        ),
    }


def _partial_ledger_entry(
    *,
    anchor_id: str,
    entry: dict[str, Any],
    selector: CounterfactualSelector,
) -> dict[str, Any]:
    return {
        "anchor_id": anchor_id,
        "group": "partial",
        "metric": selector.metric,
        "horizon_years": selector.horizon_years,
        "strategy": selector.strategy,
        "closure_disposition": "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION",
        "proposed_category": "UNATTRIBUTED",
        "mechanism": "partial_historical_cutoff_only",
        "source_supported_partial_components": ["historical_data_cutoff"],
        "proposal_status": "ACCEPTED_UNRESOLVED_LIMITATION",
        "requires_user_acceptance": False,
        "state": _anchor_state(entry),
        "component_summary": _component_summary(entry),
        "rationale": _PARTIAL_DETAILS[anchor_id],
        "remaining_residual_status": "unexplained_after_source_supported_partial_effect",
        "unresolved_limitations": list(_COMMON_LIMITATIONS),
    }


def _nonresponsive_ledger_entry(
    *,
    anchor_id: str,
    entry: dict[str, Any],
    selector: CounterfactualSelector,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "anchor_id": anchor_id,
        "group": "nonresponsive",
        "metric": selector.metric,
        "horizon_years": selector.horizon_years,
        "strategy": selector.strategy,
        "closure_disposition": "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION",
        "proposed_category": "UNATTRIBUTED",
        "mechanism": "no_source_supported_response",
        "proposal_status": "ACCEPTED_UNRESOLVED_LIMITATION",
        "requires_user_acceptance": False,
        "state": _anchor_state(entry),
        "component_summary": _component_summary(entry),
        "baseline_residual_quanta": entry["baseline"]["residual_quanta"],
        "rationale": _NONRESPONSIVE_DETAILS[anchor_id],
        "threshold_and_membership_sensitivity": entry[
            "threshold_and_membership_sensitivity"
        ],
        "unresolved_limitations": list(_COMMON_LIMITATIONS),
    }
    if "denominator_sensitivity" in entry:
        result["denominator_sensitivity"] = entry["denominator_sensitivity"]
    if "worst_outcome_sensitivity" in entry:
        result["worst_outcome_sensitivity"] = entry[
            "worst_outcome_sensitivity"
        ]
    return result


def _category_counts(entries: list[dict[str, Any]]) -> dict[str, int]:
    counts = dict.fromkeys(ALLOWED_CATEGORIES, 0)
    for entry in entries:
        category = cast(str, entry["proposed_category"])
        counts[category] += 1
    return counts


def build_closure() -> dict[str, Any]:
    """Build the deterministic closure-evidence ledger payload."""
    validation_payload = _json_load(VALIDATION_PATH)
    batch_payload = _json_load(BATCH_PATH)
    selectors = {
        selector.id: selector
        for selector in load_selectors(SELECTORS_PATH)
    }
    downgraded = _by_id(
        cast(list[dict[str, Any]], validation_payload["full_anchor_reassessments"])
    )
    partial = _by_id(
        cast(
            list[dict[str, Any]],
            validation_payload["partial_anchor_reassessments"],
        )
    )
    nonresponsive = _by_id(
        cast(
            list[dict[str, Any]],
            validation_payload["nonresponsive_anchor_reassessments"],
        )
    )

    ledger: list[dict[str, Any]] = []
    for anchor_id in RESIDUAL_ANCHORS:
        selector = selectors[anchor_id]
        if anchor_id in downgraded:
            ledger.append(
                _downgraded_ledger_entry(
                    anchor_id=anchor_id,
                    entry=downgraded[anchor_id],
                    selector=selector,
                    batch_payload=batch_payload,
                )
            )
        elif anchor_id in partial:
            ledger.append(
                _partial_ledger_entry(
                    anchor_id=anchor_id,
                    entry=partial[anchor_id],
                    selector=selector,
                )
            )
        elif anchor_id in nonresponsive:
            ledger.append(
                _nonresponsive_ledger_entry(
                    anchor_id=anchor_id,
                    entry=nonresponsive[anchor_id],
                    selector=selector,
                )
            )
        else:
            raise ValueError(f"missing residual anchor evidence: {anchor_id}")

    mechanism_audit: dict[str, dict[str, Any]] = {}
    for entry in ledger:
        if "mechanism_audit" in entry:
            audit_id = cast(str, entry["anchor_id"])
            mechanism_audit[audit_id] = cast(
                dict[str, Any], entry["mechanism_audit"]
            )
    category_counts = _category_counts(ledger)
    full_count = sum(
        1 for entry in ledger
        if entry["closure_disposition"] == "PROPOSED_FULL_ATTRIBUTION"
    )
    limitation_count = sum(
        1
        for entry in ledger
        if entry["closure_disposition"]
        == "PROPOSED_ACCEPTED_UNRESOLVED_LIMITATION"
    )
    return {
        "schema_version": CLOSURE_SCHEMA_VERSION,
        "description": (
            "Accepted research-only closure-evidence ledger for the twenty "
            "residual Part 19/20 anchors, combining primary-source methodology "
            "review, controlled evidence, independent recomputation, and "
            "accepted unresolved-limitation dispositions."
        ),
        "acceptance_date": ACCEPTANCE_DATE,
        "provenance": {
            "validation_fixture_sha256": _sha256(VALIDATION_PATH),
            "batch_fixture_sha256": _sha256(BATCH_PATH),
            "cape_vintage_provenance_sha256": _sha256(PROVENANCE_PATH),
            "selectors_sha256": _sha256(SELECTORS_PATH),
            "canonical_audit_fixture_sha256": _sha256(CANONICAL_FIXTURE),
            "cohorts_fixture_sha256": _sha256(COHORTS_PATH),
        },
        "primary_source_review": _SOURCE_REVIEW,
        "independent_review": {
            "review_date": ACCEPTANCE_DATE,
            "method": (
                "Independent standalone raw-data recomputation outside the "
                "repository using canonical and recovered inputs."
            ),
            "matched_anchor_count": 20,
            "matched_state_count": 60,
            "raw_precision": "0.000001",
            "all_states_matched": True,
            "mismatch_count": 0,
            "same_month_cape_diagnostic": _SAME_MONTH_CAPE_DIAGNOSTIC,
            "temporary_script_committed": False,
            "conclusion": (
                "All 60 baseline/cutoff/recovered displayed, raw-value, and "
                "residual states matched at 1e-6, establishing arithmetic "
                "reproducibility only. Same-month CAPE yields 417 canonical and "
                "416 recovered HIGH cohorts and changes the listed diagnostic "
                "displays; numerical agreement does not establish the author's "
                "CAPE-lag or projection conventions."
            ),
        },
        "attribution_rules": {
            "allowed_categories": list(ALLOWED_CATEGORIES),
            "category_definitions": _CATEGORY_DEFINITIONS,
            "standard": (
                "Numerical reproduction is necessary but not sufficient. A full "
                "attribution requires a source-supported mechanism and controlled "
                "causal evidence; partial numerical movement is not full "
                "attribution. Missing primary material is recorded as an accepted "
                "limitation only by an explicit review decision."
            ),
            "cutoff_vintage_distinction": (
                "Historical data cutoff/coverage and historical CAPE source "
                "revision/vintage are separate mechanisms and must be recorded "
                "separately."
            ),
        },
        "anchor_closure_ledger": ledger,
        "mechanism_classification_audit": mechanism_audit,
        "closure_summary": {
            "residual_anchor_count": len(ledger),
            "full_attribution_count": full_count,
            "accepted_unresolved_limitation_count": limitation_count,
            "category_counts": category_counts,
            "mechanism_counts": {
                mechanism: sum(
                    1
                    for entry in ledger
                    if entry["mechanism"] == mechanism
                )
                for mechanism in sorted(
                    {cast(str, entry["mechanism"]) for entry in ledger}
                )
            },
            "accepted_closure": True,
            "user_acceptance_recorded": True,
            "pending_user_acceptance": False,
            "todo_item_removed": True,
            "canonical_acceptance_status_unchanged": True,
        },
        "todo_acceptance_review": {
            "item": "Attribute residual historical Part 19/20 anchors",
            "repository_status": "Complete",
            "decision_record": (
                "docs/DECISIONS.md#part-1920-residual-anchor-attribution-closure"
            ),
            "todo_item_retained": False,
            "criteria": [
                {
                    "criterion": (
                        "Residual anchors are individually attributed with "
                        "documented evidence, or a decision records accepted "
                        "unresolved limitations with justification."
                    ),
                    "assessment": "SATISFIED_ACCEPTED_UNRESOLVED_LIMITATIONS",
                    "satisfied": True,
                    "evidence": (
                        "All 20 residual anchors have a closure-ledger entry with "
                        "source review, controlled evidence, accepted limitation "
                        "disposition, and explicit unresolved limitations."
                    ),
                },
                {
                    "criterion": (
                        "Remove this item only after the accepted outcome is "
                        "recorded."
                    ),
                    "assessment": "SATISFIED_TODO_ITEM_REMOVED",
                    "satisfied": True,
                    "evidence": (
                        "The accepted closure decision is recorded in "
                        "docs/DECISIONS.md and the TODO item was removed after "
                        "validation."
                    ),
                },
            ],
            "required_before_removal": [
                "Explicit user acceptance of the per-anchor categories and "
                "documented unresolved limitations.",
                "A durable docs/DECISIONS.md acceptance record.",
                "Removal of the TODO item only after that acceptance is "
                "recorded.",
            ],
        },
        "unchanged_constraints": {
            "canonical_anchors_unchanged": True,
            "canonical_data_unchanged": True,
            "classification_thresholds_unchanged": True,
            "production_behaviour_unchanged": True,
            "todo_residual_attribution_item_removed": True,
        },
    }
