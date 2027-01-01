# Unexplained Differences from the Articles

Temporary list, until [card 038](../improvements/038-break-down-unexplained-differences.md) breaks it down. It holds only differences between our results and an
article whose cause is not known. When one is explained, move the conclusion to
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) and delete its entry. Delete this file, and the
links to it, when it is empty.

For each one, record the case, the published value, ours, what was ruled out, and how to
repeat it.

The [classification](ERN_METHODOLOGY.md#classification-of-the-published-values) counts these values:
287 of 3,143. To list them, run `python tools/ern/compare_published_tables.py`. The engine
gives the same rate for each cohort as that calculation, so the cause is in the data or in a rule that
the article does not state.

In entries 1 and 2, what is left has the size of a revision of the return data: exchanging our returns for the
[author's of 2022](ERN_METHODOLOGY.md#part-42--one-more-year-syndrome) moves the values by similar amounts. Only the data that the
author had on each date could confirm it, and we do not have it.

## 1. Parts 1 and 2: success rates one point away

- **Case:** 18 of 180 values of Part 1 and 25 of 450 of Part 2, with the cutoff and the future
  returns that Part 1 states. Between 1 and 6 cohorts of 1,739 separate each one from the published
  value. The author's returns of 2022 change the rounded value of 38 of the 630.
- **Updated table of Part 2 (data to 2023-05):** the 20 failsafe rates are reproduced, but 15 of the
  180 success rates are not, by up to 0.23 points. The article does not state its future returns; the fitted
  ones are 4 and 1.5 %, then 7 and 2.25 %.
- **Ruled out:** the author's returns of 2022, for equity, bonds, or both, which do not improve the first tables as a whole;
  cutoffs one month earlier or later; other future returns, which do not fit clearly better; simple instead of compound monthly future returns;
  and a constant difference in the returns of equity or bonds.
- **Possible cause, not confirmed:** the return data of 2016.

## 2. Parts 19 and 20: small differences

- **Case:** 179 of 2,096 values, even with the
  [percentile rule of Matlab, the future returns of 2017, and the CAPE of that year](ERN_METHODOLOGY.md#parts-19-and-20-with-article-data):
  73 withdrawal rates, 59 of them by at most 0.02 points and the largest by 0.06, and 106 failure rates, by at most 4
  cohorts of 415 (1 point).
- **Ruled out:** simple instead of compound monthly future returns, other percentile rules, and other future
  returns, which do not fit clearly better.
- **Possible causes, not confirmed:** the future returns of bonds in the first ten years, which no
  article states, and later revisions of the return data. The author's returns of 2022 change the withdrawal rates
  by up to 0.04 points and the failure rates by up to 1 point.

## 3. Part 42: one number, the level at the end of 2020

- **Case:** 40 of 90 budgets, by at most $88 a year (0.11 %), and 10 of 100 failure rates, by at most
  0.23 points, even with the author's returns of 2022.
- **What is known:** a single number removes almost all of it. With a portfolio 0.39 % higher at the end of 2020,
  every budget is within $5, and 99 failure rates are equal to the published ones, although the number was fitted
  only to the budgets.
- **Not known:** where the 0.39 % comes from, or in which month. An extra return of 0.30 to 0.40 points in
  any one month from 2017-09 to 2020-12 fits about as well.
- **Ruled out:** cutoffs of 2020-09, 2020-10, 2020-11, and 2021-01, which fit worse, and a CAPE without
  the lag of one month.
- **Possible cause, not confirmed:** the article is of January 2021, and those returns are of 2022, so the latest
  returns or inflation may have been provisional.
