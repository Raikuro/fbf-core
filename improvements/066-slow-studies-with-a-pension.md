# 066 - Studies With a Pension Recalculate the Same Amounts for Every Rate

- **Status:** proposed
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

Calculate the monthly amounts of the schedule once for each schedule and length, and subtract them from the withdrawal.

## Risks

The subtraction is now of decimals, before the conversion to floating point. Doing it after could change the last digit.

## Tests

The results of the four studies of Part 42 with a pension, before and after, equal in every value.

## Acceptance criteria

- [ ] Equal results
- [ ] Time before and after, without the profiler
