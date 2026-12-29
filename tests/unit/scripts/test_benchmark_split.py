"""Splitting a study keeps its results, and splitting by cohort repeats no work."""

from __future__ import annotations

from functools import cache

import pytest

from fbf.core.research.part19_strategies import part19_experiment_b_strategies
from tests.support.ern.verified_manifest import verified_manifest_path
from tools import benchmark_split as bench

_BATCH_COHORTS = (1, 2)


@cache
def _run(case: str, split: str) -> bench.SplitResult:
    strategies = part19_experiment_b_strategies()
    static = [strategy for strategy in strategies if strategy.kind == "static"]
    glidepaths = [strategy for strategy in strategies if strategy.kind == "glidepath"]
    return bench.run_split(
        case,
        split,
        cohorts=3,
        manifest_path=verified_manifest_path(),
        strategies=(static[0], *glidepaths[:2]),
    )


def _work(result: bench.SplitResult) -> tuple[int, ...]:
    return (result.trajectories, result.month_work, result.gf_hits, result.gf_misses)


@pytest.mark.parametrize(
    ("case", "split"),
    [(case, split) for case in bench.CASES for split in bench.case_splits(case, _BATCH_COHORTS)],
)
def test_every_split_gives_the_results_of_the_whole_study(case: str, split: str) -> None:
    whole = _run(case, "whole")
    result = _run(case, split)

    assert result.digest == whole.digest
    assert result.units == whole.units > 0
    assert (result.batches > 1) is (split != "whole")


@pytest.mark.parametrize("size", _BATCH_COHORTS)
@pytest.mark.parametrize("case", bench.CASES)
def test_cohort_batches_repeat_no_work(case: str, size: int) -> None:
    assert _work(_run(case, f"cohorts:{size}")) == _work(_run(case, "whole"))


@pytest.mark.parametrize("case", [case for case in bench.CASES if case != "search"])
def test_target_batches_repeat_trajectories(case: str) -> None:
    whole = _run(case, "whole")
    split = _run(case, "target")

    assert split.trajectories == split.batches * whole.trajectories
    assert split.month_work == split.batches * whole.month_work


@pytest.mark.parametrize(
    ("case", "split"), [("constant", "horizon"), ("glidepath", "rate"), ("search", "step")]
)
def test_other_batches_repeat_growth_factors(case: str, split: str) -> None:
    whole = _run(case, "whole")
    result = _run(case, split)

    # A whole study simulates only the longest horizon of each path.
    if split == "horizon":
        assert result.month_work > whole.month_work
    else:
        assert result.month_work == whole.month_work
    assert result.gf_misses > whole.gf_misses


def test_digest_depends_on_every_outcome_but_not_on_the_order() -> None:
    first, second = bench.outcome_hash("a", True), bench.outcome_hash("b", True)

    assert bench.outcome_digest([first, second]) == bench.outcome_digest([second, first])
    assert bench.outcome_digest([first, second]) != bench.outcome_digest(
        [first, bench.outcome_hash("b", False)]
    )
