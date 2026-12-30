# 035 - Remove the Unused Fields of the Monthly Result

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-30
- **Related:** none

## Motivation
Nothing reads `allocation_drift`, `rebalance_result`, `cumulative_return`, and
`cumulative_inflation` of `MonthlyResult`. `execution/strategies/trajectory.py` always writes `None`
or `0.0` in them, so a caller that trusts `cumulative_return` gets a false zero. Verified on
2026-12-30 in Core and its three consumers.

## Proposal
Delete the four fields.

## Risks
It changes a Tier 2 result type.

## Tests
The existing tests, which construct the type.

## Acceptance criteria
- [x] `MonthlyResult` has no field that production never fills
- [x] The tests of the three consumers pass

## Resolution
Removed the four fields, and `events`, which was always empty and which nothing read either.
