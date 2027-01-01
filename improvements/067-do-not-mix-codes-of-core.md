# 067 - Do Not Continue a Run with Other Code of Core

- **Status:** done
- **Version:** 0.1
- **Priority:** medium
- **Created:** 2027-01-01
- **Related:** D057

## Motivation

The version is always `0.1.0.dev0` during development, so a run resumed after a change of Core mixed the results of two codes without saying so.

## Proposal

Store a hash of the source files of Core in each run, and check it before running a batch. Trajectories keep the comparison of outcomes.

## Acceptance criteria

- [x] A worker with other code fails the run and says why
- [x] Trajectories of its saved outcomes still work
- [x] Databases of versions 2 to 4 are upgraded
