# 068 - Hash Only the Data That a Study Reads

- **Status:** done
- **Version:** 0.1
- **Priority:** medium
- **Created:** 2027-01-01
- **Related:** D001

## Motivation

A change in `ffr.csv` changed the data hash of studies that do not read it, so their unfinished runs failed and their trajectories were refused, with equal results.

## Proposal

Leave `ffr.csv` out of the data hash unless the study uses the federal funds rate. Every study reads the other files.

## Acceptance criteria

- [x] The hash of a study without the rate does not change with that file, and that of a study with it does
