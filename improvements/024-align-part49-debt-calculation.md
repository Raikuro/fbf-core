# 024 - Align the Part 49 Loan Calculation with ERN

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** improvement 010

## Motivation
**The interest is already right.** The published loan and ratios of Part 49 fit `r / 12`, which
the code uses, and not `(1 + r)^(1/12) - 1`, which ERN's calculation for Part 52 uses. See
[the methodology](../docs/ERN_METHODOLOGY.md#part-49--using-leverage-in-retirement).

**What differs from the article:**

- **Rebalancing.** The tests of experiments B to F use a portfolio that is not rebalanced. The
  article rebalances every month.
- **Fee.** The Part 49 executors reject any fee. The article charges 0.05 % a year.
- **Cohort.** The tests select the cohort of the next month: a study that starts in 1929-09 is
  the October retirement.
- **Number of withdrawals.** A 30-year study has 361 data points: 360 withdrawals and a final
  valuation. The Part 49 kernels also withdraw and borrow at the last point. Part 52, the
  constant grid, and the glidepaths do not.
- **Failure with debt.** A loan larger than the portfolio does not fail, against
  [D023](../docs/DECISIONS.md#maximum-ltv-and-debt-failure).

The first three explain why our portfolio of September 1929 was 4.4 % smaller than the published
one in month 238.

## Proposal
1. Keep `r / 12` for a fixed real rate.
2. Accept the fee in the Part 49 executors, and use 0.05 % in the Part 49 study.
3. In the tests of B to F, rebalance the portfolio, charge the fee, and start in 1929-08 and
   1965-10. Reduce their tolerances to what the published figures allow.
4. In `_simulate_part49` and `_simulate_part49_buy_and_hold`, treat the last month as
   valuation only: charge interest, but do not borrow or withdraw.
5. Apply D023:
   - The maximum LTV defaults to 100 %. Today it has no default, and 100 % is rejected because
     the liquidation formula divides by `1 - ltv_limit` (`docs/DOMAIN.md`).
   - Exceeding it in any month marks the run as failed at the first such month. Without
     enforcement the path is still calculated to the end, because the published charts need
     the later months.
   - `ern_part49.yaml` sets 75 % without enforcing it, so it must use the default.
     `ern_part52.yaml` sets 50 % in the same way, and needs the same check. The 50 % bound of
     the Part 52 solver is separate and does not change.
6. Make the same changes in the independent references of the tests, and update
   `docs/ERN_METHODOLOGY.md` and `docs/DOMAIN.md`.

### Effect
Failures with a 100 % maximum, calculated without the engine: rebalanced, with the fee, cohorts of
1925 to 1990, 792 for each interest rate of 0, 1.5, and 3 %:

| Loan | 75 % equity | 100 % equity |
|---|---:|---:|
| 3 % withdrawal and 1 % loan | 0, 0, 0 | 4, 4, 6 |
| 4 % loan only | 0, 17, 126 | 1, 19, 91 |

- The article says that 3 % and 1 % "would have never failed". It shows that case with 75 %
  equity, where there are no failures.
- In the shipped studies, measured with the engine before these changes, D023 raises the failures
  of Part 49 from 3 to 32 of 10,434 and those of Part 52 stay at 0. Enforcing 75 % would give 142
  in Part 49.

## Risks
- Final balances change, so stored results and pinned test values change too. Published
  anchors must not change to match our results.
- `test_experiment_f_historical_4pct_universe` expects 3 failures and changes with the rule.

## Tests
- One month of interest at a fixed real rate `r` increases a loan by exactly `r / 12`.
- A 30-year run makes 360 withdrawals and 360 draws, with and without rebalancing.
- A run whose loan passes the maximum LTV once and then recovers is a failure at that month,
  with the default of 100 % and with a lower one, and its path continues to the end.
- September 1929 has a portfolio of 1,185,000 and a loan of 1,085,000 in month 238, to the
  nearest thousand.
- The published loan ratios agree within 0.1 points, except the one that the methodology
  identifies as a mistake in the article.

## Acceptance criteria
- [x] Part 49 and Part 52 use the same number of withdrawals and the same last month
- [x] The tests of B to F use the portfolio, fee, and cohorts of the article
- [x] The maximum LTV is configurable, defaults to 100 %, and exceeding it is a failure in
      Parts 49 and 52
- [x] The number of runs that change between success and failure is recorded
- [x] Automated test

## Resolution
- The Part 49 executors charge the fee and take no withdrawal or loan in the last month. A run
  whose loan exceeds the maximum LTV fails with the state `ltv_exceeded`.
- The tests of B to F use the portfolio, fee, and cohorts of the article, and agree with it:
  $1,000 in the balances and 0.1 points in the ratios.
- In the shipped Part 49 study, 36 of 10,434 runs change from success to failure, and none in the
  other direction: 13 with 75 % equity, all at 3 % interest, and 23 with 100 %. They retire
  between 1902 and 1906 or in 1929. The 3 runs that already failed now fail about 90 months
  earlier. No run of the shipped Part 52 study changes.
