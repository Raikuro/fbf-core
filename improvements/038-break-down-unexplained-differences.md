# 038 - Break Down the Unexplained Differences

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-30
- **Related:** [064](064-own-data-files-in-a-study.md)

## Motivation
287 of 3,143 published values have no known cause.

## Findings of 2027-01-01
The main cause is the CPI that the author had on each date. Our CPI is the seasonally adjusted one of FRED
(`CPIAUCSL`) from 1947 on, which is revised every year.

- **Articles of 2016 and 2017:** the tables fit better with the CPI without seasonal adjustment (`CPIAUCNS`), which was
  not revised in the vintages compared. The author's returns of 2022 use the adjusted one: from 2014-01 to 2019-04 they match the vintage of
  February 2019, and from 2019-06 to 2020-12 that of February 2021, month by month.
- **Part 42:** the CPI of December 2020 was published on 2021-01-13, the day of the article. With the vintage of the
  day before and no inflation in December, the largest difference falls from $88 to $22, and 99 of the 100
  failure rates are equal. About 0.1 % of the level at the end of 2020 is left, against 0.39 %.

| Table | Unexplained | CPI of the date | Also a fitted return | Open | Largest open |
|---|---:|---:|---:|---:|---:|
| Part 1, table 01 | 18 | 11 | 4 | 3 | 0.70 points |
| Part 2, table 01 | 25 | 14 | 4 | 7 | 0.92 points |
| Part 2, updated table | 15 | 0 | 0 | 15 | 0.23 points |
| Part 19, table 01 | 11 | 7 | 1 | 3 | 0.04 points |
| Part 19, table 02 | 4 | 2 | 1 | 1 | 0.02 points |
| Part 20, table 02 | 7 | 2 | 0 | 5 | 0.04 points |
| Part 20, table 03 | 17 | 12 | 0 | 5 | 0.03 points |
| Part 20, table 04 | 106 | 53 | 11 | 42 | 0.96 points |
| Part 20, table 06 | 34 | 20 | 4 | 10 | 0.05 points |
| Part 42, table 05 | 40 | 0 | 7 | 33 | $22 |
| Part 42, table 01 | 10 | 9 | 0 | 1 | 0.07 points |
| **Total** | 287 | 130 | 32 | 125 | |

- **CPI of the date:** the author's returns of 2022, deflated again. No number is fitted to the tables.
- **Fitted return:** bonds at 2.55 % after ten years in Parts 1 and 2, which the article would show as 2.6 %; equity at 6.5 %
  after ten years in Parts 19 and 20, instead of an assumed 6.6 %; and 0.095 points in December 2020 in Part 42.
- **How strong it is:** the same returns with the wrong CPI also reproduce some of these values: 16 of the 43 of Parts 1 and 2,
  against 25, and 37 of the 179 of Parts 19 and 20, against 96. In Part 42, none, against 9. The evidence is strong for
  Parts 19, 20, and 42, and weak for Parts 1 and 2.
- **Rejected:** the CPI without adjustment in Part 42 and in the table of 2023; simple monthly future returns; the exact
  historical averages as future returns (6.64 and 2.64 %); other cutoffs and cohort ranges.

To repeat it: multiply each real return by the ratio of our CPI to the previous month, and divide it by that of
`CPIAUCNS` from 1947 on, or for Part 42 by that of the `CPIAUCSL` of 2021-01-12 from 2019-05 on. Both are in
[ALFRED](https://alfred.stlouisfed.org/).

## What is left
1. Publish the two CPI series in `fbf-data` as `v2`, and update the pin.
2. Use them in `tools/ern/compare_published_tables.py`, with the fitted returns as a separate outcome.
3. Move the conclusions to `docs/ERN_METHODOLOGY.md`, and rewrite the list of differences.

The studies and the engine do not change: the production CPI is correct.

## Acceptance criteria
- [x] Each value has a cause, or the reason why it cannot be known
- [x] `docs/UNEXPLAINED_DIFFERENCES.md` is updated, or deleted if it is empty

## Resolution
Done on 2027-01-01. The table above is from before the data of each article was used. With it, of 3,143 values 2,826 are
reproduced, 5 are mistakes of the articles, 145 need a fitted return, and 167 stay unexplained. They are all small, and
[`ERN_METHODOLOGY.md`](../docs/ERN_METHODOLOGY.md) says why: the original returns of each date and the decimals of the future returns are not available.
