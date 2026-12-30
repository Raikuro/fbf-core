# 043 - Loans with a Variable Rate

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** [D051](../docs/DECISIONS.md#d051-loans-to-invest), `build_interest_rate_schedule`

## Motivation
Many real loans charge a risk-free rate plus a spread. The owner asked for them on 2026-12-30.

Part of it exists: `debt.ffr.spread` adds a spread to the Federal Funds Rate of each month, with data from 1871 in `ffr.csv`. The
executors of Parts 49 and 52 accept it, for loans that pay for spending. No loan to invest has it. In Part 52 it cannot be
combined with `debt.interest_rate_is_real`.

## Decided by the owner (2026-12-30)
- The risk-free rate is configurable and has no default: a study with a variable rate that does not name it is refused.
  The shipped studies name the one of the Federal Reserve.
- The instalment of a variable loan is calculated again every so often. That period must be in the study.

## Proposal
Each loan of the `loans` list accepts either a fixed rate or a reference rate plus a spread, with the same schedule and the same
conversion to real terms as Parts 49 and 52.

- The study names the reference rate. The Federal Funds Rate is the only one with data today; another one needs its file.
- With instalments, the loan takes the new rate at each review, and the instalment is calculated over the months that are left. Between
  reviews both stay the same. Without instalments, the rate changes each month, as today.
- `debt.ffr` of Part 52 names its reference rate in the same way, so both kinds of loan have one format.

## Risks
- Before July 1954, `ffr.csv` is not the Federal Funds Rate but a short-term yield whose source is not documented
  (`ffr.provenance.json`). The documents of the study must say it.
- The months after the last observation need the explicit rule that the current schedule already has.
- A new format changes the YAML of Part 52 and may change its `definition_hash`. `fbf-ui` writes `debt.ffr`, so it changes too.

## Acceptance criteria
- [x] A variable rate without its reference, or variable instalments without their review period, are refused
- [x] A variable loan matches an independent calculation, month by month
- [x] A schedule with the same rate every month gives the figures of the fixed rate
- [x] The studies of Parts 49 and 52 give the same figures as before

## Resolution
Both kinds of loan have `variable_rate`, with its `reference` and its `spread`, and a loan to invest with instalments also has
`review_months`. The rules are in [D052](../docs/DECISIONS.md#d052-loans-with-a-variable-rate).

- `debt.variable_rate` replaces `debt.ffr`. The `definition_hash` of Part 52 does not change, because its field already
  names the reference.
- A negative spread is refused.
- The results compared with the previous code, all runs of Parts 49 and 52 and a sample of the other studies, are
  identical, and so are the hashes of the 14 shipped studies and of a study with fixed loans.
