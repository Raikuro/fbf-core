# Unexplained Differences from the Articles

Temporary list for the owner to review. It holds only differences between our results and an
article whose cause is not known. When one is explained, move the conclusion to
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) and delete its entry. Delete this file, and the
links to it, when it is empty.

For each one, record the case, the published value, ours, what was ruled out, and how to
repeat it.

## 1. Part 49: portfolio of September 1929 near its lowest point

- **Case:** September 1929 cohort, $1,000,000, 75 % equity without rebalancing, all spending
  ($40,000 a year) from the loan, 3 % real interest.
- **Article:** in month 238, its lowest point, the portfolio is $1,185,000 and the loan
  $1,085,000, so $100,000 remain.
- **Ours, on 2026-12-28:**

  | Month (counted from 0) | Portfolio | Loan | Remaining |
  |---:|---:|---:|---:|
  | 236 | 1,066,475 | 1,076,223 | -9,748 |
  | 237 | 1,071,517 | 1,082,247 | -10,730 |
  | 238 | 1,133,182 | 1,088,286 | 44,896 |

- **Why it matters:** the loan agrees within 0.3 %, but the portfolio is 4.4 % smaller in month
  238. Under D023 our run fails at month 236, while the article's loan never passes the
  portfolio. The article still calls the case a margin call blowup.
- **Ruled out:** how the interest is compounded (card 024). With ERN's formula, $6,001 are
  still missing in month 237.
- **Not checked:** the data version, and whether the article rebalances or counts the months
  differently.
- **Repeat:** `test_experiment_c_chart_reproduction_observe_only` in
  `tests/functional/ern/test_part49_canonical_bf.py` runs this case. It accepts a 5 % difference,
  so it passes.

## 2. Parts 19 and 20: 20 of 46 published values

- **Case:** experiments A to D. Of 46 values, 23 are reproduced, 3 differ for a known reason,
  and 20 differ without one.
- **Known so far:** ending the data in July 2017 leaves 16 of the 20.
- **Not stated by the articles:** the numerical forward returns, the CAPE lag, the data version,
  and the interpolation and rounding rules.
- **Details:** [Part 19/20 residual differences](ERN_METHODOLOGY.md#part-1920-residual-differences)
  and the `tests/fixtures/ern/part1920_residual_*.json` fixtures. Card
  [012](../improvements/012-article-era-datasets.md) works on the data.
