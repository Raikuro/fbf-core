# 060 - Results by the State of the Market at the Start

- **Status:** in progress
- **Version:** unassigned
- **Priority:** high
- **Created:** 2027-01-01
- **Related:** 056, 058, `fbf-api` 014, `fbf-cli` 013

## Motivation

Four of the eight articles divide their results by the market on the day of retirement, and no normal study can: the service and the
clients only give figures for all the cohorts together.

| Article | Groups |
|---|---|
| Part 3 | CAPE below 15, 15 to 20, 20 to 30, and above 30 |
| Parts 19 and 20 | CAPE up to 20, and above 20 |
| Part 42, table 01 | The same two, and five by the distance of the real index from its peak: at the peak, and up to 10, 20, 30 %, and more |

It changes the conclusion, not a detail: in Part 42, the 4 % rule fails in 6 % of all the cohorts, and in 18.8 % of those with a
CAPE above 20.

The snapshot has the fields for it, `running_ath` and `cape`, and nothing reads them:

- `running_ath` is right. With the snapshot of the start of each run, the five groups of Part 42 have the same cohorts as the
  rule that reproduces the article, except 1871-02 and 1871-03, the first two of 1,739 (checked on 2027-01-01).
- `cape` is empty in all 2,460 snapshots: `datasets/ern.py` never fills it. Only the code of `research/` reads `cape_shiller.csv`.

A run starts in the month before the label of the article, so the CAPE of its first snapshot is already that of the month before.
Active glidepaths do not use this state: their peak is nominal and starts with the retirement.

## Proposal

1. Fill `cape` from `cape_shiller.csv`. The first two cohorts differ because the peak starts again at 1871-02, below the level of 1871-01.
2. Core gives, for each cohort, its CAPE and its distance from the peak at the start.
3. `fbf-api` saves both for each cohort of a run, and gives the results and the highest rates for one group.
4. `fbf compare` and the results page offer the groups.

It replaces the groups of `part3_aggregation.py`, of `part20_planner.py`, and of `part42_pipeline.py`.

## Risks

- A CAPE of exactly 20 is high in Part 3 and low in Part 20 (D054), so the limits belong to the question, not to the cohort.
- A cohort that starts in the projected years has no CAPE. It needs its own group, not a silent omission.
- The database gets two new columns, and runs already saved do not have them.

## Acceptance criteria

- [ ] A normal study gives the published groups of Parts 3, 19, 20, and 42, with the differences already classified
- [ ] No outcome of a simulation changes
- [ ] The service, the CLI, and the UI show the results of one group, and how many cohorts it has
