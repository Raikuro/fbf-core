# 025 - Start the Default Cohorts at the Same Month as ERN

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** D043; improvement 012; `docs/ERN_METHODOLOGY.md`, "Cohort window"

## Motivation
The methodology says that a retirement in month `W` starts at the closing price of month
`W-1`, and that the 1,739 retirements run from 1871-02 to 2015-12. So the first simulation
must start on 1871-01-31.

Without explicit bounds, `build_cohort_specs` starts at 1871-02-01 instead. Verified on
2026-12-28 in `ern_grid.yaml`, `ern_part19.yaml`, `ern_part20.yaml`, `ern_part42.yaml`,
`ern_part49.yaml`, and `ern_part52.yaml`: they lack the retirement of 1871-02. The five
with a 60-year cohort horizon also have the count of 1,739 only because they add the
retirement of 2016-01. `ern_part2.yaml` and `ern_part3_replication.yaml` declare their bounds
and are right.

One cohort of 1,739 can change a published percentage by up to 0.06 points, and the first
failure rates compared with the articles are of that size.

## Proposal
Start the default range at the first snapshot of the dataset, and end it so that the
universe is that of ERN. Then remove the bounds that Parts 2 and 3 declare only for this.

## Risks
- It changes results. The owner approved it on 2026-12-28; the evidence is still needed (D007).
- `test_default_production_cohort_universe_remains_1739` fixes the current dates.
- With the projected data, the end of the range depends on where the dataset ends.

## Tests
- The default 60-year universe has the same windows as the Part 3 planner.
- Before and after for every study, with each changed value explained.

## Acceptance criteria
- [x] Every shipped study covers the retirements from 1871-02, and those with a 60-year
      universe end in 2015-12
- [x] The effect on each article is recorded
- [x] Automated test

## Resolution

The default universe is every retirement month `W` with enough data counted from `W`, and each
one starts at `W-1`. The count does not change; the window moves one month. Measured on
2026-12-28 by running every cohort of both windows, for the six studies that change window:

| Study | Cells that change | Change in each one |
|---|---:|---|
| `ern_grid` | 64 of 180 | one failure less, +0.058 points |
| Part 19 | 26 of 135 | one failure less, +0.058 points |
| Part 20 | 10 of 320 | one failure less, +0.058 points |
| Part 42 | 0 of 45 | - |
| Part 49 | 0 of 6 | - |
| Part 52 | 0 of 6 | - |

One reason explains every change: the retirement of 2016-01, which leaves, failed in those cells,
and the one of 1871-02, which enters, fails in none. Parts 2 and 3 already declared this window.

Compared with `workbook_oracle_table.csv`, `ern_grid` had 3 different cells of 180 and now has none.
Part 42 has a 30-year universe, so it still ends later than 2015.
