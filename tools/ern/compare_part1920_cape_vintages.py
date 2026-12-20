#!/usr/bin/env python3
"""Compare recovered publication-time CAPE vintages against canonical CAPE.

Research evidence only: replaces only the CAPE series used to classify
HIGH-CAPE cohorts (CAPE > 20, prior-month observation) and recomputes the
Experiment C fixed-SWR failure-rate anchors.  No canonical data, anchors,
acceptance rules, or production code are modified.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

_TOOL_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TOOL_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from fbf.core.execution import ExecutionOptions  # noqa: E402
from fbf.core.research.part20_pipeline import run_fixed_swr_grid  # noqa: E402
from fbf.core.research.part20_planner import Part20ExecutionContext  # noqa: E402
from fbf.core.research.part20_strategies import (  # noqa: E402
    Part20Strategy,
    part20_strategy_universe,
)
from tests.support.ern.constants import (  # noqa: E402
    CANONICAL_DATA_DIR,
    FIXTURE_DATA_DIR,
)
from tests.support.ern.part20_market_first_counterfactual import (  # noqa: E402
    CounterfactualSelector,
    load_selectors,
)
from tests.support.ern.part1920_cape_vintage import (  # noqa: E402
    VINTAGE_IDS,
    build_canonical_context,
    build_context_from_cape_dir,
    build_vintage_context,
    cape_series_for_dir,
    fixture_dir,
    high_cohorts,
    prepare_canonical_dataset,
)

_SELECTORS_PATH = (
    FIXTURE_DATA_DIR / "part20_market_first_counterfactual_anchors.yaml"
)
_OPTIONS = ExecutionOptions(summary_only=True)


def _previous_month(value: date) -> date:
    if value.month == 1:
        return date(value.year - 1, 12, 1)
    return date(value.year, value.month - 1, 1)


def _experiment_c_selectors(anchor_ids: list[str]) -> tuple[CounterfactualSelector, ...]:
    selectors = tuple(
        selector
        for selector in load_selectors(_SELECTORS_PATH)
        if selector.experiment == "C" and selector.metric == "failure_rate"
    )
    if not anchor_ids:
        return selectors
    wanted = set(anchor_ids)
    known = {selector.id for selector in selectors}
    unknown = sorted(wanted - known)
    if unknown:
        raise ValueError(f"unknown Experiment C failure-rate anchors: {', '.join(unknown)}")
    return tuple(selector for selector in selectors if selector.id in wanted)


def _failure_rate(
    ctx: Part20ExecutionContext,
    strategy: Part20Strategy,
    selector: CounterfactualSelector,
) -> tuple[int, int, Decimal]:
    withdrawal_rate = selector.withdrawal_rate
    if withdrawal_rate is None:
        raise ValueError(f"{selector.id} has no withdrawal rate")
    cells = run_fixed_swr_grid(
        ctx=ctx,
        strategies=(strategy,),
        cohort_dates=ctx.populations.high_dates,
        horizon_years=selector.horizon_years,
        withdrawal_rates=(withdrawal_rate,),
        final_value_target=selector.final_value_target,
        population="HIGH",
        options=_OPTIONS,
    )
    if len(cells) != 1:
        raise RuntimeError(f"expected one cell for {selector.id}, got {len(cells)}")
    cell = cells[0]
    return cell.failures, cell.total_cohorts, cell.failure_rate * Decimal("100")


def _print_membership_changes(
    canonical_high: set[str],
    recovered_high: set[str],
    vintage_id: str,
) -> None:
    canonical_cape = cape_series_for_dir(CANONICAL_DATA_DIR)
    recovered_cape = cape_series_for_dir(fixture_dir(vintage_id))
    print(f"\nMembership changes vs canonical ({vintage_id}):")
    print("  cohort       prior-month   current   recovered  transition")
    for cohort in sorted(canonical_high - recovered_high):
        prior = _previous_month(date.fromisoformat(cohort)).isoformat()
        print(
            f"  {cohort}  {prior}  "
            f"{canonical_cape[prior]:>8.4f}  {recovered_cape[prior]:>9.4f}  "
            "current-only (HIGH -> LOW)"
        )
    for cohort in sorted(recovered_high - canonical_high):
        prior = _previous_month(date.fromisoformat(cohort)).isoformat()
        print(
            f"  {cohort}  {prior}  "
            f"{canonical_cape[prior]:>8.4f}  {recovered_cape[prior]:>9.4f}  "
            "recovered-only (LOW -> HIGH)"
        )


def _print_anchor_table(
    selectors: tuple[CounterfactualSelector, ...],
    current_rates: dict[str, tuple[int, int, Decimal]],
    vintage_rates: dict[str, dict[str, tuple[int, int, Decimal]]],
) -> None:
    header = (
        f"{'Anchor':<6} {'H':>2} {'SWR':>6} {'Published':>9} "
        f"{'Current':>18}"
    )
    for vintage_id in VINTAGE_IDS:
        header += f" {vintage_id:>26} {'delta':>7}"
    print(header)
    max_delta = Decimal("0")
    max_anchor = ""
    for selector in selectors:
        failures, total, rate = current_rates[selector.id]
        withdrawal_rate = selector.withdrawal_rate
        if withdrawal_rate is None:
            raise ValueError(f"{selector.id} has no withdrawal rate")
        row = (
            f"{selector.id:<6} {selector.horizon_years:>2} "
            f"{withdrawal_rate * Decimal('100'):>5.2f}% "
            f"{selector.published:>9.1f} "
            f"{rate:>6.2f}% ({failures:>3}/{total})"
        )
        for vintage_id in VINTAGE_IDS:
            v_failures, v_total, v_rate = vintage_rates[vintage_id][selector.id]
            delta = v_rate - rate
            if abs(delta) > abs(max_delta):
                max_delta = delta
                max_anchor = selector.id
            row += (
                f" {v_rate:>6.2f}% ({v_failures:>3}/{v_total})"
                f" {delta:>+7.2f}"
            )
        print(row)
    if max_anchor:
        print(
            f"\nLargest vintage delta across displayed anchors: "
            f"{max_delta:+.2f} pp ({max_anchor})"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "anchors",
        nargs="*",
        help="optional Experiment C anchor IDs (for example C02 C05); default: all 25",
    )
    parser.add_argument(
        "--cutoff",
        metavar="YYYY-MM-01",
        help="optional historical data cutoff for data-vintage sensitivity",
    )
    args = parser.parse_args(argv)
    selectors = _experiment_c_selectors(list(args.anchors))
    cutoff = None if args.cutoff is None else date.fromisoformat(args.cutoff)
    if cutoff is not None and cutoff.day != 1:
        parser.error("--cutoff must be the first day of a month")

    prepared = prepare_canonical_dataset(cutoff)
    if cutoff is None:
        current_ctx = build_canonical_context()
    else:
        current_ctx = build_context_from_cape_dir(CANONICAL_DATA_DIR, prepared=prepared)
    canonical_high = high_cohorts(current_ctx)
    print(f"Historical data cutoff: {prepared.metadata.historical_data_cutoff}")
    print(f"Canonical HIGH-CAPE cohorts: {len(canonical_high)}")
    print("Publication-time fixtures:")

    vintage_contexts: dict[str, Part20ExecutionContext] = {}
    recovered_highs: dict[str, set[str]] = {}
    for vintage_id in VINTAGE_IDS:
        ctx = build_vintage_context(vintage_id, prepared=prepared)
        vintage_contexts[vintage_id] = ctx
        recovered = high_cohorts(ctx)
        recovered_highs[vintage_id] = recovered
        print(
            f"  {vintage_id}: {len(recovered)} HIGH cohorts | "
            f"current-only={len(canonical_high - recovered)} "
            f"recovered-only={len(recovered - canonical_high)}"
        )

    first_high = recovered_highs[VINTAGE_IDS[0]]
    if all(high == first_high for high in recovered_highs.values()):
        print("  All recovered publication-time vintages have an identical HIGH set.")
    else:
        print("  WARNING: recovered vintages differ in HIGH membership.")
    _print_membership_changes(canonical_high, first_high, VINTAGE_IDS[0])

    strategies = {strategy.id: strategy for strategy in part20_strategy_universe()}
    current_rates: dict[str, tuple[int, int, Decimal]] = {}
    for selector in selectors:
        current_rates[selector.id] = _failure_rate(
            current_ctx,
            strategies[selector.strategy],
            selector,
        )

    vintage_rates: dict[str, dict[str, tuple[int, int, Decimal]]] = {}
    for vintage_id, ctx in vintage_contexts.items():
        vintage_rates[vintage_id] = {
            selector.id: _failure_rate(
                ctx,
                strategies[selector.strategy],
                selector,
            )
            for selector in selectors
        }

    print("\nExperiment C fixed-SWR failure rates (HIGH-CAPE population):")
    _print_anchor_table(selectors, current_rates, vintage_rates)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
