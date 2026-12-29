# 016 - Estimate the Memory of a Run before Starting It

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** D045; improvement 015

## Motivation
The memory of a batch depends on the kind of study: 20,000 constant simulations peak at about 180 MB,
but the 10,434 of Part 49 need 461 MB, and those of Part 52, 373 MB (2026-12-29).

A user needs to know whether a study fits in the computer before starting it. Measured on
2026-12-28 without monthly trajectories: 52,170 units of 60 years peak at 0.4 GB, about
0.2 GB fixed plus 4 KB for each unit. With monthly trajectories each unit takes about
0.37 MB, so the 313,020-unit grid would need about 110 GB.

## Proposal
Add a function that takes a study definition and an output mode and returns units, memory
for a whole run, and memory for a given batch size, without building the plan. A second
function takes a memory limit and returns the batch size and how many workers fit.

The caller supplies the available memory. Core does not inspect the computer.

## Risks
- The cost per unit differs between executors. Calibrate each one and add a margin.
- An estimate can be wrong, so workers also need a hard limit (017).

## Tests
- The estimate is not below the measured peak for one study of each executor family.

## Acceptance criteria
- [ ] Each article study has an estimate
- [ ] The error against the measured peak is recorded
- [ ] Automated test
