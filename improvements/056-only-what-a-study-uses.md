# 056 - Keep in the Package Only What a Study Uses

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** D053, 054

## Motivation

`research/` has 5,300 lines, a quarter of the package, and no production code of the four repositories imports it: every
caller is a test or a tool of Core. Most of it repeats what a normal study does today:

- Part 20 and Experiment E, which only the tests and the tools use.

D053 keeps `research/` in this package because another package would add work. That reason stays: the proposal is to delete the
copies and to move the rest to the tests, not to make a package.

## Proposal

Steps 1 to 3 are done: the copies of Parts 3, 19, and 42 are deleted, and no digit differs in any cohort. What remains:

4. Move what remains, which checks the articles (Part 20 and Experiment E), to `tests/support/ern/`.
5. Consider deleting `run_percentile_search`: production offers `highest_withdrawal_rates`, and `test_article_rates.py` checks more
   strictly. First check that it covers the same horizons, targets, and populations.

It would take about 5,000 lines out of the package, about half of them deleted.

## Risks

- A last digit could change in Part 42, whose scenarios without another year use another base for the withdrawal (D007).
- `fbf.core.research` is public (Tier 2), though nobody uses it.

## Acceptance criteria

- [x] `src/` has no code that only tests use to reproduce an article. `build_prescribed_dataset` and `ReturnSequence` go to card 058
- [x] Every published value that is checked today is still checked. The percentiles of Parts 19 and 20 use the production engine, but not
  `open_study`, which would be much slower (D054)
- [x] The results of Parts 3, 19, 20, and 42 are compared before and after: no digit differs
- [x] A fee of 0 is respected
