# 045 - One Set of Rules for Every Policy

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** 042, 044, [withdrawal timing](../ARCHITECTURE.md#122-withdrawal-timing-semantics),
  [order of the articles](../docs/ERN_METHODOLOGY.md#ordering-and-fees)

## Motivation
The figures of two policies can be compared only if both count the months in the same way, and they do not. Measured on
2026-12-30 with a case in which all must agree: 100 % equity, no loan, an escalation of 0, and a flat market. The rate
for the failure pays 18 months and cannot pay the 19th; the other pays exactly 20 months in a study of 20.

| Policy | Withdrawals in a study of 360 months | Month of the failure | Paid in full, with 0 left | Value of a month in the timeline |
|---|---:|---:|---|---|
| Fixed real, constant and glidepath | 360 | 19 | success | before the withdrawal |
| Fixed real, buy and hold (card 044) | 361 | 18 | failure in month 20 | after it |
| `ConstantWithdrawalPolicy` | 361 | never runs out | never runs out | after it |
| `EscalatingWithdrawalPolicy`, constant and glidepath | 361 | 18 | failure in month 20 | after it |
| Part 49, with and without rebalancing, and Part 52 | 360 | 18 | failure in month 19 | after it |

All of them withdraw before growth, take one twelfth of the fee each month, and use the initial value as the base. With
a market that moves, the final wealth and the drawdown of Parts 49 and 52 without a loan are those of the fixed real rate.

It happens with real data. With 75 % equity, 4 %, 30 years, the cohort of 1965-11, and no loan, the policy of Part 49 fails in
month 333 and the fixed real rate in month 334. `fbf-ui` and `fbf-cli` show that month without saying that it is counted
in another way.

## Proposal
Every study follows the rules of the fixed real rate, which are those of the articles:
1. A study of `n` months has `n` withdrawals, each before the growth of its month. The last row is only a valuation.
2. A withdrawal that cannot be paid in period `m` is a failure in month `m + 1`.
3. Row 0 of the timeline is the initial value, and each row has the value before the withdrawal of the next period.
4. Paying everything and having 0 left is not a failure. The next withdrawal is, if there is one.

## Decided by the owner (2026-12-30)
- **Rule 3 in Parts 49 and 52:** it applies, for the portfolio and for the loan. It is what the author publishes: his monthly
  balances of Part 52 start with 1,000,000 and are those before the flows of the month, and the loan of 1,085,000 in
  month 238 of Part 49 is the one before its draw. The LTV is still measured after the flows, as he does.
- **Rule 4 with a loan:** as the articles say. For Part 1, "the success criterion is a final asset value of zero". For Part 49,
  a portfolio that does not cover its loan is a failure "at all times along the entire retirement horizon". So 0 with
  debt is a failure ([D023](../docs/DECISIONS.md#maximum-ltv-and-debt-failure)), and 0 without debt is not.
- **The generic kernels of `EscalatingWithdrawalPolicy`** are deleted with their tests. No study can build that policy, and
  Experiment E of Part 20 uses the deterministic engine.
- This card goes before 042.

## Scope
Out of this card: the deterministic engine. Only Experiment E uses it, with 120 rows and annual withdrawals, so its last row
has none, and it reproduces a published table.

## Risks
- `failure_month` changes by one in Parts 49 and 52. The runs stored in `fbf-api` keep the old number, so a comparison of an
  old run with a new one would show a difference that is only of counting.
- The month of `ltv_exceeded` and the largest LTV are measured after the withdrawal. The optimizer of Part 52 depends on
  them and must give the same parameters.
- Card 042 changes the same debt code, so this card goes first.

## Acceptance criteria
- [x] One test runs every policy on the cases of the table, with a moving market and with a flat one, and all agree in number
  of withdrawals, final wealth, success, failure month, drawdown, and timeline
- [x] A new policy that is not in that test makes it fail
- [x] The final wealth, the successes, and the published comparisons of Parts 49 and 52 do not change, nor do the results of
  the optimizer
- [x] The rules are in `ARCHITECTURE.md` once, for every policy
- [x] The number of runs whose result changes is measured before and after, for each shipped study

## Resolution
Done as proposed. `tests/unit/strategies/test_one_set_of_rules.py` holds the cases and refuses a policy that is not in them.

Measured in the 14 shipped studies, `main` against the branch: Part 49 and Part 52 with every cohort, the others with a sample
of cohorts. Success, final wealth, and state of the failure are equal in all of them, and the drawdown within 1e-9.

| Study | Runs compared | Runs whose result changes |
|---|---:|---|
| Part 49 | 10,434 | 38 of its 39 failures are one month later; the other was already in the last month |
| Part 52 | 10,434 | none |
| The other 12 | 152,066 | none |

The optimizer of Part 52 gives identical results in the 16 published scenarios. The gated tests of Parts 49 and 52 pass
without a change in their published values.
