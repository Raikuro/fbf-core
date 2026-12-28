# 011 - Run Parts 1, 2, and 3 as One Grid

- **Status:** approved
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** improvements 010, 012, 015

## Motivation
The three articles read success rates from the same simulations. Part 2 omits the 40- and
50-year horizons of Part 1, so neither contains the other, but one grid covers both, and
Part 3 adds only the CAPE classification. Final targets and shorter horizons reuse the same
trajectories, so the larger grid costs little more.

## Proposal
Define one grid: 21 allocations, 9 rates, 4 horizons, 5 targets, and 1,739 cohorts, which
is 6,573,420 units. Each article checks its values on that result. The withdrawal rate per
cohort of Parts 1 and 2 and the deterministic case of Part 2 stay separate.

Check whether Parts 19 and 20 can share their 60-year paths in the same way.

## Risks
- Extrapolated from 16,000 to 52,170 units, it takes about 13 minutes in one process and 25 GB if run whole. It needs the batches of 015.
- The three articles must share a data cutoff. The first table of Part 2 fits the data of Part 1, to 2016-09. Its updated table uses data to 2023-05 and needs a separate run.

## Tests
- The shared grid gives the same results as the separate studies on common cells.

## Acceptance criteria
- [ ] One run supplies the success tables of the three articles
- [ ] Time and peak memory are recorded
