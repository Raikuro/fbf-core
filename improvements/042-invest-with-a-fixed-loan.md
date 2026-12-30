# 042 - Invest with Fixed Loans

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** 043, [D023](../docs/DECISIONS.md#maximum-ltv-and-debt-failure)

## Motivation
An allocation of 150 % equity is a valid study: 100 % of own money and 50 % borrowed. The engine refuses it. Removing the limit
is not enough: the bond weight is `1 - equity`, so it would hold -50 % of bonds, which is a loan at the return of the bond,
without its own interest and without LTV. The loan of Parts 49 and 52 is another thing: it is drawn each month to pay
for spending and never enters the portfolio.

## Decided by the owner (2026-12-30)
- The weights must add up to 100 %, unless the study allows the loan.
- A loan is fixed: it is taken at the start and is not adjusted to keep the leverage constant.
- A loan can force a sale, such as a margin loan, or not, such as a mortgage. One study can have loans of both types at the
  same time.
- **Two separate settings of each loan**, also of the loan for spending of Parts 49 and 52: if passing the maximum LTV forces
  a sale, and if it counts as a failure.

  | Forced sale | Counts as a failure | What happens above the maximum LTV | Example |
  |---|---|---|---|
  | No | No | Nothing, and the debt can be above the portfolio | Mortgage |
  | No | Yes | The path is calculated to the end, but it is a failure | Parts 49 and 52 |
  | Yes | No | What is needed to return to the maximum is sold, and the path goes on if capital is left | Margin loan |
  | Yes | Yes | The same sale, and the path ends as a failure | `ltv_enforcement: true` today |

  With a maximum of 100 %, the sale leaves nothing, so the path always ends as a failure.
- **Repayment:** configurable for each loan. Either its interest is added to the debt until the end, or the portfolio pays
  a monthly instalment.
- **End:** a portfolio that does not cover the debt is a failure. If it does, the conditions of the study decide with the
  net worth: with a target of 100 % of the initial value, a net worth that is positive but below it is a failure.

## Proposal
A list of loans in the study. Each one has its amount as a fraction of the own money, its interest rate, its repayment, with the
term if there are instalments, the two settings above, and its maximum LTV if either of them is on. The weights must add up to 100 % plus the loans, so
the list is the permission and no other field is needed. The names of the fields are chosen in the design.

Example: 1,000,000 of own money, a mortgage of 300,000, and a margin loan of 200,000 are a portfolio of 1,500,000, with weights
that add up to 150 %. The assets are rebalanced among themselves, without changing the loans.

- Net worth is the portfolio minus all the debts. `final_value_target` stays a fraction of the own money.
- The LTV of a loan that can force a sale counts only that loan, because its lender sees only its own debt. The sale
  repays that loan and not the others.
- A path whose portfolio runs out is a failure, as today.

## Scope
The loan for spending keeps its two current behaviours as its defaults, so the shipped studies do not change: 39 paths of Part 49
fail because of its loan. The new loans have no default for the two settings: the study must give them. A study cannot
combine a loan for spending with one to invest for now.

## Risks
- Parts 49 and 52 share the debt code. Their figures must not change.
- The property bought with a mortgage is not in the portfolio: the study models a mortgage whose money is invested.
- `fbf-ui` writes the YAML of a run and compares the settings of runs, so it must know the new fields.

## Acceptance criteria
- [x] Weights that do not add up to 100 % plus the loans are refused, and the message says how to declare a loan
- [x] Each type of loan, each repayment, and both types together match an independent calculation
- [x] Each of the four combinations of the two settings has a case, for a loan to invest and for one for spending
- [x] There is a case that sells and goes on, one that sells and runs out, and one whose debt is above the portfolio
  and that recovers
- [x] There is a case for each result at the end: debt not covered, covered below the target, and target reached
- [x] With no loan, the figures are those of the same study today
- [x] The studies of Parts 49 and 52 give the same figures as before
- [x] The decisions above are in `docs/DECISIONS.md`
- [x] A run with loans can be exported from `fbf-ui` and run again with the same `definition_hash`

## Resolution
A study declares its loans in a top-level `loans` list, and each loan has `ltv_enforcement` and `ltv_is_failure`. The loan
for spending has `debt.ltv_is_failure`, true by default. The rules are in
[D051](../docs/DECISIONS.md#d051-loans-to-invest) and [D023](../docs/DECISIONS.md#maximum-ltv-and-debt-failure).

- The loans run only with a constant allocation and withdrawals at a fixed real rate.
- `final_wealth` is the net worth in a study with loans to invest.
- The results compared with the previous code, all runs of Parts 49 and 52 and a sample of the other studies, are
  identical, and so are the hashes of the 14 shipped studies.
