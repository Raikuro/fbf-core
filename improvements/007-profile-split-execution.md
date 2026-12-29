# 007 - Profile How Splitting a Study Affects Performance

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** `docs/PROFILING.md`; Multi-Horizon Execution; Evaluation Dimensions vs Simulation Dimensions

## Motivation
Studies will be split into queued batches. Executors reuse work inside one call: shorter
horizons come from the longest one, final-value targets share a trajectory, and growth
factors are cached. A bad split repeats that work.

The profiler reports the phases of one execution. It does not compare ways to split a
study, or show the reuse lost and the fixed cost of each worker.

## Proposal
Add a benchmark that runs one plan whole and split in several ways, and reports for each:
time, peak memory, distinct trajectories computed, cache hits and misses, and the fixed
cost per worker (imports, dataset loading, plan building, first kernel call).

Cover the constant, glidepath, Part 49, and Part 52 executors, and the withdrawal-rate
search, which shares a cache between iterations. Use the results to set the split axis
and the batch size.

## Risks
Timings vary between machines. Tests should check counts of repeated work, not seconds.

## Tests
- Every split returns the same results as the whole plan.
- Splitting by cohort computes no additional trajectories.

## Acceptance criteria
- [x] One command compares whole and split execution for every executor family
- [x] The split axis and the batch size are recorded in a decision, with the measurements
- [x] Automated test

## Resolution
`tools/benchmark_split.py` compares the splits, and D045 records the decision. The executor now
also counts the cache hits and misses of glidepath growth factors.
