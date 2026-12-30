# 042 - Invest with a Fixed Loan

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** 040, 043, [D023](../docs/DECISIONS.md#maximum-ltv-and-debt-failure)

## Motivation
An allocation of 150 % equity is a valid study: 100 % of own money and 50 % borrowed. The engine refuses it. Removing the limit
is not enough: the bond weight is `1 - equity`, so it would hold -50 % of bonds, which is a loan at the return of the bond,
without its own interest and without LTV. The loan of Parts 49 and 52 is another thing: it is drawn each month to pay
for spending and never enters the portfolio.

## Decided by the owner (2026-12-30)
- The weights must add up to 100 %, unless a field of the study allows the loan.
- The loan is fixed: it is taken at the start and is not adjusted to keep the leverage constant.
- There are two types: one that can force a sale, such as a margin loan, and one that cannot, such as a mortgage.

## Proposal
`debt.allow_leverage: true` lets the weights add up to more than 100 %, and then an interest rate is required. The excess is the
initial loan: with 1,000,000 of own money and 150 % equity, the portfolio is 1,500,000, the loan is 500,000, and the
initial LTV is 33 %. The assets are rebalanced among themselves, without changing the loan. Net worth is `portfolio - loan`.

| Type | Maximum LTV | What happens |
|---|---|---|
| Callable | `debt.ltv_limit` | Above the limit, assets are sold to repay part of the loan |
| Not callable | None | A fall of the market never forces a sale |

## Open decisions
1. **After a forced sale.** Today the path ends as a failure (`margin_call_terminal`). Recommended for this loan: sell what is
   needed to return to the limit, and go on. It is a failure only if the portfolio runs out.
2. **LTV above 100 % without forced sales.** Today it is a failure even if the portfolio recovers (D023). Recommended for the not
   callable type: not a failure while the portfolio can pay. Otherwise it would have a threshold after all.
3. **How the loan is repaid.** Either the interest is added to the debt until the end, or the portfolio pays a constant monthly
   instalment, as in a mortgage. Recommended: both. Without the instalment, a mortgage would look safer month by
   month than it is, and its debt would be wrong.
4. **Debt at the end.** Recommended: success requires that the final portfolio pays the debt that is left.

## Risks
- Parts 49 and 52 share the debt code. Their figures must not change.
- The property bought with a mortgage is not in the portfolio, so its LTV here is not the one of the bank.

## Acceptance criteria
- [ ] Without the field, weights that do not add up to 100 % are refused, and the message names the field
- [ ] Each type of loan matches an independent calculation, with cohorts that pass the limit and that do not
- [ ] With no loan, the figures are those of the same study today
- [ ] The studies of Parts 49 and 52 give the same figures as before
- [ ] The decisions above are in `docs/DECISIONS.md`
