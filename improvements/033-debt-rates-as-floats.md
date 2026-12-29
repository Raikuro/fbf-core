# 033 - Keep the Monthly Rates of Debt Studies as Floats

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-29
- **Related:** D046

## Motivation
`execute_debt_study` keeps the monthly rates of every cohort, interest rate, and horizon as tuples of
`Decimal` until the end of the call, and then converts them to floats for the kernel. They take about
137 bytes for each month: in Part 49, with 1,739 cohorts and three rates, about 250 of the 306 MB that
the run adds to the process. An array of floats takes 8 bytes for each month.

## Proposal
Convert each series to an array when it is calculated, or free the series of a cohort when its paths end.
Comparing two series must still separate every pair that it separates now.

## Risks
- Two rates that differ only as `Decimal` would be equal as floats. The kernel already receives floats, so
  the results would be the same, but check it.

## Tests
- Results of Parts 49 and 52 bit-for-bit equal to those of the old code.
- Peak memory before and after, with `tools/measure_memory.py`.

## Acceptance criteria
- [x] Lower peak in Parts 49 and 52, with equal results
- [x] Costs of D046 fitted again
- [x] Automated test

## Resolution
Each series becomes a float array when it is calculated. Series that differ only as `Decimal` now share
a path, which is the one the kernel gave to both. Whole-study peak, old and new: Part 49, 468 and
231 MiB; Part 52, 374 and 298. Results are bit-for-bit equal in both studies, in variants with
buy and hold, fixed rates, and the on-track rule, and in a sample with monthly values. A month of
rates now costs 9 bytes in the estimate instead of 137, so the memory test fails if the decimals return.
