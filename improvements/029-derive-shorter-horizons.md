# 029 - Simulate Only the Longest Horizon of Each Path

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-29
- **Related:** D045; [Multi-Horizon Execution](../docs/DECISIONS.md#multi-horizon-execution) (D005)

## Motivation
D005 and `docs/DESIGN.md` say that only the longest horizon runs and that shorter ones are cut
from it, with about 3 times less month-work. The executors do not do this: they share the
growth factors, but run the kernel once for each horizon (`contexts_by_horizon` in
`numba_executor.py` and `_debt_execution.py`). With 30, 40, 50, and 60 years, they simulate
2,164 months for each path instead of 721. The results are correct; only the time and the
documents are affected.

## Proposal
Run the kernel once for each path, with its longest horizon, and derive the shorter ones from it.
Measure before and after with `tools/benchmark_split.py`. If an executor gains nothing, leave it as
it is and say so in D005.

## Risks
A shorter horizon must keep its own final value, failure month, and drawdown. The debt kernels
treat the last month of each horizon differently.

## Tests
- Every horizon gives the same results as when it runs alone.

## Acceptance criteria
- [x] The results do not change
- [x] Time before and after is recorded for each executor
- [x] The code, D005, and `docs/DESIGN.md` agree
- [x] D045 has new times, and its batch size is checked again
- [x] Automated test

## Resolution
The generic executor derives shorter horizons and their drawdown. The debt executors keep one
kernel run for each horizon and share the prepared rates and prices. Times are in D005 and D045;
the batch size stays at 20,000. `tests/unit/strategies/test_horizon_derivation.py` checks it.
