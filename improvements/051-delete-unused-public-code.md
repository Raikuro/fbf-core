# 051 - Delete Public Code That Nothing Uses

- **Status:** approved
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-31
- **Related:** 048, 050, D044, D048

## Motivation

Only tests use `SWROptimizer` and `optimize_study_swr` (280 lines, and 770 of tests), since a search for a rate is a study
(D048); `optimize_part52` (218 lines), which finds the best rate and borrowed share of one cohort (D044);
`axis_from_range` and `axis_from_values`; and `StudyConfigurationError`, `DatasetNotFoundError`, and
`OptimizationError`, which nothing raises. `optimize_study_swr` is Tier 1.

## Proposal

Delete them with their tests, and correct section 3.1 of `ARCHITECTURE.md`, which presents that search as a main capability.

On 2026-12-31 the owner saw no reason to keep `optimize_part52`, so it goes too. D044 kept it only to repeat the optimization of the
article, and the purpose is what the engine can do, not to copy the articles (D050). With it go
`evaluate_part52_feasibility`, `prepare_part52_metrics`, `Part52FeasibilityMetrics`, and `out_metrics` in the kernel.

The published pairs of rate and share are still checked, as fixed values. With the author's data, each pair meets the three
conditions of the article, and a rate 0.0001 points higher with the same share does not: checked on 2026-12-31 in all 16,
with a tolerance of $1 and of 0.000001 in the LTV. Calculate the conditions in the test, from the monthly values.

Delete D044 and correct every text that links to it, such as D048 and `ARCHITECTURE.md`, and the part of `ERN_METHODOLOGY.md` on the optimized values and
experiments 52.2 to 52.4.

## Risks

`tests/**/test_rate_grid.py` compares with the search; give it another reference first.

Nothing will find that the two pairs of the article with the on-track rule are not the best ones. The methodology keeps that
finding, with its date.

## Acceptance criteria

- [ ] No public symbol is without a use in production, except those that a decision keeps
- [ ] The 16 published pairs of Part 52 are checked without an optimizer
- [ ] The checks of the rate grid still have an independent reference
