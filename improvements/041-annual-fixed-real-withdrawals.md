# 041 - Annual Withdrawals with a Fixed Real Rate

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** 040, `WithdrawalFrequency`, `EscalatingWithdrawalPolicy`

## Motivation
`frequency: annual` models a person who takes the spending of the next 12 months at once, at the start of each year. A
study can declare it, but no executor runs it with `FixedRealWithdrawalPolicy`.

## Proposal
Run `FixedRealWithdrawalPolicy` with `frequency: annual`: `withdrawal_base * withdrawal_rate` in months 0, 12, 24, and so on,
constant in real terms, and nothing in the others. Returns, fees, and rebalancing stay monthly. The money withdrawn counts as
spent: it earns nothing and is not wealth.

The kernel of `EscalatingWithdrawalPolicy` already withdraws once a year, and with an escalation of 0 it should give the
same path. Check first if it can be used, with the fees and the rule of the last month of the fixed real kernel.

## Risks
- The two kernels may differ in fees or in the last month. The monthly rules of the fixed real kernel win.

## Acceptance criteria
- [ ] An annual study gives the figures of an independent calculation, including the failure month
- [ ] The monthly studies give the same figures as before
- [ ] `docs/DOMAIN.md` no longer says that an annual study is refused for this policy
