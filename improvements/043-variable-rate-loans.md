# 043 - Loans with a Variable Rate

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** 042, `build_interest_rate_schedule`

## Motivation
Many real loans charge a risk-free rate plus a spread. The owner asked for them on 2026-12-30.

Part of it exists: `debt.ffr.spread` adds a spread to the Federal Funds Rate of each month, with data from 1871 in `ffr.csv`. The
executors of Parts 49 and 52 accept it, for loans that pay for spending. No loan to invest has it. In Part 52 it cannot be
combined with `debt.interest_rate_is_real`.

## Proposal
The loan of card 042, of both types, accepts either a fixed rate or `debt.ffr.spread`, with the same schedule and the same
conversion to real terms as Parts 49 and 52. The spread can be a list, to compare several in one study.

## Open decisions
1. **Risk-free rate.** Recommended: the Federal Funds Rate, which is already loaded and checked.
2. **Instalment of a variable mortgage.** Recommended: calculate it again when the rate changes, over the months that
   are left.

## Risks
- Before July 1954, `ffr.csv` is not the Federal Funds Rate but a short-term yield whose source is not documented
  (`ffr.provenance.json`). The documents of the study must say it.
- The months after the last observation need the explicit rule that the current schedule already has.

## Acceptance criteria
- [ ] A variable loan matches an independent calculation, month by month
- [ ] A schedule with the same rate every month gives the figures of the fixed rate
- [ ] The studies of Parts 49 and 52 give the same figures as before
