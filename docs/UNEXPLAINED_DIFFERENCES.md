# Unexplained Differences from the Articles

Temporary list for the owner to review. It holds only differences between our results and an
article whose cause is not known. When one is explained, move the conclusion to
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) and delete its entry. Delete this file, and the
links to it, when it is empty.

For each one, record the case, the published value, ours, what was ruled out, and how to
repeat it.

## 1. Part 42: budgets from the 1940s on, and failures over 50 years

- **Case:** the ten scenarios of the article, with its return assumptions, the 0.05 % fee, and
  data to 2020-12. The values come from a calculation that does not use our engine; the engine
  agrees with the article within the same margins.
- **Budgets by decade (table 05):** the 1920s and 1930s and most of the 1940s agree within $5.
  Later decades are always lower in ours, by up to 0.55 % in the 1990s and 2000s.
- **Failures of the 4 % rule (table 01):** 18 of 100 values differ by 0.2 to 0.7 points, 14 of
  them in the scenarios of 50 years without a pension or with it but no extra year. Examples:

  | Scenario and group | Article | Ours |
  |---|---:|---:|
  | 50 years, all cohorts | 12.2 % | 12.4 % |
  | 50 years, CAPE > 20 | 31.8 % | 32.2 % |
  | 50 years with one more year, CAPE > 20 | 22.4 % | 23.1 % |

- **Ruled out:** cutoffs of 2020-09, 2020-11, and 2021-01, which fit worse, and a CAPE without
  the lag of one month.
- **Possible cause, not confirmed:** later revisions of the return data.
- **Not stated by the article:** its data cutoff.
- **Repeat:** `python tools/ern/compare_published_tables.py`, with `--part42-cutoff YYYY-MM` for
  another cutoff.

## 2. Parts 19 and 20: small differences that the data of the time does not remove

- **Case:** the 2,096 values of the tables of both articles, with data to 2017-07 and the default
  future returns of the project.
- **Active glidepaths:** 288 of 630 values are more than one unit away. The cause is known: the
  tables take the peak of the nominal index since the retirement. With that rule 78 remain.
  Card [027](../improvements/027-active-glidepath-peak.md) proposes it.
- **Fixed shares and passive glidepaths:** 224 of 1,466 values are more than one unit away, by at
  most 0.10 points in a withdrawal rate and 3.5 points in a failure rate. The largest are the
  failures at 4 % over 60 years of the glidepaths from 20 to 60 %.
- **Possible causes, not confirmed:** the future returns, which the article only calls
  "conservative", and later revisions of the data.
- **Older study:** 20 of 46 values chosen from the same tables are classified as unexplained with
  current data, in
  [Part 19/20 residual differences](ERN_METHODOLOGY.md#part-1920-residual-differences).
- **Repeat:** `python tools/ern/compare_published_tables.py`. The conclusions are in
  [Parts 19 and 20 with article data](ERN_METHODOLOGY.md#parts-19-and-20-with-article-data).

## 3. Part 63: worst real drawdown of the 75/25 portfolio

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
