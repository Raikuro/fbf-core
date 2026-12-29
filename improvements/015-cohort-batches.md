# 015 - Run a Study in Independent Cohort Batches

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** D045; improvements 014, 016; Multi-Horizon Execution

## Motivation
To queue, stop, and resume a run, it must be divided into parts that can run in any order.
[D045](../docs/DECISIONS.md#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations)
sets the split and the batch size, with the measurements for every executor.

## Proposal
Add a Core operation that builds and runs only one range of cohorts of a study definition,
without building the rest of the plan. It returns compact outcomes for each unit. Batches
combine into the same result as a whole run.

Core does not know about queues or databases.

## Risks
- A withdrawal-rate search must keep all the iterations of a cohort in one batch.

## Tests
- Batches in any order give the same result as the whole plan, for each executor family.

## Acceptance criteria
- [x] Every article study runs in batches with equal results: the 13 shipped studies, complete
- [x] Memory depends on the batch, not on the study: 197 to 238 MB from 78,255 to 782,550 simulations
- [x] Automated test
- [x] Decision recorded: D045
