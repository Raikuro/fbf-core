#!/usr/bin/env python3
"""Compare a study run whole with the same study split into batches.

Every batch is built and run with new caches, as a separate worker would do, but the
batches of one split run one after the other in one process. Each measurement uses its own
child process, so its peak memory is its own. See docs/PROFILING.md.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import resource
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from fbf.core.execution.pipeline.simulation import SimulationResult
    from fbf.core.research.part20_strategies import Part20Strategy
    from fbf.core.study import BuiltStudy, StudyConfiguration
    from fbf.core.study.plan import PlannedSimulationUnit

_REPO_ROOT = Path(__file__).resolve().parents[1]
# A checkout must measure its own code, not the editable install of another one.
sys.path[:0] = [str(_REPO_ROOT), str(_REPO_ROOT / "src")]

DEFAULT_DATA_DIR = _REPO_ROOT / "data" / "inputs" / "ern"
_COHORT_HORIZON_YEARS = 60

# Case -> prefix of the metrics that its executor records.
CASES = {
    "constant": "numba",
    "glidepath": "numba",
    "part49": "part49",
    "part49-buy-and-hold": "part49_bh",
    "part52": "part52",
    "search": "numba",
}
# Split -> field of StudyConfiguration that holds the values of that parameter.
_AXES = {
    "allocation": "allocation_policy_values",
    "glidepath": "explicit_configurations",
    "rate": "withdrawal_policy_values",
    "horizon": "horizon_years",
    "target": "final_value_target_values",
    "interest": "debt_interest_rate_values",
    "borrow": "debt_borrow_pct_values",
    "threshold": "debt_drawdown_threshold_values",
}


@dataclass(frozen=True)
class SplitResult:
    """Work, cost, and results of one split.

    ``trajectories`` counts paths before the horizon is applied, so paths that differ only
    in the horizon count once in a whole run. ``month_work`` counts simulated months.
    """

    digest: str
    units: int
    batches: int
    trajectories: int
    month_work: int
    gf_hits: int
    gf_misses: int
    build_seconds: float
    execute_seconds: float
    peak_memory_mb: float
    fixed_cost: dict[str, float]

    @property
    def seconds(self) -> float:
        return self.build_seconds + self.execute_seconds


@dataclass
class _Totals:
    """Profiler that adds the metrics of every executor call, and the other sums."""

    metrics: dict[str, int | float] = field(default_factory=dict)
    outcomes: list[bytes] = field(default_factory=list)
    batches: int = 0
    build_seconds: float = 0.0
    execute_seconds: float = 0.0

    def start(self, phase: str) -> None: ...

    def stop(self, phase: str) -> None: ...

    def record(self, key: str, value: int | float) -> None:
        self.metrics[key] = self.metrics.get(key, 0) + value

    def get_report(self) -> Any:
        raise NotImplementedError

    def result(self, case: str, fixed_cost: dict[str, float]) -> SplitResult:
        prefix = CASES[case]
        return SplitResult(
            digest=outcome_digest(self.outcomes),
            units=len(self.outcomes),
            batches=self.batches,
            trajectories=int(self.metrics[f"{prefix}_groups"]),
            month_work=int(self.metrics[f"{prefix}_month_work"]),
            gf_hits=int(self.metrics[f"{prefix}_gf_cache_hits"]),
            gf_misses=int(self.metrics[f"{prefix}_gf_cache_misses"]),
            build_seconds=self.build_seconds,
            execute_seconds=self.execute_seconds,
            peak_memory_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
            fixed_cost=fixed_cost,
        )


def outcome_hash(*values: object) -> bytes:
    """Reduce one outcome to a few bytes, so that keeping it does not hide the memory of a run."""
    return hashlib.blake2b(repr(values).encode(), digest_size=16).digest()


def _unit_hash(unit: PlannedSimulationUnit, simulation: SimulationResult) -> bytes:
    stats = simulation.statistics
    assert stats is not None
    assert stats.final_wealth is not None
    return outcome_hash(
        unit.cohort.start_date,
        sorted(unit.parameter_config.items()),
        stats.success,
        stats.failure_month,
        stats.failure_state,
        stats.final_wealth.amount,
    )


def outcome_digest(outcomes: Iterable[bytes]) -> str:
    """Return one digest of all outcomes, whatever their order."""
    return hashlib.sha256(b"".join(sorted(outcomes))).hexdigest()


def _evenly_spaced[T](items: Sequence[T], count: int) -> tuple[T, ...]:
    if count >= len(items):
        return tuple(items)
    if count == 1:
        return (items[0],)
    return tuple(items[round(i * (len(items) - 1) / (count - 1))] for i in range(count))


def _chunks[T](items: Sequence[T], split: str) -> Iterator[Sequence[T]]:
    """Return the batches of ``cohorts:K``, or one batch for any other split."""
    size = int(split.removeprefix("cohorts:")) if split.startswith("cohorts:") else len(items)
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _case_configuration(case: str) -> StudyConfiguration:
    """Return a shipped study with more values, so that every split has work to reuse."""
    from fbf.core.study import StudyConfiguration

    def shipped(name: str, **changes: Any) -> StudyConfiguration:
        study = StudyConfiguration.from_mapping(
            yaml.safe_load(
                (_REPO_ROOT / "examples" / "studies" / name).read_text(
                    encoding="utf-8"
                )
            )
        )
        # A shorter horizon alone would have more cohorts than the whole study.
        return replace(study, cohort_horizon_years=_COHORT_HORIZON_YEARS, **changes)

    zero, quarter = Decimal(0), Decimal("0.25")
    if case == "constant":
        return shipped(
            "ern_grid.yaml", final_value_target_values=(zero, Decimal("0.5"), Decimal(1))
        )
    if case == "glidepath":
        study = shipped(
            "ern_part19.yaml",
            horizon_years=(30, 60),
            withdrawal_policy_values=(Decimal("0.035"), Decimal("0.04")),
        )
        return replace(
            study,
            explicit_configurations=tuple(
                entry for entry in study.explicit_configurations or () if "start_equity" in entry
            ),
        )
    if case in ("part49", "part49-buy-and-hold"):
        study = shipped(
            "ern_part49.yaml",
            horizon_years=(20, 30),
            withdrawal_policy_values=(Decimal("0.03"), Decimal("0.04")),
            final_value_target_values=(zero, quarter),
        )
        if case == "part49":
            return study
        return replace(study, allocation_policy_type="BuyAndHoldAllocationPolicy")
    if case == "part52":
        return shipped(
            "ern_part52.yaml",
            horizon_years=(20, 30),
            withdrawal_policy_values=(Decimal("0.03"), Decimal("0.0358")),
            final_value_target_values=(zero, quarter),
        )
    raise ValueError(f"unknown study case: {case!r}")


def case_splits(case: str, batch_cohorts: Sequence[int]) -> tuple[str, ...]:
    """Return every split of a case: whole, by cohorts, and by each parameter."""
    splits = ("whole", *(f"cohorts:{size}" for size in batch_cohorts))
    if case == "search":
        return (*splits, "strategy", "step")
    study = _case_configuration(case)
    return (*splits, *(axis for axis, name in _AXES.items() if len(getattr(study, name) or ()) > 1))


def _import_core() -> float:
    started = perf_counter()
    import numba  # noqa: F401

    import fbf.core.execution.strategies.numba_kernel
    import fbf.core.research.part20_pipeline  # noqa: F401

    return perf_counter() - started


def _run_study(case: str, split: str, cohorts: int, data_dir: Path) -> SplitResult:
    fixed_cost = {"import": _import_core()}
    from fbf.core.datasets import ProjectionConfig, prepare_ern_dataset
    from fbf.core.domain.model.money import Currency, Money
    from fbf.core.execution import ExecutionOptions, execute_study_plan
    from fbf.core.study import build_study_plan
    from fbf.core.study.builder import build_cohort_specs

    started = perf_counter()
    prepared = prepare_ern_dataset(data_dir)
    fixed_cost["dataset"] = perf_counter() - started
    study = _case_configuration(case)
    # With a dataset given, the federal funds rates need the end of its historical part.
    study = replace(
        study,
        projection_config=replace(
            study.projection_config or ProjectionConfig(),
            historical_data_cutoff=prepared.metadata.historical_data_cutoff,
        ),
    )
    selected = _evenly_spaced(
        [
            cohort.start_date
            for cohort in build_cohort_specs(prepared.dataset, _COHORT_HORIZON_YEARS * 12 + 1)
        ],
        cohorts,
    )

    def build(batch: StudyConfiguration, dates: Sequence[date]) -> BuiltStudy:
        allowed = frozenset(dates)
        return build_study_plan(
            batch,
            str(data_dir),
            Money(Decimal(1000000), Currency.EUR),
            dataset=prepared.dataset,
            cohort_filter=lambda cohort: cohort.start_date in allowed,
        )

    totals = _Totals()
    options = ExecutionOptions(summary_only=True, profiler=totals)

    started = perf_counter()
    first = build(study, selected[:1])
    fixed_cost["plan"] = perf_counter() - started
    fixed_cost["first_kernel"] = _first_run_cost(
        lambda: execute_study_plan(first, ExecutionOptions(summary_only=True))
    )

    changes: list[dict[str, Any]] = [{}]
    if split in _AXES:
        changes = [{_AXES[split]: (value,)} for value in getattr(study, _AXES[split])]
    for change in changes:
        for dates in _chunks(selected, split):
            started = perf_counter()
            built = build(replace(study, **change), dates)
            executed = perf_counter()
            result = execute_study_plan(built, options)
            totals.execute_seconds += perf_counter() - executed
            totals.build_seconds += executed - started
            totals.batches += 1
            for unit, simulation in zip(built.plan.units, result.results, strict=True):
                totals.outcomes.append(_unit_hash(unit, simulation))
            del built, result, unit, simulation
            gc.collect()
    return totals.result(case, fixed_cost)


def _first_run_cost(run: Any) -> float:
    """Return what the first call costs above the second: loading the compiled kernels."""
    started = perf_counter()
    run()
    middle = perf_counter()
    run()
    return max(0.0, (middle - started) - (perf_counter() - middle))


def default_search_strategies() -> tuple[Part20Strategy, ...]:
    from fbf.core.research.part19_strategies import part19_experiment_b_strategies

    strategies = part19_experiment_b_strategies()
    return (
        *_evenly_spaced([s for s in strategies if s.kind == "static"], 3),
        *_evenly_spaced([s for s in strategies if s.kind == "glidepath"], 6),
    )


def _run_search(
    split: str,
    cohorts: int,
    data_dir: Path,
    manifest_path: Path,
    strategies: Sequence[Part20Strategy] | None,
) -> SplitResult:
    fixed_cost = {"import": _import_core()}
    from fbf.core.datasets import load_canonical_dataset
    from fbf.core.execution import ExecutionOptions
    from fbf.core.research.part20_pipeline import run_percentile_search
    from fbf.core.research.part20_planner import Part20ExecutionContext

    zero = Decimal(0)
    strategies = strategies or default_search_strategies()
    started = perf_counter()
    trajectory = load_canonical_dataset(data_dir)
    context = Part20ExecutionContext.create(manifest_path, trajectory)
    fixed_cost["dataset"] = perf_counter() - started
    selected = _evenly_spaced(context.populations.all_dates, cohorts)

    started = perf_counter()
    first = context.build_units(
        rows=[(strategy, selected[0], Decimal("0.04")) for strategy in strategies],
        horizon_months=_COHORT_HORIZON_YEARS * 12 + 1,
        final_value_target=zero,
        step_label="fixed_cost",
    )
    fixed_cost["plan"] = perf_counter() - started

    def run_first() -> None:
        context.glidepath_gf_cache.clear()
        context.execute(first, ExecutionOptions(summary_only=True))

    fixed_cost["first_kernel"] = _first_run_cost(run_first)

    def clear_cache(_label: str, _step: int) -> None:
        """Lose the cache between iterations, as one queued batch for each would do."""
        context.glidepath_gf_cache.clear()

    totals = _Totals()
    groups = [(strategy,) for strategy in strategies] if split == "strategy" else [strategies]
    for group in groups:
        for dates in _chunks(selected, split):
            started = perf_counter()
            context = Part20ExecutionContext.create(manifest_path, trajectory)
            executed = perf_counter()
            results = run_percentile_search(
                context,
                group,
                dates,
                horizon_years=_COHORT_HORIZON_YEARS,
                final_value_target=zero,
                cape_regime="ALL",
                options=ExecutionOptions(summary_only=True, profiler=totals),
                step_label="benchmark",
                on_step=clear_cache if split == "step" else None,
            )
            totals.execute_seconds += perf_counter() - executed
            totals.build_seconds += executed - started
            totals.batches += context.stats.executions if split == "step" else 1
            for found in results.values():
                totals.outcomes.extend(
                    outcome_hash(found.strategy_id, day, rate)
                    for day, rate in zip(found.cohort_dates, found.per_cohort_swrs, strict=True)
                )
    return totals.result("search", fixed_cost)


def run_split(
    case: str,
    split: str,
    *,
    cohorts: int,
    data_dir: Path = DEFAULT_DATA_DIR,
    manifest_path: Path | None = None,
    strategies: Sequence[Part20Strategy] | None = None,
) -> SplitResult:
    """Run one split of one case in this process. Only ``search`` uses the last two arguments."""
    if case != "search":
        return _run_study(case, split, cohorts, data_dir)
    if manifest_path is None:
        raise ValueError("the search needs a cohort manifest")
    return _run_search(split, cohorts, data_dir, manifest_path, strategies)


def _measure(
    case: str, split: str, args: argparse.Namespace, manifest_path: Path
) -> SplitResult:
    """Repeat one split in child processes: lowest times and highest memory."""
    command = [sys.executable, __file__, "--probe", case, split, str(manifest_path)]
    command += ["--cohorts", str(args.cohorts), "--data-dir", str(args.data_dir)]
    runs = []
    for _ in range(args.repeat):
        child = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True)
        runs.append(SplitResult(**json.loads(child.stdout)))
    fastest = min(runs, key=lambda run: run.seconds)
    return replace(
        fastest,
        peak_memory_mb=max(run.peak_memory_mb for run in runs),
        fixed_cost={
            stage: min(run.fixed_cost[stage] for run in runs) for stage in fastest.fixed_cost
        },
    )


def _table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    lines = [header, ["---", *["---:"] * (len(header) - 1)], *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def _case_table(results: dict[str, SplitResult]) -> str:
    whole = results["whole"]
    return _table(
        ("Split", "Equal", "Batches", "Seconds", "Time", "Build s", "Peak MB", "Memory",
         "Trajectories", "Months", "Cache hits", "Cache misses"),
        (
            (split, "yes" if run.digest == whole.digest else "NO", run.batches,
             f"{run.seconds:.2f}", f"{run.seconds / whole.seconds:.2f}x",
             f"{run.build_seconds:.2f}", f"{run.peak_memory_mb:.0f}",
             f"{run.peak_memory_mb / whole.peak_memory_mb:.2f}x", run.trajectories,
             run.month_work, run.gf_hits, run.gf_misses)
            for split, run in results.items()
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--case", action="append", choices=tuple(CASES), help="default: all")
    parser.add_argument("--cohorts", type=int, default=120, help="evenly spaced cohorts to run")
    parser.add_argument(
        "--batch-cohorts", action="append", type=int, help="batch size; default: 1, 10, 30"
    )
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--repeat", type=int, default=3, help="child processes for each split")
    parser.add_argument("--json", type=Path, help="also write the measurements to this file")
    parser.add_argument("--probe", nargs=3, help=argparse.SUPPRESS)
    args = parser.parse_args()
    batch_cohorts = args.batch_cohorts or [1, 10, 30]
    if min(args.cohorts, args.repeat, *batch_cohorts) < 1:
        parser.error("--cohorts, --repeat and --batch-cohorts must be positive")

    if args.probe:
        case, split, manifest = args.probe
        result = run_split(
            case, split, cohorts=args.cohorts, data_dir=args.data_dir, manifest_path=Path(manifest)
        )
        print(json.dumps(asdict(result)))
        return 0

    measured: dict[str, dict[str, SplitResult]] = {}
    with tempfile.TemporaryDirectory() as directory:
        manifest_path = Path(directory) / "manifest.json"
        for case in args.case or CASES:
            if case == "search":
                from tools.ern.build_cohort_manifest import build_manifest_file, write_manifest

                write_manifest(build_manifest_file(args.data_dir), manifest_path)
            measured[case] = {
                split: _measure(case, split, args, manifest_path)
                for split in case_splits(case, batch_cohorts)
            }
            units = measured[case]["whole"].units
            print(f"\n## {case}: {units} units\n\n{_case_table(measured[case])}", flush=True)

    stages = ("import", "dataset", "plan", "first_kernel")
    fixed = {case: results["whole"].fixed_cost for case, results in measured.items()}
    print("\n## Fixed cost of a worker, in seconds\n")
    print(
        _table(
            ("Case", *stages, "total"),
            (
                (case, *(f"{cost[stage]:.2f}" for stage in stages), f"{sum(cost.values()):.2f}")
                for case, cost in fixed.items()
            ),
        )
    )
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    case: {split: asdict(run) for split, run in results.items()}
                    for case, results in measured.items()
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    equal = all(
        run.digest == results["whole"].digest
        for results in measured.values()
        for run in results.values()
    )
    return 0 if equal else 1


if __name__ == "__main__":
    raise SystemExit(main())
