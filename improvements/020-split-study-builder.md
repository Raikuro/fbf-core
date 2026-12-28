# 020 - Split the Study Builder

- **Status:** approved
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-28
- **Related:** improvements 009, 014

## Motivation
`study/builder.py` has 2,265 lines. It reads configurations, resolves policies, builds
interest schedules, and builds plans, including Part 42. The Part 19 defect of 009 was in
two functions of this file that make the same assumption.

## Proposal
After 009 and 014, separate configuration parsing, policy resolution, and plan building,
without changing results.

## Risks
- Moving code while 009 and 014 are open causes conflicts, so do it last.

## Tests
- The existing builder tests pass without changes.

## Acceptance criteria
- [ ] Each module has one responsibility
- [ ] The public API and the results do not change
