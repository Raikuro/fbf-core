# 044 - Buy and Hold with the Rules of the Fixed Real Rate

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** 045, `BuyAndHoldAllocationPolicy`, `_simulate_trajectory_buy_and_hold`, `WithdrawalFrequency`,
  [withdrawal timing](../ARCHITECTURE.md#122-withdrawal-timing-semantics)

## Motivation
`BuyAndHoldAllocationPolicy` splits the money once and never rebalances. It should answer "what if I never rebalance?",
but its figures cannot be compared with those of `ConstantAllocationPolicy`, because its kernel follows other rules. A
study of 30 years has 361 rows and 360 periods. The constant allocation withdraws 360 times. Buy and hold withdraws in
each row, 361 times, and reports a failure one month earlier.

With 100 % equity there is nothing to rebalance, so both must give the same. Verified on 2026-12-30 with the ERN data, 4 %,
30 years, a fee of 0.05 %, and 1,000,000:

| Cohort | Constant | Buy and hold |
|---|---:|---:|
| 1949-12, final wealth | 4,451,947.14 | 4,448,613.81 |
| 1965-12, failure month | 329 | 328 |

The first difference is one monthly withdrawal, 3,333.33. For the same reason an annual study is refused: it would pay for a
31st year. No shipped study uses this policy, so no published comparison changes.

## Proposal
- The kernel follows the rules of the fixed real kernels: `horizon - 1` periods, each withdraws before growth, and the last
  return is applied. Period `m` is month `m + 1` of the timeline, whose values are those before the withdrawal.
- `frequency: annual` runs, with the same interval as in the fixed real kernels.
- The withdrawal still sells both assets in proportion, and the weights drift with the returns before the fee, as today.

## Scope
Out of this card:
- The other policies that follow other rules, and buy and hold with the loan of Part 49: card 045.
- External cash flows and more than two assets, which are still refused. A contribution would first need a rule to
  split it: with the initial weights or with those of that month.

## Risks
- The figures of buy and hold change on purpose. Its tests hold the current rules, so they must be rewritten with an
  independent calculation, not adjusted to the new output.
- The weights and the drawdown of the timeline move with the rows. A shift of one month would not show in the final wealth.

## Acceptance criteria
- [x] With 100 % equity and with 100 % bonds, final wealth, failure month, drawdown, and the timeline are those of the
  constant allocation, monthly and annual
- [x] With a mixed allocation, wealth and weights of each month match an independent calculation that follows the units
  of each asset, with a fee, monthly and annual, including a failure month
- [x] A shorter horizon derived from a longer one gives the same as alone, and monthly and annual do not share a path
- [x] The figures of the other policies, and of buy and hold with the loan of Part 49, do not change
- [x] `docs/DOMAIN.md` no longer says that annual buy and hold is refused, and `ARCHITECTURE.md` gives its timing

## Resolution
Done as proposed, together with 045. The generic buy and hold follows the rules of the fixed real rate, monthly and annual.
The figures of buy and hold with the loan of Part 49 change only as card 045 says.
