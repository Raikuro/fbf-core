# 023 - Optimize Part 52 in Production and Remove the Test-Only Optimizers

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 008, 010, 013, 021, 022; D030 to D033, D042

## Motivation
Part 52 publishes optimized values: the highest withdrawal rate, and its share of borrowing,
that keep three conditions. The article gives them with two decimals, for example 3.91 % and
41.08 % for the 1965 cohort.

The tests contain five ways to solve that problem: scan, gradient, interval, certified, and
exact. With their shared formulas they take 6,942 lines in `tests/support/ern/`, and their
tests about 11,600 more. None calls the production kernel, so they prove facts about a
separate model and nothing about this project. An exact global optimum also adds nothing to
a comparison with two decimals.

Production cannot find those values. `Part52Evaluator` tries borrowing shares from 0 to 50 %
in steps of 10, requires every cohort to succeed, and does not check the three conditions
together. The replication test only checks the published values that it receives as input.

## Proposal
1. Make the production optimizer solve the problem of the article: one cohort, a continuous
   share of borrowing, and the three conditions (lowest net worth, final net worth, and loan
   limit), using the production kernel.
2. Compare it with the published values, and once with the current test-only optimum.
3. Delete the test-only optimizers with their tests, fixtures, extraction tool,
   `research/part52_global_optimality/`, and their sections in `docs/ERN_METHODOLOGY.md` and
   `docs/DEVELOPMENT.md`. Delete D030 to D033 and D042.

Do step 3 before 013, because it removes many of the spreadsheet references.

## Risks
- At a fixed withdrawal rate, the valid shares of borrowing can form separate intervals, so
  a simple binary search can miss the best one.
- The test-only formulas are an independent check of the Part 52 calculation. Before
  deleting them, confirm that another independent check covers borrowing, repayment, and
  interest against the production kernel, and add what is missing.
  `tests/integration/ern/test_debt_oracle.py` does not: it never calls production code, has no
  borrowing or withdrawals, and uses a different monthly order (see 022).
  `tests/unit/execution/debt_recurrence_reference.py` is compared with the kernel, but it
  follows the kernel's own order step by step, so it cannot show that the order is right.
- `Part52Evaluator` is public API. Changing it needs a decision.

## Tests
- The production optimizer gives the published values of the 1965 and 1929 cohorts, or the
  difference is classified.
- The solution meets the three conditions, and a slightly higher rate does not.

## Acceptance criteria
- [ ] Production finds the optimized values of Part 52 without receiving them as input
- [ ] No optimizer exists only for the tests
- [ ] D030 to D033 and D042 are deleted
- [ ] Automated test
