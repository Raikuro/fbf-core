# 037 - Use the Percentile Rule of the Articles in the Studies of Parts 19 and 20

- **Status:** discarded, see D050 in `docs/DECISIONS.md`
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-30
- **Related:** `docs/ERN_METHODOLOGY.md`, `src/fbf/core/research/part20_aggregation.py`

## Motivation
`percentile_swrs` takes the largest rate that fails in at most that share of the cohorts. The published percentiles
fit much better with the rule of `prctile` in Matlab, which interpolates between cohorts. The comparison without the
engine already uses it. The rate of each cohort does not change, so this affects only the percentiles of a study:
those of 1 % fall by up to 0.058 points, the others move by at most 0.018, and the failsafe rate stays.

## Proposal
Interpolate in `percentile_swrs` with `Decimal`, at positions `(i - 0.5) / n`, and update the results that the tests pin.

## Risks
- The meaning changes: an interpolated rate can fail in slightly more cohorts than its percentile says.
- Part 42 also uses the function. Its failsafe rates, percentile 0, must not change.
- It may change constants of `tests/functional/ern/`, which needs the approval of the owner.
- The evidence of card 036 is calculated with the present rule, so do that card first.

## Tests
- `percentile_swrs` gives the same values as `percentile` in `tools/ern/compare_published_tables.py`.

## Acceptance criteria
- [ ] The studies of Parts 19 and 20 give the percentiles of the comparison
- [ ] Failsafe rates are the same as before
- [ ] Automated test
