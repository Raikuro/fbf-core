# 015 - Run a Study in Independent Cohort Batches

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 007, 014, 016; Multi-Horizon Execution

## Motivation
To queue, stop, and resume a run, it must be divided into parts that can run in any order.
Splitting by whole cohorts keeps the reuse of work. Measured on 2026-12-28 with 16,000
units, for constant allocations and glidepaths, with equal results in every case:

| Split | Time against the whole plan |
|---|---|
| Cohorts, from 2 to 200 batches | equal |
| Allocation, path, or rate | 8 to 11 % more |
| Horizon | 17 to 24 % more |
| Final target | 4.2 to 4.3 times |

Part 49, Part 52, and the withdrawal-rate search are not measured.

## Proposal
Add a Core operation that builds and runs only one range of cohorts of a study definition,
without building the rest of the plan. It returns compact outcomes for each unit. Batches
combine into the same result as a whole run.

Core does not know about queues or databases.

## Risks
- A withdrawal-rate search may need another unit of work, because it shares a cache between iterations.
- Very small batches waste the fixed cost of each worker, about 0.7 s in the measured case.

## Tests
- Batches in any order give the same result as the whole plan, for each executor family.

## Acceptance criteria
- [ ] Every article study runs in batches with equal results
- [ ] Memory depends on the batch, not on the study
- [ ] Automated test
- [ ] Decision recorded

## Notes
Improvement 007 must fix the batch size first.
