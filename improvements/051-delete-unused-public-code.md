# 051 - Delete Public Code That Nothing Uses

- **Status:** proposed
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-31
- **Related:** 048, D048

## Motivation

Only tests use `SWROptimizer` and `optimize_study_swr` (280 lines, and 770 of tests), since a search for a rate is a study
(D048); `axis_from_range` and `axis_from_values`; and `StudyConfigurationError`, `DatasetNotFoundError`, and
`OptimizationError`, which nothing raises. `optimize_study_swr` is Tier 1.

## Proposal

Delete them with their tests, and correct section 3.1 of `ARCHITECTURE.md`, which presents that search as a main capability.
Keep `optimize_part52` (D044).

## Risks

`tests/**/test_rate_grid.py` compares with the search; give it another reference first.

## Acceptance criteria

- [ ] No public symbol is without a use in production, except those that a decision keeps
- [ ] The checks of the rate grid still have an independent reference
