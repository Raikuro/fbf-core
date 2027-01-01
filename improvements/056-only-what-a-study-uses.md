# 056 - Keep in the Package Only What a Study Uses

- **Status:** in progress
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** D053, 054

## Motivation

`research/` has 5,300 lines, a quarter of the package, and no production code of the four repositories imports it: every
caller is a test or a tool of Core. Most of it repeats what a normal study does today:

- `part42_plan.py` and `part42_pipeline.py` (1,000 lines) are a second copy of the builder of studies with one more year.
  `test_part42_declared_scenarios.py` already proves equal results for the ten scenarios, on three cohorts. The copies have
  diverged: `part42_pipeline.py:180-190` classifies the CAPE by the month of the cohort, and Part 20 by the month before.
- The public path of Part 3 (`part3_*.py`, 920 lines) gives the units of `ern_part3_replication.yaml`. It has a defect:
  `part3_study.py:77,87` uses `config.expense_ratio or PART3_EXPENSE_RATIO`, so a fee of 0 becomes 0.05 % without saying so.
- `part19_pipeline.py` and `part19_strategies.py` (416 lines) only wrap Part 20.
- `cohort_manifest.py` writes an object to a JSON file and reads it back, because one function takes a path.
- `part49_aggregation.py` (about 300 lines) is used only by its own tests. So is `part49_preliminary.py`, but it is the only check of the 18
  published values of table 01 of Part 49.

D053 keeps `research/` in this package because another package would add work. That reason stays: the proposal is to delete the
copies and to move the rest to the tests, not to make a package.

## Proposal

In this order, each one in its own change:

1. Delete `part49_aggregation.py`, the wrapper of Part 19, and the trip of the manifest through a file. Move `part49_preliminary.py` to the
   tests, with its 18 values.
2. Delete the path of Part 42, after comparing all its cohorts with `build_study_plan`. The ten scenarios become studies.
3. Delete the public path of Part 3: `cohort_start_states` gives its groups by CAPE for any study. Compare the published figures of each group of Parts 3, 19, 20, and 42 with normal studies.
4. Move what remains, which checks the articles (Part 20 and Experiment E), to `tests/support/ern/`.
5. Consider deleting `run_percentile_search`: production offers `highest_withdrawal_rates`, and `test_article_rates.py` checks more
   strictly. First check that it covers the same horizons, targets, and populations.

It would take about 5,000 lines out of the package, about half of them deleted.

## Risks

- A last digit could change in Part 42, whose scenarios without another year use another base for the withdrawal (D007).
- `fbf.core.research` is public (Tier 2), though nobody uses it.

## Acceptance criteria

- [ ] `src/` has no code that only tests use to reproduce an article
- [ ] Every published value that is checked today is still checked, against the production path
- [ ] The results of Parts 3, 19, 20, and 42 are compared before and after, for all their cohorts
- [ ] A fee of 0 is respected
