# 051 - Delete Public Code That Nothing Uses

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-31
- **Related:** 048, 050, D044, D048

## Motivation

The question for each one is whether it is useful, not only whether a program uses it (owner, 2026-12-31). Only tests use
these, and none gives anything that the engine does not already give:

| Code | What already does it |
|---|---|
| `SWROptimizer` and `optimize_study_swr` (Tier 1): 280 lines, and 770 of tests | A study with a grid of rates (D048). It gives the same rates, can be split in batches, and answers every target |
| `optimize_part52`: 218 lines, the best rate and borrowed share of one cohort (D044) | A study with a grid of rates and shares, for one cohort or all |
| `axis_from_range` and `axis_from_values` | The configuration of a study, which lists its values |
| `StudyConfigurationError`, `DatasetNotFoundError`, and `OptimizationError` | Nothing raises them |

Checked for `optimize_part52` on 2026-12-31, with a loan limit of 50 % and a final value of 25 %. The study had steps of
0.001 points in the rate and 1 point in the share, around the optimum:

| Cohort and trigger | Optimizer | Study |
|---|---:|---:|
| 1929-08, 20 % | 4.6274 % / 44.23 % | 4.625 % / 45 % |
| 1965-10, 20 % | 3.9078 % / 41.07 % | 3.907 % / 41 % |
| 1929-08, 35 % | 4.9273 % / 86.49 % | 4.920 % / 87 % |

Each took 0.1 s for 567 simulations. A first study over the whole range, with steps of 0.1 and 5 points, takes 0.2 s. What is
lost is only the decimals beyond the step, and one call instead of two studies.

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

## Resolution

Deleted as proposed. The published pairs of Part 52 are checked with `tests/support/ern/part52_conditions.py`, with the step
of the author's solver, and the rate grid has a reference in its own test. The results of the 14 studies are equal.

## Acceptance criteria

- [x] None of the code of the table is left, and no test covers only that code
- [x] The 16 published pairs of Part 52 are checked without an optimizer
- [x] The checks of the rate grid still have an independent reference
