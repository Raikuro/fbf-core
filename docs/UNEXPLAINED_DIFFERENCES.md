# Unexplained Differences from the Articles

Temporary list for the owner to review. It holds only differences between our results and an
article whose cause is not known. When one is explained, move the conclusion to
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) and delete its entry. Delete this file, and the
links to it, when it is empty.

For each one, record the case, the published value, ours, what was ruled out, and how to
repeat it.

The [classification](ERN_METHODOLOGY.md#classification-of-the-published-values) counts the values
of entries 1 to 3. To list them, run `python tools/ern/compare_published_tables.py`. The engine
gives the same results as that calculation, so the cause is in the data or in a rule that the
article does not state.

## 1. Parts 1 and 2: success rates one point away

- **Case:** 18 of 180 values of Part 1 and 25 of 450 of Part 2, with the cutoff and the future
  returns that Part 1 states. Before rounding, the largest differences are 0.77 and 0.81 points,
  about 14 of 1,739 cohorts.
- **Updated table of Part 2 (data to 2023-05):** the 20 failsafe rates are reproduced, but 41 of the
  180 success rates are not, by up to 0.56 points. The article does not state its future returns.
- **Ruled out:** the author's returns of 2022, which do not improve the first tables as a whole,
  and cutoffs one month earlier or later in Part 2.
- **Possible cause, not confirmed:** the return data of 2016, which we do not have.

## 2. Parts 19 and 20: small differences

- **Case:** 246 of 2,096 values, even with the
  [future returns of 2017 and the CAPE of that year](ERN_METHODOLOGY.md#parts-19-and-20-with-article-data):
  140 withdrawal rates, by at most 0.06 points, and 106 failure rates, by at most 1 point.
- **Possible causes, not confirmed:** the future returns of bonds in the first ten years, which no
  article states, and later revisions of the return data.

## 3. Part 42: small differences

- **Case:** 40 of 90 budgets, by at most $88 a year (0.11 %), and 10 of 100 failure rates, by at most
  0.23 points, even with the author's returns of 2022.
- **Ruled out:** cutoffs of 2020-10, 2020-11, and 2021-01, which fit worse, and a CAPE without
  the lag of one month.
- **Possible cause, not confirmed:** the article is of January 2021, and those returns are of 2022.

## 4. Part 63: worst real drawdown of the 75/25 portfolio

No study reproduces Part 63. This is only a check of the data and of the drawdown calculation.

- **Case:** 75 % equity and 25 % bonds, rebalanced every month, without withdrawals. The article
  covers 1871 to 2025; our data ends in June 2026, but every equity and 75/25 low is in 1932.
- **Values, on 2026-12-28:**

  | Portfolio | Returns | Article | Ours |
  |---|---|---:|---:|
  | 100 % equity | nominal | -83.67 % | -83.66 % |
  | 100 % equity | real | -79.37 % | -79.35 % |
  | 75/25 | nominal | -72.32 % | -72.29 % |
  | 75/25 | real | **-61.72 %** | **-64.99 %** |

- **Possible cause, not confirmed:** a mistake in the article's table. It gives the same -61.72 %
  for the 70/20/10 portfolio with gold, although the two differ in nominal terms (-72.32 % and
  -69.68 %).
- **Ruled out:** our drawdown code. A separate calculation from the CSV files gives the same value.
- **Not checked:** the real bond returns. The worst real drawdown of bonds alone also differs:
  -60.66 % in the article and -58.21 % in ours.
- **Repeat:** compound `0.75 * equity + 0.25 * bond` from `spx_tr_real.csv` and
  `bond_10y_tr_real.csv` in `data/inputs/ern/`, and take the largest fall from a previous peak.
  The article's table is "Simulated return stats: 1871 to 2025" in
  [Part 63](https://earlyretirementnow.com/2025/11/12/momentum-trend-following-swr-series-part-63/).
