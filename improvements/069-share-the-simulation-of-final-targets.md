# 069 - Share One Simulation Between Final Targets

- **Status:** done
- **Version:** 0.1
- **Priority:** medium
- **Created:** 2027-01-01
- **Related:** D009

## Motivation

`ern_grid` took 59.8 s of processor time with five targets and 19.3 with one, although targets do not change any path.

## Proposal

`run_cohort_batch` runs one configuration for each path and judges its end for each target.

## Acceptance criteria

- [x] Equal outcomes in every shipped study, and with loans, one more year, and Parts 49 and 52
- [x] Five targets take about the time of one: 20.0 s
