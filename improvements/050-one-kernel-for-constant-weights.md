# 050 - Use One Kernel for Part 49 and Part 52 with Constant Weights

- **Status:** proposed
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-31
- **Related:** 048, D007, D023

## Motivation

The rule of the maximum LTV and of failure is copied in three kernels, and each of its last three changes had to edit all
of them. The kernel of Part 49 with constant weights is that of Part 52 with threshold 0 and without repayment: in 4,560
paths, success, month, and reason were equal, and the monthly values differed by 3e-11 at most on 1,000,000.

## Proposal

Delete `_simulate_part49` and call `_simulate_part52`, giving it the sale and the draw separately so that the results stay
equal. Keep the kernel of buy and hold, whose weights drift. It removes about 110 lines.

## Risks

If any digit changes, D007 applies.

## Acceptance criteria

- [ ] The outcomes of `ern_part49` are equal before and after
- [ ] The time of both studies does not grow
