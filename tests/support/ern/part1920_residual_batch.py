"""Research-only controlled comparisons for Part 19/20 residual anchors.

This module builds the next attribution batch without changing canonical data,
production behaviour, acceptance thresholds, or published anchors.  Every
variant changes one documented or diagnostic factor relative to the frozen
46-anchor baseline and records all-anchor results so regressions outside the
20 residual anchors remain visible.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

from fbf.core.datasets.ern import (
    PreparedErnDataset,
    ProjectionConfig,
    prepare_ern_dataset,
)
from fbf.core.research.part20_aggregation import (
    PART20_FAILURE_PROBABILITIES,
    percentile_swrs,
    to_displayed_failure_percent,
    to_displayed_percent,
    unit_quantum,
)
from fbf.core.research.part20_anchors import compare_anchor
from fbf.core.research.part20_audit_spec import (
    AuditAnchor,
    Part20AuditSpec,
    load_part20_audit_spec,
)
from fbf.core.research.part20_pipeline import (
    PART20_SWR_DOMAIN_MIN,
    BisectionCandidate,
    bisect_per_pair,
)
from fbf.core.research.part20_planner import Part20ExecutionContext
from fbf.core.research.part20_strategies import (
    Part20Strategy,
    part20_strategy_universe,
)
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.ern.part20_market_first_counterfactual import (
    CounterfactualSelector,
    GrowthFactorCache,
    load_selectors,
    resolve_anchor,
)
from tests.support.ern.part1920_cape_vintage import (
    build_context_from_cape_dir,
    fixture_dir,
)

SCHEMA_VERSION = 1
REQUIRED_THROUGH = date(2075, 12, 1)
COHORT_START = date(1871, 2, 1)
COHORT_END = date(2015, 12, 1)
CANONICAL_CUTOFF = date(2026, 6, 1)
CANONICAL_CAPE = "canonical"
CAPE_20170821 = "part1920_20170821"
CAPE_20171013 = "part1920_20171013"
PROJECTION_CANONICAL = "canonical_projection"
PROJECTION_PART3_2016 = "part3_2016_projection"
EXPECTED_BASELINE_COUNTS = {
    "REPRODUCED": 23,
    "EXPLAINED DIFFERENCE": 3,
    "UNEXPLAINED DIFFERENCE": 20,
    "CAPABILITY GAP": 0,
}
EXPECTED_RESIDUAL_IDS = (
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
)
_CLASSIFICATION_ORDER = (
    "REPRODUCED",
    "EXPLAINED DIFFERENCE",
    "UNEXPLAINED DIFFERENCE",
    "CAPABILITY GAP",
)
_SOURCE_TABLES = {"A": "Table 02", "B": "Table 03", "C": "Table 04", "D": "Table 06"}
_PROVENANCE_FILES = (
    "cape_shiller.csv",
    "cape_shiller.provenance.json",
    "spx_tr_real.csv",
    "spx_tr_real.provenance.json",
    "bond_10y_tr_real.csv",
    "bond_10y_tr_real.provenance.json",
    "cpi.csv",
    "cpi.provenance.json",
    "ffr.csv",
    "ffr.provenance.json",
)
_MATRIX_PATH = FIXTURE_DATA_DIR / "part1920_residual_attribution_matrix.json"
_SELECTORS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_anchors.yaml"
)
_ARTIFACT_PATH = FIXTURE_DATA_DIR / "part20_market_first_counterfactual.json"
_COHORTS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_cohorts.csv.gz"
)
_CANONICAL_FIXTURE = FIXTURE_DATA_DIR.parent / "ern_part20_e2e_audit.yaml"
_VINTAGE_PROVENANCE = FIXTURE_DATA_DIR / "cape_vintages" / "provenance.json"


@dataclass(frozen=True, slots=True)
class VariantSpec:
    id: str
    family: str
    factor_id: str
    description: str
    source_supported: bool
    support_basis: str
    cutoff: date | None = None
    cape_vintage: str | None = None
    projection: str | None = None
    population_rule: str | None = None
    aggregation_rule: str | None = None


@dataclass(frozen=True, slots=True)
class CohortOutcome:
    cohort: str
    rate: Decimal | None
    success: bool


@dataclass(frozen=True, slots=True)
class VariantAnchorResult:
    anchor_id: str
    displayed: Decimal
    raw_percent: Decimal
    residual: Decimal
    abs_residual: Decimal
    classification: str
    cohort_count: int
    missing_outcomes: int
    delta_vs_baseline: Decimal | None = None


def variant_specs() -> tuple[VariantSpec, ...]:
    return (
        VariantSpec(
            id="cutoff_2017_07_canonical_cape",
            family="historical_cutoff",
            factor_id="historical_cutoff_effects",
            description=(
                "Part 19/20 publication-era 2017-07-01 historical cutoff with "
                "canonical CAPE, canonical projection assumptions, and canonical "
                "HIGH-CAPE population."
            ),
            source_supported=True,
            support_basis=(
                "Primary sources state July 2017 data cutoffs around the Part 19 "
                "and Part 20 publication dates; canonical projection held fixed."
            ),
            cutoff=date(2017, 7, 1),
            cape_vintage=CANONICAL_CAPE,
            projection=PROJECTION_CANONICAL,
        ),
        VariantSpec(
            id="cutoff_2017_07_cape_20170821",
            family="historical_cutoff",
            factor_id="historical_cutoff_effects",
            description=(
                "2017-07-01 historical cutoff with the provenance-backed "
                "2017-08-21 Shiller CAPE vintage, canonical projection, and "
                "recovered HIGH-CAPE membership."
            ),
            source_supported=True,
            support_basis=(
                "Bracketing Wayback Shiller fixture records the stated July 2017 "
                "data cutoff; CAPE vintage provenance is bounded but the exact "
                "author file is not proven identical."
            ),
            cutoff=date(2017, 7, 1),
            cape_vintage=CAPE_20170821,
            projection=PROJECTION_CANONICAL,
        ),
        VariantSpec(
            id="cutoff_2017_07_cape_20171013",
            family="historical_cutoff",
            factor_id="historical_cutoff_effects",
            description=(
                "Sensitivity repeat of the 2017-07-01 cutoff using the later "
                "2017-10-13 bracketing Shiller CAPE fixture."
            ),
            source_supported=True,
            support_basis=(
                "Second bracketing Wayback Shiller fixture around Part 20 "
                "publication; expected to test vintage-bracket robustness."
            ),
            cutoff=date(2017, 7, 1),
            cape_vintage=CAPE_20171013,
            projection=PROJECTION_CANONICAL,
        ),
        VariantSpec(
            id="cutoff_2016_09_canonical_cape",
            family="historical_cutoff",
            factor_id="historical_cutoff_effects",
            description=(
                "Part 3 December-2016 article-era 2016-09-01 historical cutoff "
                "with canonical CAPE and projection; diagnostic coverage check."
            ),
            source_supported=False,
            support_basis=(
                "Documented ERN Part 3 cutoff, but not stated for the Part 19/20 "
                "2017 publications; diagnostic only."
            ),
            cutoff=date(2016, 9, 1),
            cape_vintage=CANONICAL_CAPE,
            projection=PROJECTION_CANONICAL,
        ),
        VariantSpec(
            id="projection_part3_2016_at_2026_cutoff",
            family="projection_sensitivity",
            factor_id="projection_construction",
            description=(
                "Canonical 2026-06 cutoff and population with the documented "
                "Part 3 2016 projection: 6.6% equity throughout, bonds 0% then "
                "2.6%, 120-month phase."
            ),
            source_supported=False,
            support_basis=(
                "Documented ERN Part 3 assumption; Part 19/20 articles do not "
                "state numerical forward assumptions, so this cannot establish "
                "a Part 19/20 methodology attribution."
            ),
            cutoff=CANONICAL_CUTOFF,
            cape_vintage=CANONICAL_CAPE,
            projection=PROJECTION_PART3_2016,
        ),
        VariantSpec(
            id="projection_part3_2016_at_2017_cutoff",
            family="projection_sensitivity",
            factor_id="projection_construction",
            description=(
                "Joint interaction control: 2017-07 publication-era cutoff with "
                "the documented Part 3 2016 projection."
            ),
            source_supported=False,
            support_basis=(
                "Combined diagnostic justified by the individual cutoff and "
                "projection controls; Part 19/20 do not document these forward "
                "assumptions."
            ),
            cutoff=date(2017, 7, 1),
            cape_vintage=CANONICAL_CAPE,
            projection=PROJECTION_PART3_2016,
        ),
        VariantSpec(
            id="population_historical_complete",
            family="population_variants",
            factor_id="cohort_population_definitions",
            description=(
                "Restrict each anchor's HIGH-CAPE population to cohorts whose "
                "full requested horizon ends by the canonical 2026-06 cutoff, "
                "excluding outcomes that depend on projected months."
            ),
            source_supported=False,
            support_basis=(
                "Documented availability rule, but not ERN's published Part 19/20 "
                "population definition; diagnostic population boundary only."
            ),
            population_rule="historical_complete",
        ),
        VariantSpec(
            id="population_cape_observable_1881_plus",
            family="population_variants",
            factor_id="cohort_population_definitions",
            description=(
                "Restrict the HIGH-CAPE population to cohorts starting 1881-02 "
                "or later, where the recovered publication-era CAPE source has "
                "prior-month observations."
            ),
            source_supported=False,
            support_basis=(
                "Source-availability boundary of recovered Shiller archives; the "
                "canonical workbook includes undocumented 1871-1880 CAPE values, "
                "so this is diagnostic rather than a published population rule."
            ),
            population_rule="cape_observable_1881_plus",
        ),
        VariantSpec(
            id="aggregation_percentile_linear_inc",
            family="aggregation_conventions",
            factor_id="aggregation_conventions",
            description=(
                "For percentile anchors, replace the canonical floor(p*n) order "
                "statistic with linear interpolation at rank p*(n-1); failure-rate "
                "anchors are unchanged."
            ),
            source_supported=False,
            support_basis=(
                "Common alternative quantile convention; ERN documents percentiles "
                "but not an interpolation algorithm, so this is a sensitivity "
                "check rather than an established source method."
            ),
            aggregation_rule="percentile_linear_inc",
        ),
        VariantSpec(
            id="aggregation_percentile_nearest_rank",
            family="aggregation_conventions",
            factor_id="aggregation_conventions",
            description=(
                "For percentile anchors, use the one-based nearest-rank boundary "
                "ceil(p*n) instead of floor(p*n); failure-rate anchors are "
                "unchanged."
            ),
            source_supported=False,
            support_basis=(
                "Plausible order-statistic boundary variant; not documented by ERN."
            ),
            aggregation_rule="percentile_nearest_rank",
        ),
        VariantSpec(
            id="aggregation_display_half_up",
            family="aggregation_conventions",
            factor_id="aggregation_conventions",
            description=(
                "Retain canonical raw aggregation and round displayed results with "
                "ROUND_HALF_UP instead of the canonical ROUND_HALF_EVEN."
            ),
            source_supported=False,
            support_basis=(
                "Published articles do not specify tie-breaking at display "
                "quantization; sensitivity check only."
            ),
            aggregation_rule="display_half_up",
        ),
        VariantSpec(
            id="aggregation_drop_missing_outcomes",
            family="aggregation_conventions",
            factor_id="aggregation_conventions",
            description=(
                "Exclude cohorts without a numeric baseline outcome from both the "
                "numerator and denominator; missing outcome count is recorded per "
                "anchor."
            ),
            source_supported=False,
            support_basis=(
                "Standard valid-outcome denominator sensitivity; all canonical "
                "HIGH-CAPE cohorts have evaluated outcomes, so no cohort is expected "
                "to be excluded."
            ),
            aggregation_rule="drop_missing_outcomes",
        ),
        VariantSpec(
            id="aggregation_reverse_cohort_order",
            family="aggregation_conventions",
            factor_id="aggregation_conventions",
            description=(
                "Reverse cohort input order before applying canonical aggregation "
                "to verify order invariance of counts and sorted percentiles."
            ),
            source_supported=False,
            support_basis="Explicit aggregation-order invariance control.",
            aggregation_rule="reverse_cohort_order",
        ),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _add_months(value: date, months: int) -> date:
    total = value.year * 12 + (value.month - 1) + months
    year, month_index = divmod(total, 12)
    return date(year, month_index + 1, 1)


def _projection_config(
    cutoff: date,
    projection_id: str,
) -> ProjectionConfig:
    if projection_id == PROJECTION_CANONICAL:
        return ProjectionConfig(historical_data_cutoff=cutoff)
    if projection_id == PROJECTION_PART3_2016:
        return ProjectionConfig(
            historical_data_cutoff=cutoff,
            phase_months=120,
            equity_annual=Decimal("0.066"),
            equity_annual_after=Decimal("0.066"),
            bond_annual=Decimal("0"),
            bond_annual_after=Decimal("0.026"),
        )
    raise ValueError(f"unknown projection variant {projection_id!r}")


def _cape_dir(cape_vintage: str) -> Path:
    if cape_vintage == CANONICAL_CAPE:
        return CANONICAL_DATA_DIR
    return fixture_dir(cape_vintage)


def prepare_variant_dataset(
    cutoff: date,
    projection_id: str,
) -> PreparedErnDataset:
    return prepare_ern_dataset(
        CANONICAL_DATA_DIR,
        config=_projection_config(cutoff, projection_id),
        required_through=REQUIRED_THROUGH,
    )


def build_variant_context(spec: VariantSpec) -> tuple[Part20ExecutionContext, PreparedErnDataset]:
    if spec.cutoff is None or spec.cape_vintage is None or spec.projection is None:
        raise ValueError(f"{spec.id} is not a context variant")
    prepared = prepare_variant_dataset(spec.cutoff, spec.projection)
    ctx = build_context_from_cape_dir(
        _cape_dir(spec.cape_vintage),
        prepared=prepared,
    )
    return ctx, prepared


def _strategy_map() -> dict[str, Part20Strategy]:
    return {strategy.id: strategy for strategy in part20_strategy_universe()}


def _simulate_baseline(
    growth_factors: NDArray[np.float64],
    initial_value: float,
    withdrawal_monthly: float,
    final_value_target: float,
) -> tuple[float, bool]:
    value = initial_value
    for growth in growth_factors:
        if value < withdrawal_monthly:
            return 0.0, False
        value = (value - withdrawal_monthly) * float(growth)
    return value, value >= final_value_target * initial_value


def _failure_probability(metric: str) -> Decimal:
    if metric == "failsafe":
        return Decimal("0")
    if metric.startswith("p") and metric[1:].isdigit():
        probability = Decimal(metric[1:]) / Decimal("100")
        if probability in PART20_FAILURE_PROBABILITIES:
            return probability
    raise ValueError(f"unsupported percentile metric {metric!r}")


def _cohort_outcomes(
    ctx: Part20ExecutionContext,
    cache: GrowthFactorCache,
    selector: CounterfactualSelector,
    anchor: AuditAnchor,
    strategy: Part20Strategy,
) -> tuple[CohortOutcome, ...]:
    cohorts = ctx.populations.high_dates
    initial_value = float(ctx.initial_wealth.amount)
    if selector.metric == "failure_rate":
        if selector.withdrawal_rate is None:
            raise ValueError(f"{selector.id} has no withdrawal rate")
        withdrawal_monthly = initial_value * float(selector.withdrawal_rate) / 12.0
        final_target = float(anchor.final_value_target or Decimal("0"))
        outcomes: list[CohortOutcome] = []
        for cohort in cohorts:
            growth, _periods = cache.get(strategy, cohort, selector.horizon_years)
            _, success = _simulate_baseline(
                growth,
                initial_value,
                withdrawal_monthly,
                final_target,
            )
            outcomes.append(
                CohortOutcome(
                    cohort=cohort,
                    rate=selector.withdrawal_rate,
                    success=success,
                )
            )
        return tuple(outcomes)

    if anchor.final_value_target is None:
        raise ValueError(f"{selector.id} has no final-value target")
    final_target = float(anchor.final_value_target)
    growth_by_cohort = tuple(
        cache.get(strategy, cohort, selector.horizon_years)[0] for cohort in cohorts
    )

    def evaluate(candidates: Sequence[BisectionCandidate]) -> Sequence[bool]:
        return [
            _simulate_baseline(
                growth_by_cohort[index],
                initial_value,
                initial_value * float(midpoint) / 12.0,
                final_target,
            )[1]
            for index, midpoint in candidates
        ]

    search = bisect_per_pair(len(cohorts), evaluate=evaluate)
    rates = tuple(
        best if best is not None else PART20_SWR_DOMAIN_MIN for best in search.bests
    )
    return tuple(
        CohortOutcome(
            cohort=cohort,
            rate=rates[index],
            success=search.bests[index] is not None,
        )
        for index, cohort in enumerate(cohorts)
    )


def _quantile_linear_inc(
    ordered: Sequence[Decimal],
    failure_probability: Decimal,
) -> Decimal:
    n = len(ordered)
    if n == 1:
        return ordered[0]
    rank = failure_probability * Decimal(n - 1)
    low = int(rank)
    fraction = rank - Decimal(low)
    if low >= n - 1:
        return ordered[-1]
    return ordered[low] + (ordered[low + 1] - ordered[low]) * fraction


def _quantile_nearest_rank(
    ordered: Sequence[Decimal],
    failure_probability: Decimal,
) -> Decimal:
    n = len(ordered)
    one_based = (failure_probability * Decimal(n)).to_integral_value(
        rounding=ROUND_CEILING
    )
    index = int(one_based) - 1
    if index < 0:
        index = 0
    if index >= n:
        index = n - 1
    return ordered[index]


def _display_half_up(
    selector: CounterfactualSelector,
    raw_percent: Decimal,
) -> Decimal:
    if selector.metric == "failure_rate":
        return raw_percent.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return raw_percent.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _aggregate_outcomes(
    selector: CounterfactualSelector,
    outcomes: Sequence[CohortOutcome],
    *,
    aggregation_rule: str,
) -> tuple[Decimal, Decimal, int, int]:
    missing = sum(1 for outcome in outcomes if outcome.rate is None)
    usable = tuple(
        outcome
        for outcome in outcomes
        if aggregation_rule != "drop_missing_outcomes" or outcome.rate is not None
    )
    if aggregation_rule == "reverse_cohort_order":
        usable = tuple(reversed(usable))
    if not usable:
        raise ValueError(f"{selector.id} has no cohort outcomes")
    if selector.metric == "failure_rate":
        failures = sum(1 for outcome in usable if not outcome.success)
        rate = Decimal(failures) / Decimal(len(usable))
        raw_percent = rate * Decimal(100)
        displayed = to_displayed_failure_percent(rate)
        if aggregation_rule == "display_half_up":
            displayed = _display_half_up(selector, raw_percent)
        return displayed, raw_percent, missing, len(usable)

    probability = _failure_probability(selector.metric)
    rates = tuple(
        outcome.rate for outcome in usable if outcome.rate is not None
    )
    if len(rates) != len(usable):
        raise ValueError(f"{selector.id} has non-numeric percentile outcomes")
    if aggregation_rule == "percentile_linear_inc":
        raw_swr = _quantile_linear_inc(sorted(rates), probability)
    elif aggregation_rule == "percentile_nearest_rank":
        raw_swr = _quantile_nearest_rank(sorted(rates), probability)
    else:
        raw_swr = percentile_swrs(rates)[probability]
    raw_percent = raw_swr * Decimal(100)
    displayed = to_displayed_percent(raw_swr)
    if aggregation_rule == "display_half_up":
        displayed = _display_half_up(selector, raw_percent)
    return displayed, raw_percent, missing, len(usable)


def _result_from_outcomes(
    *,
    anchor_id: str,
    anchor: AuditAnchor,
    selector: CounterfactualSelector,
    strategy: Part20Strategy,
    outcomes: Sequence[CohortOutcome],
    aggregation_rule: str,
    calculation_path: str,
    baseline_displayed: Decimal | None,
) -> VariantAnchorResult:
    displayed, raw_percent, missing, usable_count = _aggregate_outcomes(
        selector,
        outcomes,
        aggregation_rule=aggregation_rule,
    )
    comparison = compare_anchor(
        anchor,
        displayed,
        strategy,
        usable_count,
        calculation_path,
    )
    residual = displayed - anchor.published
    return VariantAnchorResult(
        anchor_id=anchor_id,
        displayed=displayed,
        raw_percent=raw_percent,
        residual=residual,
        abs_residual=abs(residual),
        classification=comparison.classification.kind,
        cohort_count=usable_count,
        missing_outcomes=missing,
        delta_vs_baseline=(
            None
            if baseline_displayed is None
            else displayed - baseline_displayed
        ),
    )


def evaluate_context_anchor(
    *,
    ctx: Part20ExecutionContext,
    cache: GrowthFactorCache,
    selector: CounterfactualSelector,
    spec_audit: Part20AuditSpec,
    variant_id: str,
    baseline_displayed: Decimal | None,
) -> VariantAnchorResult:
    anchor = resolve_anchor(selector, spec_audit)
    strategy = _strategy_map()[selector.strategy]
    outcomes = _cohort_outcomes(ctx, cache, selector, anchor, strategy)
    return _result_from_outcomes(
        anchor_id=selector.id,
        anchor=anchor,
        selector=selector,
        strategy=strategy,
        outcomes=outcomes,
        aggregation_rule="canonical",
        calculation_path=variant_id,
        baseline_displayed=baseline_displayed,
    )


def compute_context_variant(
    spec: VariantSpec,
    selectors: Sequence[CounterfactualSelector],
    spec_audit: Part20AuditSpec,
    baseline_displayed: Mapping[str, Decimal],
) -> tuple[dict[str, VariantAnchorResult], dict[str, Any]]:
    ctx, prepared = build_variant_context(spec)
    cache = GrowthFactorCache(ctx)
    results: dict[str, VariantAnchorResult] = {}
    for selector in selectors:
        results[selector.id] = evaluate_context_anchor(
            ctx=ctx,
            cache=cache,
            selector=selector,
            spec_audit=spec_audit,
            variant_id=spec.id,
            baseline_displayed=baseline_displayed.get(selector.id),
        )
    coverage = {
        "historical_data_cutoff": prepared.metadata.historical_data_cutoff.isoformat(),
        "projection_start": prepared.metadata.projection_start.isoformat(),
        "historical_snapshot_count": prepared.metadata.historical_snapshot_count,
        "projected_snapshot_count": prepared.metadata.projected_snapshot_count,
        "high_cohort_count": len(ctx.populations.high_dates),
        "high_cohorts": list(ctx.populations.high_dates),
        "source_sha256": dict(prepared.metadata.source_sha256),
    }
    return results, coverage


def load_frozen_cohorts() -> dict[str, tuple[CohortOutcome, ...]]:
    rows: dict[str, list[CohortOutcome]] = {}
    with gzip.open(_COHORTS_PATH, "rt", encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            rows.setdefault(row["anchor_id"], []).append(
                CohortOutcome(
                    cohort=row["cohort"],
                    rate=(
                        Decimal(row["baseline_rate"])
                        if row["baseline_rate"]
                        else None
                    ),
                    success=row["baseline_success"] == "true",
                )
            )
    return {anchor_id: tuple(values) for anchor_id, values in rows.items()}


def _population_filter(
    outcomes: Sequence[CohortOutcome],
    *,
    rule: str,
    selector: CounterfactualSelector,
    cutoff: date,
) -> tuple[CohortOutcome, ...]:
    if rule == "canonical_high":
        return tuple(outcomes)
    if rule == "historical_complete":
        last_snapshot_offset = selector.horizon_years * 12 - 1
        latest_eligible = _add_months(cutoff, -last_snapshot_offset)
        return tuple(
            outcome
            for outcome in outcomes
            if date.fromisoformat(outcome.cohort) <= latest_eligible
        )
    if rule == "cape_observable_1881_plus":
        return tuple(
            outcome
            for outcome in outcomes
            if date.fromisoformat(outcome.cohort) >= date(1881, 2, 1)
        )
    raise ValueError(f"unknown population rule {rule!r}")


def compute_postprocess_variant(
    spec: VariantSpec,
    selectors: Sequence[CounterfactualSelector],
    spec_audit: Part20AuditSpec,
    baseline_displayed: Mapping[str, Decimal],
    cohorts: Mapping[str, tuple[CohortOutcome, ...]],
) -> dict[str, VariantAnchorResult]:
    strategies = _strategy_map()
    results: dict[str, VariantAnchorResult] = {}
    for selector in selectors:
        anchor = resolve_anchor(selector, spec_audit)
        outcomes = cohorts[selector.id]
        if spec.population_rule is not None:
            outcomes = _population_filter(
                outcomes,
                rule=spec.population_rule,
                selector=selector,
                cutoff=CANONICAL_CUTOFF,
            )
        results[selector.id] = _result_from_outcomes(
            anchor_id=selector.id,
            anchor=anchor,
            selector=selector,
            strategy=strategies[selector.strategy],
            outcomes=outcomes,
            aggregation_rule=spec.aggregation_rule or "canonical",
            calculation_path=spec.id,
            baseline_displayed=baseline_displayed.get(selector.id),
        )
    return results


def compute_baseline_results(
    selectors: Sequence[CounterfactualSelector],
    spec_audit: Part20AuditSpec,
    cohorts: Mapping[str, tuple[CohortOutcome, ...]],
) -> dict[str, VariantAnchorResult]:
    strategies = _strategy_map()
    results: dict[str, VariantAnchorResult] = {}
    for selector in selectors:
        anchor = resolve_anchor(selector, spec_audit)
        results[selector.id] = _result_from_outcomes(
            anchor_id=selector.id,
            anchor=anchor,
            selector=selector,
            strategy=strategies[selector.strategy],
            outcomes=cohorts[selector.id],
            aggregation_rule="canonical",
            calculation_path="frozen_baseline",
            baseline_displayed=None,
        )
    return results


def _result_to_dict(result: VariantAnchorResult) -> dict[str, Any]:
    return {
        "displayed": str(result.displayed),
        "raw_percent": str(result.raw_percent.quantize(Decimal("0.000001"))),
        "residual": str(result.residual),
        "abs_residual": str(result.abs_residual),
        "classification": result.classification,
        "cohort_count": result.cohort_count,
        "missing_outcomes": result.missing_outcomes,
        "delta_vs_baseline": (
            None if result.delta_vs_baseline is None else str(result.delta_vs_baseline)
        ),
    }


def _baseline_fixture_data() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(_MATRIX_PATH.read_text(encoding="utf-8")),
    )


def validate_frozen_baseline(
    baseline_results: Mapping[str, VariantAnchorResult],
) -> dict[str, Any]:
    matrix = _baseline_fixture_data()
    artifact = cast(
        dict[str, Any],
        json.loads(_ARTIFACT_PATH.read_text(encoding="utf-8")),
    )
    counts: Counter[str] = Counter(
        result.classification for result in baseline_results.values()
    )
    assert counts["CAPABILITY GAP"] == 0
    assert dict(counts) == {
        key: count
        for key, count in EXPECTED_BASELINE_COUNTS.items()
        if count
    }
    residual_ids = [
        anchor_id
        for anchor_id, result in baseline_results.items()
        if result.classification == "UNEXPLAINED DIFFERENCE"
    ]
    assert residual_ids == list(EXPECTED_RESIDUAL_IDS)
    artifact_anchors = {
        cast(str, entry["id"]): entry
        for entry in cast(list[dict[str, Any]], artifact["anchors"])
    }
    for anchor_id, result in baseline_results.items():
        artifact_entry = artifact_anchors[anchor_id]
        assert str(result.displayed) == artifact_entry["baseline_displayed"]
        assert result.classification == artifact_entry["baseline_classification"]
    frozen_residuals = cast(
        list[dict[str, Any]],
        cast(dict[str, Any], matrix["baseline"])["residual_anchors"],
    )
    for entry in frozen_residuals:
        anchor_id = cast(str, entry["id"])
        result = baseline_results[anchor_id]
        published = Decimal(str(entry["published"]))
        assert result.displayed == Decimal(str(entry["observed_displayed"]))
        assert result.displayed - published == Decimal(
            str(entry["signed_residual_display_units"])
        )
    return matrix


def _variant_assumptions(spec: VariantSpec) -> dict[str, Any]:
    assumptions: dict[str, Any] = {
        "family": spec.family,
        "factor_id": spec.factor_id,
        "description": spec.description,
        "source_supported": spec.source_supported,
        "support_basis": spec.support_basis,
        "one_factor_from_baseline": spec.id
        != "projection_part3_2016_at_2017_cutoff",
    }
    if spec.cutoff is not None:
        assumptions["historical_data_cutoff"] = spec.cutoff.isoformat()
        assumptions["cape_vintage"] = spec.cape_vintage
        assumptions["projection"] = spec.projection
        assumptions["population_definition"] = "canonical HIGH-CAPE prior-month CAPE > 20"
        assumptions["aggregation_convention"] = (
            "canonical cohort failure counts; sorted[floor(p*n)] percentile SWR; "
            "ROUND_HALF_EVEN display"
        )
    if spec.population_rule is not None:
        assumptions["population_definition"] = spec.population_rule
        assumptions["cape_vintage"] = CANONICAL_CAPE
        assumptions["projection"] = PROJECTION_CANONICAL
    if spec.aggregation_rule is not None:
        assumptions["aggregation_convention"] = spec.aggregation_rule
        assumptions["population_definition"] = "canonical HIGH-CAPE prior-month CAPE > 20"
        assumptions["cape_vintage"] = CANONICAL_CAPE
        assumptions["projection"] = PROJECTION_CANONICAL
    return assumptions


def _aggregate_controls(
    results: Mapping[str, VariantAnchorResult],
    baseline: Mapping[str, VariantAnchorResult],
) -> dict[str, Any]:
    def subset(ids: Sequence[str]) -> dict[str, Any]:
        counts = dict.fromkeys(_CLASSIFICATION_ORDER, 0)
        changed: list[str] = []
        for anchor_id in ids:
            result = results[anchor_id]
            counts[result.classification] += 1
            if result.displayed != baseline[anchor_id].displayed:
                changed.append(anchor_id)
        return {
            "anchor_count": len(ids),
            "classification_counts": counts,
            "changed_anchors": len(changed),
            "changed_ids": changed,
            "sum_abs_residual": str(
                sum((results[anchor_id].abs_residual for anchor_id in ids), Decimal("0"))
            ),
        }

    all_ids = list(results)
    residual_ids = list(EXPECTED_RESIDUAL_IDS)
    other_ids = [anchor_id for anchor_id in all_ids if anchor_id not in residual_ids]
    return {
        "all_46": subset(all_ids),
        "residual_20": subset(residual_ids),
        "other_26": subset(other_ids),
    }


def _variant_effect(
    result: VariantAnchorResult,
    baseline: VariantAnchorResult,
    quantum: Decimal,
) -> str:
    if result.classification == "REPRODUCED":
        return "exact_match"
    if result.classification == "EXPLAINED DIFFERENCE":
        return "within_one_display_ulp"
    if result.abs_residual + quantum <= baseline.abs_residual:
        return "partial_residual_reduction"
    return "no_meaningful_residual_reduction"


def _assess_anchor(
    anchor_id: str,
    baseline: VariantAnchorResult,
    variant_results: Mapping[str, VariantAnchorResult],
    specs: Mapping[str, VariantSpec],
    unit: str,
) -> dict[str, Any]:
    quantum = unit_quantum(unit)
    source_supported = [
        variant_id
        for variant_id, spec in specs.items()
        if spec.source_supported and variant_id in variant_results
    ]
    full_supported = [
        variant_id
        for variant_id in source_supported
        if variant_results[variant_id].classification == "REPRODUCED"
    ]
    partial_supported = [
        variant_id
        for variant_id in source_supported
        if variant_id not in full_supported
        and variant_results[variant_id].abs_residual + quantum
        <= baseline.abs_residual
    ]
    closer_unsupported = [
        variant_id
        for variant_id, result in variant_results.items()
        if variant_id not in source_supported
        and result.abs_residual + quantum <= baseline.abs_residual
    ]
    if full_supported:
        effect = "full_explanation"
        cutoff_only = "cutoff_2017_07_canonical_cape" in full_supported
        attribution = (
            "DATA_VINTAGE_DIFFERENCE"
            if cutoff_only
            else "EXPLAINED_COMBINED_EFFECT"
        )
    elif partial_supported:
        effect = "partial_explanation"
        attribution = "UNATTRIBUTED"
    else:
        effect = "no_meaningful_source_explanation"
        attribution = "UNATTRIBUTED"
    variant_assessments = {
        variant_id: {
            "source_supported": specs[variant_id].source_supported,
            "empirical_effect": _variant_effect(result, baseline, quantum),
            "absolute_residual_reduction": str(
                baseline.abs_residual - result.abs_residual
            ),
        }
        for variant_id, result in variant_results.items()
    }
    return {
        "id": anchor_id,
        "baseline": _result_to_dict(baseline),
        "effect": effect,
        "proposed_attribution": attribution,
        "source_supported_full_variants": full_supported,
        "source_supported_partial_variants": partial_supported,
        "unsupported_closer_variants": closer_unsupported,
        "variant_assessments": variant_assessments,
    }


def coverage_rows(
    data_dir: Path,
    cutoff: date,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name in ("spx_tr_real.csv", "bond_10y_tr_real.csv", "cpi.csv"):
        rows = 0
        latest: str | None = None
        with (data_dir / name).open(encoding="utf-8", newline="") as source:
            reader = csv.reader(source)
            next(reader)
            for row in reader:
                if len(row) < 2 or not row[1].strip():
                    continue
                if date.fromisoformat(row[0].strip()) <= cutoff:
                    rows += 1
                    latest = row[0].strip()
        result[name] = {
            "included_observations_through_cutoff": rows,
            "latest_included_observation": latest,
        }
    return result


def _return_cpi_control(specs: Mapping[str, VariantSpec]) -> dict[str, Any]:
    def sidecar(name: str) -> dict[str, Any]:
        return cast(
            dict[str, Any],
            json.loads((CANONICAL_DATA_DIR / name).read_text(encoding="utf-8")),
        )

    return {
        "status": "no_alternate_return_or_cpi_vintage_available",
        "canonical_inputs": {
            "equity_returns": {
                "file": "data/inputs/ern/spx_tr_real.csv",
                "provenance": sidecar("spx_tr_real.provenance.json"),
                "transformation": "direct canonical real-return series; no derivation",
            },
            "bond_returns": {
                "file": "data/inputs/ern/bond_10y_tr_real.csv",
                "provenance": sidecar("bond_10y_tr_real.provenance.json"),
                "transformation": "direct canonical real-return series; no derivation",
            },
            "cpi": {
                "file": "data/inputs/ern/cpi.csv",
                "provenance": sidecar("cpi.provenance.json"),
                "transformation": "direct canonical CPI level series; no derivation",
            },
        },
        "available_vintages": [
            {
                "id": "canonical_workbook_2026_06",
                "source_file": "SWR_Toolbox_v2.0.xlsx",
                "source_sha256": sidecar("spx_tr_real.provenance.json")[
                    "source_sha256"
                ],
                "equity_bond_date_range": "1871-02-01 to 2026-06-01",
                "cpi_date_range": "1871-01-01 to 2026-06-01",
                "transformation": "none; workbook cached values extracted directly",
            }
        ],
        "searched_artifact_locations": [
            "data/inputs/ern/",
            "data/inputs/ern/extraction/",
            "tests/fixtures/ern/cape_vintages/",
        ],
        "alternate_vintage_artifact": None,
        "recovered_pre_publication_cape_fixtures": [
            "tests/fixtures/ern/cape_vintages/part1920_20170821/",
            "tests/fixtures/ern/cape_vintages/part1920_20171013/",
        ],
        "coverage_variants_tested": [
            {
                "variant_id": variant_id,
                "cutoff": spec.cutoff.isoformat(),
                "coverage": coverage_rows(CANONICAL_DATA_DIR, spec.cutoff),
                "effect_scope": (
                    "truncates canonical return and CPI coverage at the cutoff; "
                    "does not substitute a different historical source vintage"
                ),
            }
            for variant_id, spec in specs.items()
            if spec.family == "historical_cutoff" and spec.cutoff is not None
        ],
        "limitation": (
            "No provenance-backed 2017 return or CPI vintage artifact analogous "
            "to the recovered CAPE fixtures exists in the repository. Canonical "
            "workbook inputs are therefore held fixed; cutoff coverage is tested "
            "by truncation only, and no replacement return/CPI series is derived "
            "from nominal indices."
        ),
    }


def _provenance() -> dict[str, Any]:
    files = {
        name: _sha256(CANONICAL_DATA_DIR / name)
        for name in _PROVENANCE_FILES
    }
    return {
        "matrix_fixture_sha256": _sha256(_MATRIX_PATH),
        "selector_fixture_sha256": _sha256(_SELECTORS_PATH),
        "market_first_artifact_sha256": _sha256(_ARTIFACT_PATH),
        "market_first_cohorts_sha256": _sha256(_COHORTS_PATH),
        "canonical_audit_fixture_sha256": _sha256(_CANONICAL_FIXTURE),
        "cape_vintage_provenance_sha256": _sha256(_VINTAGE_PROVENANCE),
        "dataset_files": files,
    }


def build_batch() -> dict[str, Any]:
    matrix = _baseline_fixture_data()
    selectors = load_selectors(_SELECTORS_PATH)
    spec_audit = load_part20_audit_spec(_CANONICAL_FIXTURE)
    frozen_cohorts = load_frozen_cohorts()
    baseline = compute_baseline_results(selectors, spec_audit, frozen_cohorts)
    validate_frozen_baseline(baseline)
    baseline_displayed = {
        anchor_id: result.displayed for anchor_id, result in baseline.items()
    }
    specs = variant_specs()
    spec_by_id = {spec.id: spec for spec in specs}
    results_by_variant: dict[str, dict[str, VariantAnchorResult]] = {
        "frozen_baseline": baseline
    }
    variant_contexts: dict[str, Any] = {}
    for spec in specs:
        if spec.cutoff is not None:
            variant_results, coverage = compute_context_variant(
                spec,
                selectors,
                spec_audit,
                baseline_displayed,
            )
            variant_contexts[spec.id] = coverage
        else:
            variant_results = compute_postprocess_variant(
                spec,
                selectors,
                spec_audit,
                baseline_displayed,
                frozen_cohorts,
            )
        results_by_variant[spec.id] = variant_results

    baseline_units = {
        cast(str, entry["id"]): cast(str, entry["unit"])
        for entry in cast(
            list[dict[str, Any]],
            cast(dict[str, Any], matrix["baseline"])["residual_anchors"],
        )
    }
    residual_ledger: list[dict[str, Any]] = []
    residual_anchors = cast(
        list[dict[str, Any]],
        cast(dict[str, Any], matrix["baseline"])["residual_anchors"],
    )
    for entry in residual_anchors:
        anchor_id = cast(str, entry["id"])
        baseline_result = baseline[anchor_id]
        variants = {
            spec.id: results_by_variant[spec.id][anchor_id]
            for spec in specs
        }
        assessment = _assess_anchor(
            anchor_id,
            baseline_result,
            variants,
            spec_by_id,
            baseline_units[anchor_id],
        )
        residual_ledger.append(
            {
                **assessment,
                "published": entry["published"],
                "unit": baseline_units[anchor_id],
                "source_table": entry["source_table"],
                "strategy": entry["strategy"],
                "metric": entry["metric"],
                "horizon_years": entry["horizon_years"],
                "variants": {
                    variant_id: _result_to_dict(result)
                    for variant_id, result in variants.items()
                },
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "meta": {
            "name": "Part 19/20 residual-attribution controlled comparison batch",
            "research_only": True,
            "canonical_changes": False,
            "baseline_counts": EXPECTED_BASELINE_COUNTS,
            "residual_anchor_ids": list(EXPECTED_RESIDUAL_IDS),
        },
        "provenance": _provenance(),
        "assumptions": {
            "canonical_baseline": {
                "historical_data_cutoff": CANONICAL_CUTOFF.isoformat(),
                "projection_start": "2026-07-01",
                "equity_projection": "4.0% first 120 months, 5.5% after",
                "bond_projection": "2.5% first 120 months, 2.25% after",
                "inflation_projection": "zero cumulative inflation after cutoff",
                "cape_vintage": "canonical workbook Cape Shiller",
                "cape_conditioning": "prior-month CAPE > 20",
                "cohort_window": "1871-02-01 to 2015-12-01",
                "fee": "0.0005 additive annual",
                "ordering": "withdrawal first; production workbook recurrence",
                "aggregation": (
                    "one observation per cohort; failure count over eligible HIGH "
                    "population; percentile SWR sorted[floor(p*n)]; display "
                    "ROUND_HALF_EVEN"
                ),
            },
            "variants": {
                spec.id: _variant_assumptions(spec) for spec in specs
            },
        },
        "variant_contexts": variant_contexts,
        "return_cpi_vintage_control": _return_cpi_control(spec_by_id),
        "anchor_results": {
            variant_id: {
                anchor_id: _result_to_dict(result)
                for anchor_id, result in results.items()
            }
            for variant_id, results in results_by_variant.items()
        },
        "aggregate_controls": {
            variant_id: _aggregate_controls(results, baseline) | {
                "residual_ledger_effects": (
                    {
                        "full_explanation": sum(
                            1
                            for entry in residual_ledger
                            if entry["effect"] == "full_explanation"
                        ),
                        "partial_explanation": sum(
                            1
                            for entry in residual_ledger
                            if entry["effect"] == "partial_explanation"
                        ),
                        "no_meaningful_source_explanation": sum(
                            1
                            for entry in residual_ledger
                            if entry["effect"] == "no_meaningful_source_explanation"
                        ),
                    }
                    if variant_id == "frozen_baseline"
                    else {}
                )
            }
            for variant_id, results in results_by_variant.items()
        },
        "residual_ledger": residual_ledger,
    }
