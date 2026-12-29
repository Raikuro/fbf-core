# 030 - Compile the Drawdown Calculation

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-29
- **Related:** D005, D045

## Motivation
`compute_drawdown` in `src/fbf/core/execution/strategies/drawdown.py` is a Python loop over the
months of each path, and the largest part of the execution time: before D005 was applied, a
profile gave it about 70 % of the time of constant studies and 60 % of glidepaths. A Numba
prototype of the same loop took 2.6 microseconds for each path of 721 months instead of 392, with
bit-for-bit equal drawdowns in 600 random paths.

## Proposal
Move the loop into a Numba kernel and keep `compute_drawdown` as its only entry point, with the
same errors. Give the executors only the maximum when no timeline is requested.

## Risks
Operations in another order would change the last digits. The kernel must report every condition
that now raises `ValueError`.

## Tests
- Equal results, without tolerance, against an independent Python reference, for both flow timings.
- Every condition that raises an error still does.

## Acceptance criteria
- [ ] The results do not change
- [ ] Time before and after is recorded for each executor
- [ ] D005 and D045 have new times, and the batch size is checked again
- [ ] Automated test
