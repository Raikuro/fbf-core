"""Durable Part 20 market-first counterfactual harness.

This module reproduces the temporary sensitivity experiment recorded in
``docs/DECISIONS.md``: the same 46 historical Experiments A-D anchors are
evaluated under the withdrawal-first recurrence and under a market-first recurrence.

The harness is deliberately independent of the production simulation path for
the recurrence itself:

* baseline:     ``V <- (V - C) * g``
* market-first: ``V <- V * g - C``

Inputs, growth factors, horizons, populations, fee, and initial wealth are
taken from the same Part 20 planning context used by the canonical audit.  The
per-cohort results are retained in a compressed CSV so the aggregate displayed
anchors can be regenerated without rerunning the search.

This is research evidence only.  It must not be used to change production
recurrence semantics or canonical ERN acceptance anchors.
"""

from __future__ import annotations

import csv
import gzip
import io
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.policies.concrete import (
    ConstantAllocationPolicy,
    resolve_target_weights,
)
from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy
from fbf.core.execution._glidepath import (
    active_glidepath_underwater_flags,
    equity_weight_sequence,
)
from fbf.core.execution.strategies.numba_kernel import (
    _compute_growth_factors_numpy,
    compute_growth_factors_varying_weights_batch,
)
from fbf.core.research.cohort_manifest import CohortManifest
from fbf.core.research.part20_aggregation import (
    PART20_FAILURE_PROBABILITIES,
    percentile_swrs,
    to_displayed_failure_percent,
    to_displayed_percent,
)
from fbf.core.research.part20_anchors import compare_anchor
from fbf.core.research.part20_audit_spec import (
    PART20_AUDIT_UNITS,
    AuditAnchor,
    Part20AuditSpec,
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
from tests.support.yaml import load_yaml
from tools.ern.build_cohort_manifest import manifest_text, manifest_to_dict

SCHEMA_VERSION = 1

_CLASSIFICATION_ORDER = (
    "REPRODUCED",
    "EXPLAINED DIFFERENCE",
    "UNEXPLAINED DIFFERENCE",
    "CAPABILITY GAP",
)

_CLASSIFICATION_RANK = {
    "REPRODUCED": 0,
    "EXPLAINED DIFFERENCE": 1,
    "UNEXPLAINED DIFFERENCE": 2,
    "CAPABILITY GAP": 3,
}

_EXPERIMENT_ORDER = ("A", "B", "C", "D")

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


@dataclass(frozen=True, slots=True)
class CounterfactualSelector:
    """One durable selector into the canonical Part 20 audit matrix."""

    id: str
    experiment: str
    strategy: str
    metric: str
    horizon_years: int
    final_value_target: Decimal
    cape_regime: str
    published: Decimal
    unit: str
    withdrawal_rate: Decimal | None = None


@dataclass(frozen=True, slots=True)
class CohortResult:
    """Raw baseline and market-first outcome for one anchor/cohort pair."""

    cohort: str
    baseline_rate: Decimal | None
    baseline_success: bool
    market_first_rate: Decimal | None
    market_first_success: bool


@dataclass(frozen=True, slots=True)
class AnchorResult:
    """Computed result for one selector and its canonical anchor."""

    selector: CounterfactualSelector
    anchor: AuditAnchor
    cohort_count: int
    baseline_displayed: Decimal
    market_first_displayed: Decimal
    baseline_classification: str
    market_first_classification: str
    baseline_abs_error: Decimal
    market_first_abs_error: Decimal
    changed: bool
    cohorts: tuple[CohortResult, ...]


@dataclass(frozen=True, slots=True)
class CounterfactualSummary:
    """Aggregate structure reported by the historical counterfactual."""

    total_anchors: int
    baseline_counts: dict[str, int]
    market_first_counts: dict[str, int]
    changed_anchors: int
    changed_by_experiment: dict[str, int]
    transitions: dict[str, int]
    improvements: int
    worsenings: int
    all_anchors_abs_error: dict[str, Decimal]
    experiment_c_abs_error: dict[str, Decimal]
    experiment_c_changes: dict[str, int]


@dataclass(frozen=True, slots=True)
class CounterfactualArtifact:
    """Computed artifact before serialization."""

    anchors: tuple[AnchorResult, ...]
    summary: CounterfactualSummary
    provenance: dict[str, Any]


class GrowthFactorCache:
    """Per-context cache of production-identical monthly growth factors."""

    def __init__(self, ctx: Part20ExecutionContext) -> None:
        self._ctx = ctx
        self._cache: dict[
            tuple[str, str, int], tuple[NDArray[np.float64], int]
        ] = {}

    def get(
        self,
        strategy: Part20Strategy,
        cohort: str,
        horizon_years: int,
    ) -> tuple[NDArray[np.float64], int]:
        """Return ``(growth_factors, periods)`` for one strategy/cohort."""
        key = (strategy.id, cohort, horizon_years)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        ctx = self._ctx
        effective = ctx.effective_horizon(cohort, horizon_years * 12 + 1)
        periods = effective - 1
        dataset = ctx.dataset_for(cohort, effective)
        policy = ctx.allocation_policy(strategy)
        fee = float(ctx.expense_ratio)

        if strategy.is_static:
            constant = cast(ConstantAllocationPolicy, policy)
            asset_classes = tuple(dataset.snapshots[0].index_levels)
            weights_decimal = resolve_target_weights(constant, asset_classes)
            weights = np.array(
                [float(weight) for weight in weights_decimal],
                dtype=np.float64,
            )
            prices = np.array(
                [
                    [
                        float(snapshot.index_levels[asset])
                        for snapshot in dataset.snapshots
                    ]
                    for asset in asset_classes
                ],
                dtype=np.float64,
            )
            growth_factors = _compute_growth_factors_numpy(
                weights, prices, periods, fee
            )
        else:
            glidepath = cast(GlidepathAllocationPolicy, policy)
            is_underwater = (
                active_glidepath_underwater_flags(dataset, periods)
                if glidepath.mode == "active"
                else ()
            )
            glide_weights_decimal = equity_weight_sequence(
                glidepath, is_underwater, periods
            )
            weights = np.array(
                [float(weight) for weight in glide_weights_decimal],
                dtype=np.float64,
            )
            equity = _asset(dataset, "equity")
            bond = _asset(dataset, "bond")
            equity_prices = np.array(
                [
                    float(snapshot.index_levels[equity])
                    for snapshot in dataset.snapshots
                ],
                dtype=np.float64,
            )
            bond_prices = np.array(
                [
                    float(snapshot.index_levels[bond])
                    for snapshot in dataset.snapshots
                ],
                dtype=np.float64,
            )
            growth_factors = compute_growth_factors_varying_weights_batch(
                weights[None, :],
                equity_prices[None, :],
                bond_prices[None, :],
                periods,
                fee,
            )[0]

        result = (growth_factors, periods)
        self._cache[key] = result
        return result


def load_selectors(path: Path) -> tuple[CounterfactualSelector, ...]:
    """Load and validate the durable selector fixture."""
    raw = load_yaml(path)
    version = raw.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise ValueError(f"{path}: selector version must be 1")
    items = raw.get("anchors")
    if not isinstance(items, list) or not items:
        raise ValueError(f"{path}: anchors must be a non-empty list")

    selectors: list[CounterfactualSelector] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(items):
        where = f"{path}: anchors[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{where}: expected a mapping")
        mapping = cast(Mapping[str, object], item)
        selector = CounterfactualSelector(
            id=_req_str(mapping, "id", where),
            experiment=_req_str(mapping, "experiment", where),
            strategy=_req_str(mapping, "strategy", where),
            metric=_req_str(mapping, "metric", where),
            horizon_years=_req_int(mapping, "horizon_years", where),
            final_value_target=_req_decimal(mapping, "final_value_target", where),
            cape_regime=_req_str(mapping, "cape_regime", where),
            published=_req_decimal(mapping, "published", where),
            unit=_req_str(mapping, "unit", where),
            withdrawal_rate=_opt_decimal(mapping, "withdrawal_rate", where),
        )
        if selector.id in seen_ids:
            raise ValueError(f"{where}: duplicate selector id {selector.id!r}")
        seen_ids.add(selector.id)
        if selector.experiment not in _EXPERIMENT_ORDER:
            raise ValueError(
                f"{where}: experiment must be one of {_EXPERIMENT_ORDER}"
            )
        if selector.cape_regime not in {"HIGH", "LOW"}:
            raise ValueError(
                f"{where}: cape_regime must be HIGH or LOW, "
                f"got {selector.cape_regime!r}"
            )
        if selector.unit not in PART20_AUDIT_UNITS:
            raise ValueError(f"{where}: invalid unit {selector.unit!r}")
        if selector.experiment == "C":
            if selector.metric != "failure_rate" or selector.withdrawal_rate is None:
                raise ValueError(
                    f"{where}: Experiment C requires metric failure_rate "
                    "and a withdrawal_rate"
                )
        elif selector.withdrawal_rate is not None:
            raise ValueError(
                f"{where}: withdrawal_rate is only valid for Experiment C"
            )
        selectors.append(selector)
    return tuple(selectors)


def resolve_anchor(
    selector: CounterfactualSelector,
    spec: Part20AuditSpec,
) -> AuditAnchor:
    """Resolve one selector to exactly one canonical audit anchor."""
    matches = [
        anchor
        for anchor in spec.anchors
        if anchor.experiment == selector.experiment
        and anchor.strategy == selector.strategy
        and anchor.metric == selector.metric
        and anchor.horizon_years == selector.horizon_years
        and anchor.final_value_target == selector.final_value_target
        and anchor.cape_regime == selector.cape_regime
        and anchor.withdrawal_rate == selector.withdrawal_rate
    ]
    if len(matches) != 1:
        raise ValueError(
            f"selector {selector.id!r} matched {len(matches)} canonical anchors"
        )
    anchor = matches[0]
    if anchor.published != selector.published:
        raise ValueError(
            f"selector {selector.id!r}: published {selector.published} "
            f"!= canonical {anchor.published}"
        )
    if anchor.unit != selector.unit:
        raise ValueError(
            f"selector {selector.id!r}: unit {selector.unit!r} "
            f"!= canonical {anchor.unit!r}"
        )
    return anchor


def compute_anchor(
    ctx: Part20ExecutionContext,
    growth_factors: GrowthFactorCache,
    selector: CounterfactualSelector,
    anchor: AuditAnchor,
) -> AnchorResult:
    """Compute baseline and market-first results for one anchor."""
    strategy = _strategy(selector.strategy)
    cohorts = _cohorts(ctx, selector.cape_regime)
    if selector.metric == "failure_rate":
        return _compute_fixed_swr_anchor(
            ctx, growth_factors, selector, anchor, strategy, cohorts
        )
    return _compute_percentile_anchor(
        ctx, growth_factors, selector, anchor, strategy, cohorts
    )


def build_artifact(
    ctx: Part20ExecutionContext,
    selectors: Sequence[CounterfactualSelector],
    spec: Part20AuditSpec,
    provenance: dict[str, Any],
) -> CounterfactualArtifact:
    """Compute the complete counterfactual artifact."""
    cache = GrowthFactorCache(ctx)
    results = tuple(
        compute_anchor(
            ctx,
            cache,
            selector,
            resolve_anchor(selector, spec),
        )
        for selector in selectors
    )
    return CounterfactualArtifact(
        anchors=results,
        summary=summarize(results),
        provenance=provenance,
    )


def summarize(anchors: Sequence[AnchorResult]) -> CounterfactualSummary:
    """Aggregate per-anchor results using the historical reported structure."""
    baseline_counts = dict.fromkeys(_CLASSIFICATION_ORDER, 0)
    market_first_counts = dict.fromkeys(_CLASSIFICATION_ORDER, 0)
    changed_by_experiment = dict.fromkeys(_EXPERIMENT_ORDER, 0)
    transitions: Counter[tuple[str, str]] = Counter()
    improvements = 0
    worsenings = 0
    baseline_error = Decimal(0)
    market_first_error = Decimal(0)
    experiment_c_baseline = Decimal(0)
    experiment_c_market_first = Decimal(0)
    experiment_c_changes = {"narrower": 0, "wider": 0, "unchanged": 0}

    for result in anchors:
        baseline_counts[result.baseline_classification] += 1
        market_first_counts[result.market_first_classification] += 1
        baseline_error += result.baseline_abs_error
        market_first_error += result.market_first_abs_error
        if result.changed:
            changed_by_experiment[result.selector.experiment] += 1
        if result.baseline_classification != result.market_first_classification:
            transitions[
                (result.baseline_classification, result.market_first_classification)
            ] += 1
            baseline_rank = _CLASSIFICATION_RANK[result.baseline_classification]
            market_rank = _CLASSIFICATION_RANK[result.market_first_classification]
            if market_rank < baseline_rank:
                improvements += 1
            elif market_rank > baseline_rank:
                worsenings += 1
        if result.selector.experiment == "C":
            experiment_c_baseline += result.baseline_abs_error
            experiment_c_market_first += result.market_first_abs_error
            if result.market_first_abs_error < result.baseline_abs_error:
                experiment_c_changes["narrower"] += 1
            elif result.market_first_abs_error > result.baseline_abs_error:
                experiment_c_changes["wider"] += 1
            else:
                experiment_c_changes["unchanged"] += 1

    transition_counts = {
        f"{baseline} -> {market_first}": count
        for (baseline, market_first), count in sorted(transitions.items())
    }
    return CounterfactualSummary(
        total_anchors=len(anchors),
        baseline_counts=baseline_counts,
        market_first_counts=market_first_counts,
        changed_anchors=sum(changed_by_experiment.values()),
        changed_by_experiment=changed_by_experiment,
        transitions=transition_counts,
        improvements=improvements,
        worsenings=worsenings,
        all_anchors_abs_error={
            "baseline": baseline_error,
            "market_first": market_first_error,
        },
        experiment_c_abs_error={
            "baseline": experiment_c_baseline,
            "market_first": experiment_c_market_first,
        },
        experiment_c_changes=experiment_c_changes,
    )


def serialize_cohorts_csv(anchors: Sequence[AnchorResult]) -> bytes:
    """Serialize per-cohort raw outcomes as deterministic gzip CSV bytes."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "anchor_id",
            "cohort",
            "baseline_rate",
            "baseline_success",
            "market_first_rate",
            "market_first_success",
        ]
    )
    for result in anchors:
        anchor_id = result.selector.id
        for cohort in result.cohorts:
            writer.writerow(
                [
                    anchor_id,
                    cohort.cohort,
                    "" if cohort.baseline_rate is None else str(cohort.baseline_rate),
                    "true" if cohort.baseline_success else "false",
                    (
                        ""
                        if cohort.market_first_rate is None
                        else str(cohort.market_first_rate)
                    ),
                    "true" if cohort.market_first_success else "false",
                ]
            )
    return gzip.compress(buffer.getvalue().encode("utf-8"), mtime=0)


def artifact_to_dict(
    artifact: CounterfactualArtifact,
    cohorts_csv_gz_sha256: str,
) -> dict[str, Any]:
    """Serialize the artifact metadata and per-anchor results."""
    summary = artifact.summary
    return {
        "schema_version": SCHEMA_VERSION,
        "meta": {
            "name": "Part 20 market-first counterfactual",
            "description": (
                "Sensitivity experiment for the 46 historical Part 19/20 "
                "Experiments A-D anchors; not an ERN-published methodology."
            ),
            "baseline_recurrence": "V <- (V - C) * g",
            "market_first_recurrence": "V <- V * g - C",
            "classification_order": list(_CLASSIFICATION_ORDER),
            "source": (
                "docs/DECISIONS.md Part 19/20 Difference-Attribution "
                "Variants Are Internal Audit Hypotheses"
            ),
        },
        "provenance": artifact.provenance,
        "summary": {
            "total_anchors": summary.total_anchors,
            "baseline_counts": summary.baseline_counts,
            "market_first_counts": summary.market_first_counts,
            "changed_anchors": summary.changed_anchors,
            "changed_by_experiment": summary.changed_by_experiment,
            "transitions": summary.transitions,
            "improvements": summary.improvements,
            "worsenings": summary.worsenings,
            "all_anchors_abs_error": _decimal_map(summary.all_anchors_abs_error),
            "experiment_c_abs_error": _decimal_map(
                summary.experiment_c_abs_error
            ),
            "experiment_c_changes": summary.experiment_c_changes,
        },
        "anchors": [_anchor_to_dict(result) for result in artifact.anchors],
        "cohorts_csv_gz_sha256": cohorts_csv_gz_sha256,
    }


def compute_provenance(
    *,
    data_dir: Path,
    dataset_label: str,
    manifest: CohortManifest,
    canonical_fixture_path: Path,
    selector_fixture_path: Path,
    ctx: Part20ExecutionContext,
) -> dict[str, Any]:
    """Build deterministic provenance for the artifact."""
    import hashlib

    def digest(path: Path) -> str:
        hasher = hashlib.sha256()
        hasher.update(path.read_bytes())
        return hasher.hexdigest()

    files: dict[str, str] = {}
    for name in _PROVENANCE_FILES:
        path = data_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"missing provenance input: {path}")
        files[name] = digest(path)

    return {
        "dataset_dir": dataset_label,
        "dataset_files": files,
        "manifest_sha256": hashlib.sha256(
            manifest_text(manifest_to_dict(manifest)).encode("utf-8")
        ).hexdigest(),
        "canonical_audit_fixture_sha256": digest(canonical_fixture_path),
        "selector_fixture_sha256": digest(selector_fixture_path),
        "initial_wealth": str(ctx.initial_wealth.amount),
        "expense_ratio": str(ctx.expense_ratio),
        "cape_regime": "HIGH",
        "cohort_population_size": {
            "HIGH": len(ctx.populations.high_dates),
            "LOW": len(ctx.populations.low_dates),
            "ALL": len(ctx.populations.all_dates),
        },
    }


def _compute_percentile_anchor(
    ctx: Part20ExecutionContext,
    growth_factors: GrowthFactorCache,
    selector: CounterfactualSelector,
    anchor: AuditAnchor,
    strategy: Part20Strategy,
    cohorts: Sequence[str],
) -> AnchorResult:
    if anchor.final_value_target is None:
        raise ValueError(f"anchor {selector.id!r} has no final-value target")
    final_value_target = float(anchor.final_value_target)
    initial_value = float(ctx.initial_wealth.amount)
    growth = tuple(
        growth_factors.get(strategy, cohort, selector.horizon_years)[0]
        for cohort in cohorts
    )

    def evaluate(
        candidates: Sequence[BisectionCandidate],
        *,
        market_first: bool,
    ) -> Sequence[bool]:
        return [
            _simulate(
                growth[index],
                initial_value,
                initial_value * float(midpoint) / 12.0,
                final_value_target,
                market_first=market_first,
            )[1]
            for index, midpoint in candidates
        ]

    baseline = bisect_per_pair(
        len(cohorts),
        evaluate=lambda candidates: evaluate(candidates, market_first=False),
    )
    market_first = bisect_per_pair(
        len(cohorts),
        evaluate=lambda candidates: evaluate(candidates, market_first=True),
    )

    baseline_rates = tuple(
        best if best is not None else PART20_SWR_DOMAIN_MIN
        for best in baseline.bests
    )
    market_first_rates = tuple(
        best if best is not None else PART20_SWR_DOMAIN_MIN
        for best in market_first.bests
    )
    failure_probability = _failure_probability(selector.metric)
    baseline_displayed = to_displayed_percent(
        percentile_swrs(baseline_rates)[failure_probability]
    )
    market_first_displayed = to_displayed_percent(
        percentile_swrs(market_first_rates)[failure_probability]
    )
    cohort_results = tuple(
        CohortResult(
            cohort=cohort,
            baseline_rate=baseline_rates[index],
            baseline_success=baseline.bests[index] is not None,
            market_first_rate=market_first_rates[index],
            market_first_success=market_first.bests[index] is not None,
        )
        for index, cohort in enumerate(cohorts)
    )
    return _build_anchor_result(
        selector,
        anchor,
        strategy,
        len(cohorts),
        baseline_displayed,
        market_first_displayed,
        cohort_results,
    )


def _compute_fixed_swr_anchor(
    ctx: Part20ExecutionContext,
    growth_factors: GrowthFactorCache,
    selector: CounterfactualSelector,
    anchor: AuditAnchor,
    strategy: Part20Strategy,
    cohorts: Sequence[str],
) -> AnchorResult:
    if selector.withdrawal_rate is None:
        raise ValueError(f"selector {selector.id!r} has no withdrawal rate")
    initial_value = float(ctx.initial_wealth.amount)
    withdrawal_monthly = initial_value * float(selector.withdrawal_rate) / 12.0
    final_value_target = float(anchor.final_value_target or Decimal(0))
    cohort_results: list[CohortResult] = []
    for cohort in cohorts:
        growth = growth_factors.get(strategy, cohort, selector.horizon_years)[0]
        _, baseline_success = _simulate(
            growth,
            initial_value,
            withdrawal_monthly,
            final_value_target,
            market_first=False,
        )
        _, market_first_success = _simulate(
            growth,
            initial_value,
            withdrawal_monthly,
            final_value_target,
            market_first=True,
        )
        cohort_results.append(
            CohortResult(
                cohort=cohort,
                baseline_rate=selector.withdrawal_rate,
                baseline_success=baseline_success,
                market_first_rate=selector.withdrawal_rate,
                market_first_success=market_first_success,
            )
        )
    total = Decimal(len(cohort_results))
    baseline_failures = sum(
        1 for result in cohort_results if not result.baseline_success
    )
    market_first_failures = sum(
        1 for result in cohort_results if not result.market_first_success
    )
    baseline_displayed = to_displayed_failure_percent(
        Decimal(baseline_failures) / total
    )
    market_first_displayed = to_displayed_failure_percent(
        Decimal(market_first_failures) / total
    )
    return _build_anchor_result(
        selector,
        anchor,
        strategy,
        len(cohort_results),
        baseline_displayed,
        market_first_displayed,
        tuple(cohort_results),
    )


def _build_anchor_result(
    selector: CounterfactualSelector,
    anchor: AuditAnchor,
    strategy: Part20Strategy,
    cohort_count: int,
    baseline_displayed: Decimal,
    market_first_displayed: Decimal,
    cohorts: tuple[CohortResult, ...],
) -> AnchorResult:
    baseline_comparison = compare_anchor(
        anchor,
        baseline_displayed,
        strategy,
        cohort_count,
        "part20_market_first_counterfactual_baseline",
    )
    market_first_comparison = compare_anchor(
        anchor,
        market_first_displayed,
        strategy,
        cohort_count,
        "part20_market_first_counterfactual_market_first",
    )
    return AnchorResult(
        selector=selector,
        anchor=anchor,
        cohort_count=cohort_count,
        baseline_displayed=baseline_displayed,
        market_first_displayed=market_first_displayed,
        baseline_classification=baseline_comparison.classification.kind,
        market_first_classification=market_first_comparison.classification.kind,
        baseline_abs_error=abs(baseline_displayed - anchor.published),
        market_first_abs_error=abs(market_first_displayed - anchor.published),
        changed=baseline_displayed != market_first_displayed,
        cohorts=cohorts,
    )


def _simulate(
    growth_factors: NDArray[np.float64],
    initial_value: float,
    withdrawal_monthly: float,
    final_value_target: float,
    *,
    market_first: bool,
) -> tuple[float, bool]:
    """Run one independent recurrence and apply the final-value criterion."""
    value = initial_value
    if market_first:
        for growth in growth_factors:
            value *= float(growth)
            if value < withdrawal_monthly:
                return 0.0, False
            value -= withdrawal_monthly
    else:
        for growth in growth_factors:
            if value < withdrawal_monthly:
                return 0.0, False
            value = (value - withdrawal_monthly) * float(growth)
    return value, value >= final_value_target * initial_value


def _anchor_to_dict(result: AnchorResult) -> dict[str, Any]:
    selector = result.selector
    return {
        "id": selector.id,
        "experiment": selector.experiment,
        "strategy": selector.strategy,
        "metric": selector.metric,
        "metric_kind": (
            "fixed_swr_failure_rate"
            if selector.metric == "failure_rate"
            else "percentile_search"
        ),
        "horizon_years": selector.horizon_years,
        "final_value_target": str(selector.final_value_target),
        "withdrawal_rate": (
            None
            if selector.withdrawal_rate is None
            else str(selector.withdrawal_rate)
        ),
        "cape_regime": selector.cape_regime,
        "published": str(result.anchor.published),
        "unit": result.anchor.unit,
        "cohort_count": result.cohort_count,
        "baseline_displayed": str(result.baseline_displayed),
        "market_first_displayed": str(result.market_first_displayed),
        "baseline_classification": result.baseline_classification,
        "market_first_classification": result.market_first_classification,
        "baseline_abs_error": str(result.baseline_abs_error),
        "market_first_abs_error": str(result.market_first_abs_error),
        "changed": result.changed,
    }


def _decimal_map(values: Mapping[str, Decimal]) -> dict[str, str]:
    return {key: str(value) for key, value in values.items()}


def _strategy(strategy_id: str) -> Part20Strategy:
    for strategy in part20_strategy_universe():
        if strategy.id == strategy_id:
            return strategy
    raise KeyError(f"unknown Part 20 strategy {strategy_id!r}")


def _cohorts(ctx: Part20ExecutionContext, cape_regime: str) -> tuple[str, ...]:
    if cape_regime == "HIGH":
        return ctx.populations.high_dates
    if cape_regime == "LOW":
        return ctx.populations.low_dates
    raise ValueError(f"unsupported cape regime {cape_regime!r}")


def _failure_probability(metric: str) -> Decimal:
    if metric == "failsafe":
        return Decimal(0)
    if metric.startswith("p") and metric[1:].isdigit():
        probability = Decimal(metric[1:]) / Decimal(100)
        if probability in PART20_FAILURE_PROBABILITIES:
            return probability
    raise ValueError(f"unsupported percentile metric {metric!r}")


def _asset(dataset: Dataset, asset_id: str) -> AssetClass:
    for asset in dataset.snapshots[0].index_levels:
        if asset.id == asset_id:
            return asset
    raise ValueError(f"dataset is missing asset class {asset_id!r}")


def _req_str(mapping: Mapping[str, object], key: str, where: str) -> str:
    raw = mapping.get(key)
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"{where}: {key} must be a non-empty string")
    return raw


def _req_int(mapping: Mapping[str, object], key: str, where: str) -> int:
    raw = mapping.get(key)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{where}: {key} must be an integer")
    return raw


def _req_decimal(mapping: Mapping[str, object], key: str, where: str) -> Decimal:
    raw = mapping.get(key)
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        raise ValueError(f"{where}: {key} must be a decimal value")
    return Decimal(str(raw))


def _opt_decimal(
    mapping: Mapping[str, object], key: str, where: str
) -> Decimal | None:
    raw = mapping.get(key)
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        raise ValueError(f"{where}: {key} must be a decimal value")
    return Decimal(str(raw))
