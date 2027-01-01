# 057 - One Executor for the Debt Studies

- **Status:** approved
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-31
- **Related:** D053, 054

## Motivation

The calculation is already shared: Part 49, its variant that never rebalances, and Part 52 call the same kernel, `_simulate_spending`, and only
loans to invest have another, because they are another model (D053). What is repeated is the code around it. `part49_numba_executor.py:207-239`,
`part49_buy_and_hold_numba_executor.py:205-237`, `part52_numba_executor.py:257-288`, and `loans_numba_executor.py:199-226` have the
same constructor, `report`, and `execute`. `execution/__init__.py` repeats "all eligible, then construct" five times. A new kind of
study needs a new class and a new block. The rule of the monthly real rate is written in the modules of Part 49 and Part 52.

## Proposal

One executor that receives the family, a loop over the families in the selection, one family for both Part 49 allocations,
and one function for the real rate. About 270 lines less.

## Risks

- The arguments of the kernels must not change, so that no digit does.
- A plan that mixes both allocations of Part 49 is refused today: decide whether to keep that. Keep the one that never rebalances, for
  studies of the owner (2027-01-01), although no article needs it: Part 49 calls its portfolio "buy-and-hold", but [rebalances it every month](../docs/ERN_METHODOLOGY.md#part-49--using-leverage-in-retirement).
- `tools/benchmark_split.py` reads the names of the metrics.

## Acceptance criteria

- [ ] One class for the four families, and one block to select
- [ ] Every result is equal before and after, and the time does not grow by more than 2 %
