# 038 - Break Down the Unexplained Differences

- **Status:** proposed
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-30
- **Related:** [`docs/UNEXPLAINED_DIFFERENCES.md`](../docs/UNEXPLAINED_DIFFERENCES.md)

## Motivation
287 of 3,143 published values have no known cause. The owner keeps them as unexplained for now, and wants them broken
down later.

## Proposal
Separate the values of each entry by what could cause them, and try each cause. The owner decides the detail when the
card starts. Deferred by the owner on 2026-12-30: it is the last step of the order of work.

## Risks
- The data that the author had on each date is not available, so some causes cannot be confirmed.

## Acceptance criteria
- [ ] Each value has a cause, or the reason why it cannot be known
- [ ] `docs/UNEXPLAINED_DIFFERENCES.md` is updated, or deleted if it is empty
