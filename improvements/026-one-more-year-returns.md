# 026 - Correct the Returns of the Extra Working Year

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 010, 012

## Motivation
Comparing Part 42 with its published tables showed two errors in every study with extra
working years (`build_omy_study_plan`, `build_part42_study_plan`, and
`examples/studies/ern_part42.yaml`):

- **Each return of the extra year is applied twice.** `run_accumulation` in
  `src/fbf/core/study/internal/accumulation.py` multiplies the *units* by the change in price and
  then values them at the new price. Units must not change when the price does.
- **The 0.05 % fee is missing.** These studies reject `expense_ratio`. Without the fee the
  lowest 30-year budget is $72,755 instead of $72,283.

The tests do not find the first error because their references copy it:
`tests/support/ern/part42_recurrence.py` and `tests/unit/study/accumulation_oracle.py`.

Failures of the 4 % rule with data to 2020-12 and the 1,739 cohorts, in percent:

| Scenario | Article | Now | Without the double return |
|---|---:|---:|---:|
| 30 years | 6.0 | 5.69 | 5.69 |
| 30 years, one more year | 3.3 | 6.56 | 2.70 |
| 30 years, with contributions | 1.0 | 5.29 | 0.75 |
| 50 years | 12.2 | 11.44 | 11.44 |
| 50 years, one more year | 7.6 | 11.16 | 7.13 |
| 50 years, with contributions | 6.0 | 8.63 | 5.52 |
| 50 years, pension | 6.2 | 6.04 | 6.04 |
| 50 years, pension, one more year | 3.6 | 7.02 | 3.16 |
| 50 years, pension, with contributions | 1.4 | 5.06 | 1.04 |
| 50 years, pension, two more years | 0.0 | 4.26 | 0.00 |

Today, one more year of work makes a 30-year retirement fail more often. The last column
equals the independent calculation without the fee. With the fee, that calculation agrees with
the article as [the methodology](../docs/ERN_METHODOLOGY.md#part-42--one-more-year-syndrome)
describes.

## Proposal
1. In `run_accumulation`, keep the units when the price changes.
2. Accept `expense_ratio` in these studies, and charge it in the extra year and in retirement
   as the other studies do. Use 0.05 % in the Part 42 study.
3. Replace the copied references with values that do not come from the code: an example
   calculated by hand, and the published tables.

## Risks
- Every stored result of a study with extra working years changes. Studies without them change
  only if they use the new fee.
- Pinned test values change. The published ones must not.

## Tests
- $100 with a 10 % return in one month of extra work, without contributions, become $110.
- Without contributions, the extra year grows the portfolio by exactly the return of the market.
- The fee lowers the balance in the extra year and in retirement.
- The ten scenarios agree with the independent calculation.

## Acceptance criteria
- [x] Each return is applied once
- [x] The fee is configurable in these studies, and Part 42 uses 0.05 %
- [x] No test reference repeats the code it checks
- [x] The ten scenarios are compared with the published tables
- [x] Automated test

## Resolution
- `run_accumulation_phase` applies each return once and charges the fee. Studies with extra
  working years accept `expense_ratio`, and Part 42 uses 0.05 %.
- The copied references are gone. `test_accumulation.py` uses values calculated by hand,
  `part42_recurrence.py` follows the value of the portfolio and not its units, and
  `test_part42_published_tables.py` compares the ten scenarios with the published tables.
- With two more years no cohort fails, as in the article. A test required some failure there, which
  only happened because of the error; it now requires none.
