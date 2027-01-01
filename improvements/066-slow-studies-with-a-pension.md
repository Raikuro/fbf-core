# 066 - Studies With a Pension Recalculate the Same Amounts for Every Rate

- **Status:** done on 2027-01-01
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2027-01-01
- **Related:** D053

## Motivation

The same 2,410 simulations of 50 years take 0.6 seconds without a pension and 6.6 with one, measured under the
profiler on 2027-01-01. About 90 % of the second is one generator in `numba_executor.py`, which calculates the net
withdrawal of every month with `Money` and `CashFlowSchedule.amount_at`, once for each simulation: 1.4 million times.
The pension of a month is the same for all the withdrawal rates of a cohort.

## Proposal

A month has one of four net amounts: with or without a withdrawal, and with or without the pension. Calculate each once for
each simulation, in decimals as before, and repeat it.

## Risks

None for the figures: the subtraction is still of decimals, before the conversion to floating point.

## Tests

The results of the four studies of Part 42 with a pension, before and after, equal in every value.

## Acceptance criteria

- [x] Equal results: the 166,944 simulations of the four studies, and 1,056 whole timelines
- [x] Time before and after, without the profiler: 2,472 simulations of 50 years take 0.27 seconds instead of 2.73, and 0.19 without a pension
