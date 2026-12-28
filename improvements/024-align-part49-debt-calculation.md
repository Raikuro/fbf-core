# 024 - Align the Part 49 Loan Calculation with ERN

- **Status:** approved
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** improvements 008, 010

## Motivation
On 2026-12-28 the order of the debt simulation was checked against ERN's own monthly
calculation for Part 52. With the same inputs, the Part 52 kernel gives the same portfolio
and loan in all 361 months. Part 49 differs from that calculation in two ways:

- **Monthly rate.** For a fixed real annual rate `r`, ERN uses `(1 + r)^(1/12) - 1`. Part 49
  uses `r / 12`, which charges more than `r` per year. After 30 years the loan is 0.16 % too
  large at 1.5 %, and 0.70 % too large at 3 %.
- **Number of withdrawals.** A 30-year study has 361 data points: 360 withdrawals and a final
  valuation. The Part 49 kernels also withdraw and borrow at the last point, so they make 361
  withdrawals. Part 52, the constant grid, and the glidepaths make 360.

In the shipped Part 49 study (10,434 runs), neither change on its own turned a success into a
failure or a failure into a success. The two together, and the buy-and-hold kernel, were not
measured. Final balances do change.

ERN's calculation for Part 49 itself is not available. The comparison uses the one for
Part 52, which has an option for a fixed real rate.

## Proposal
1. In `_compute_part49_monthly_rates`, convert a fixed real annual rate with
   `(1 + r)^(1/12) - 1`. Keep `annual_rate / 12` with the inflation adjustment for floating
   nominal rates, because ERN does the same.
2. In `_simulate_part49` and `_simulate_part49_buy_and_hold`, treat the last month as
   valuation only: charge interest, but do not borrow or withdraw.
3. Apply [D023](../docs/DECISIONS.md#maximum-ltv-and-debt-failure): a configurable maximum
   LTV, 100 % by default, that makes a run fail when exceeded. The changes needed are listed in
   [008](008-article-experiment-matrix.md#when-a-run-with-debt-fails).
4. Make the same changes in the independent references of the tests, and update the debt
   recurrence in `docs/ERN_METHODOLOGY.md`.

## Risks
- Final balances change, so stored results and pinned test values change too. Published
  anchors must not change to match our results.
- `test_experiment_f_historical_4pct_universe` expects 3 failures. With D023 there are 12, all
  with 100 % equity. The owner approved the rule; the test changes with it.

## Tests
- One year of interest at a fixed real rate `r` increases a loan by exactly `r`.
- A 30-year run makes 360 withdrawals and 360 draws, with and without rebalancing.
- A run whose loan passes the maximum LTV once and then recovers is a failure at that month,
  with the default of 100 % and with a lower one, and its path continues to the end.
- The Part 49 anchors still pass with their current tolerances, or the difference is
  classified.

## Acceptance criteria
- [ ] Part 49 and Part 52 use the same number of withdrawals and the same last month
- [ ] A fixed real annual rate is converted by compounding
- [ ] The maximum LTV is configurable, defaults to 100 %, and exceeding it is a failure in
      Parts 49 and 52
- [ ] The number of runs that change between success and failure is recorded
- [ ] Automated test
