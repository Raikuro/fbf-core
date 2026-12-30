# ERN Methodology and Acceptance

This document is authoritative for current ERN research methodology, published
acceptance anchors, and settled methodological conclusions. Dataset inventory,
canonical source policy, provenance, and frozen artifacts are authoritative in
[`DATASETS.md`](../DATASETS.md). Extraction, regeneration, and validation
commands are in [`DEVELOPMENT.md`](DEVELOPMENT.md). The articles and their author are in
[`REFERENCES.md`](REFERENCES.md).

---

## 1. Simulation Methodology

### Cohort window

Retirement label `W` maps to runtime start `W-1`: the initial withdrawal is
taken at the previous month's closing price. A horizon of `T` months therefore
consumes `T+1` market snapshots and `T` return intervals. The canonical
`1,739`-cohort universe runs from `1871-02` through `2015-12`.
Without explicit cohort bounds, the study builder covers every `W` for which the
dataset holds `T+1` snapshots counted from `W`: with a 60-year cohort horizon, exactly
this universe.

### Ordering and fees

ERN's published monthly retirement order withdraws before the month's market
return. [Part 1](https://earlyretirementnow.com/2016/12/07/the-ultimate-guide-to-safe-withdrawal-rates-part-1-intro/)
takes the initial withdrawal at the previous month's close, grows the remainder
through the current month, then withdraws the next installment and rebalances at
month end. [Part 8](https://earlyretirementnow.com/2017/02/01/the-ultimate-guide-to-safe-withdrawal-rates-part-8-technical-appendix/)
confirms the cash-flow timing: the final month's withdrawal earns the final
month's return because it is taken at the beginning of the month while final
value is marked at the end. [Part 39](https://earlyretirementnow.com/2020/08/05/rebalance-swr-series-part-39/)
confirms the first withdrawal occurs on the prior month-end (August 31 for a
September 1 retirement) and that monthly rebalancing was used throughout the
series, including Part 19 and Part 20. Part 39's description of withdrawing and
rebalancing after a month's returns is consistent with Part 1's next month-end
installment, which then precedes the following month's return.

The calendar order is therefore `withdrawal → market return → rebalance`.
FBF's `withdrawal → rebalance → market return` recurrence
applies the same target-weight return after withdrawal; because Part 1
rebalances to target at each month end, the two descriptions share the same
withdrawal-before-return cash-flow timing. The market-first alternative pairs
the withdrawal with the preceding return, contrary to Part 8 and Part 39.

The production oracle uses the additive monthly expense ratio:

```text
portfolio_return_t = w_eq * equity_real_t + w_bond * bond_real_t - fee_annual / 12
```

A comparison based on T+1 terms and a multiplicative fee is not a validation target
and must not determine production expected values.

### Forward projection

Persisted market/CPI data are historical only and end at `2026-06` by default;
projection begins `2026-07`. Runtime coverage is derived from the latest
included cohort plus its maximum horizon. The canonical dataset therefore
contains `2,460` monthly snapshots through `2075-12`; under the `W-1` cohort
window the last 60-year path consumes snapshots from `2015-11` through
`2075-11`. Studies may configure an earlier historical cutoff and their own
forward assumptions. Explicit projection end dates and required-through dates
must be the first day of a month; non-month-start values are rejected rather
than silently changing the effective end. Monthly forward rates use
`(1 + annual_rate) ** (1/12) - 1`:

| Asset | Months 1-120 | Month 121 onward |
|---|---:|---:|
| Equity | 4.0% | 5.5% |
| Bonds | 2.5% | 2.25% |

FFR observations beyond the effective historical cutoff are controlled
explicitly by `dataset.projection.ffr.policy` in study YAML (or
`ProjectionConfig.ffr` in the Core API). The supported policies are
`last_observed_at_cutoff` (default), `constant_rate`, and `fail`. The configured
policy is authoritative; no global switch overrides it.

### Active-glidepath ATH

ERN's active glidepath increases equity only when the S&P 500 is below its
all-time high. In the glidepaths of Parts 19 and 20, the index is the nominal S&P 500
total return index with month-end values, and the peak is the highest value since the
start of the retirement, so the first month never advances. The nominal level is the
real level of `spx_tr_real.csv` multiplied by the CPI.

Part 52 and the state stored in each snapshot (`is_ath`, `is_underwater`, `running_ath`)
use the CPI-adjusted real index and its peak since 1871.

The published evidence is:

- [Part 19, "Equity Glidepaths in Retirement"](https://earlyretirementnow.com/2017/09/13/the-ultimate-guide-to-safe-withdrawal-rates-part-19-equity-glidepaths/)
  (2017-09-13), section "Simulation assumptions" → "Two different assumptions
  for the glidepaths: Passive vs. Active" → "Active", defines the rule:
  "increase the equity share only when equities are 'underwater,' i.e. when the
  S&P500 index is below its all-time high." The article body does not state the
  price/inflation basis. The author clarifies in [comment #35147](https://earlyretirementnow.com/2017/09/13/the-ultimate-guide-to-safe-withdrawal-rates-part-19-equity-glidepaths/comment-page-4/#comment-35147)
  (2025-01-10): "Yes, the all-time high is the total return, adjusted for CPI
  inflation. Last closing date of the month."
- [Part 52, "Timing Leverage in Retirement"](https://earlyretirementnow.com/2022/03/21/timing-leverage-in-retirement-swr-series-part-52/)
  (2022-03-21), section "Pay back the loan when we're back at a fresh all-time
  high!", uses "a fresh all-time high in the S&P 500 Total Return Index"; the
  chart caption says "new (real) all-time-high." The [author comment #34632](https://earlyretirementnow.com/2022/03/21/timing-leverage-in-retirement-swr-series-part-52/#comment-34632)
  (2024-11-04) states: "I did use the CPI-adjusted (real) S&P 500 TR returns
  for the replenish timing."
- [Part 58, "Flexibility is Overrated"](https://earlyretirementnow.com/2023/06/16/flexibility-swr-series-part-58/)
  (2023-06-16), section "Why 5.5% isn't the new 4%…", third methodology bullet,
  states: "I use the S&P500 (and predecessors) total return index… I adjust the
  equity index with CPI inflation to determine the real drawdowns… I base the
  all-time high on the month-end values only."

The published tables of Parts 19 and 20 contradict the comment of 2025: active glidepaths fit
much better with the nominal index and its peak since the retirement
([evidence](#parts-19-and-20-with-article-data)).
So does the chart of active glidepaths of Part 19: 1.5 pixels of mean distance to its
16 curves, against 48 with the real index and the same peak, and 74 with the real index
since 1871.

The sources do not explicitly specify projected-period ATH handling. FBF continues the same
conventions through projected periods, using projected real returns and the CPI projection,
which is constant by default. The nominal `spx_tr.csv` series is auxiliary: only
`compare_published_tables.py` uses it, to check the rule without the engine.

### CAPE conditioning

Four-level regimes: `BELOW_15` (<15), `MODERATE` (15-<20), `HIGH` (20-<30), and
`EXTREME` (>=30). Part 3 states that cohorts are classified by CAPE at the start
of retirement but does not explicitly document a lag. The previous-month Shiller
CAPE (`CAPE_{t-1}`) convention follows the author's own calculations, not the
text of an article, and is used by production. The binary Part 19/20
population also uses `CAPE at t-1 > 20`
(`HIGH`), falling back to the first cohort's own CAPE when no prior observation
exists. A cohort lacking a prior-month observation receives no four-regime
classification and is excluded from four-regime statistics. `cape_available`
and `cape_value` describe cohort-month CAPE and are independent of
`cape_regime`, so `(cape_value=None, cape_regime="EXTREME")` is valid.
`cape_regime_unavailable` counts entries without a usable prior-month CAPE
observation. Part 3's `excluded_no_cape` counts units without four-regime
metadata, not necessarily missing cohort-month CAPE. `require_cape` continues
to govern cohort-month CAPE availability independently. In the canonical
universe the first cohort (`1871-02`) has a prior observation (`1871-01`), so
no cohort is excluded. CAPE is the canonical series defined in
`DATASETS.md`; it is not evidence of the exact 2016 Shiller data vintage (see
[Historical CAPE provenance](#historical-cape-provenance-and-2016-vintage)).

### Part 52 FFR treatment

The Part 52 loan rate is FFR plus a fixed spread, divided by 12, deflated by
`CPI_{t-1}/CPI_t`, with a one-month FFR lag and interest applied before the
current draw/repayment. The historical FFR segment, compiled by the author, ends in
`2021-12`; before July 1954 it is a short-term yield whose source is not
documented. The frozen FRED extension is the same H.15 effective-rate measure
and is admissible only in the historical diagnostic. Forward-filled months are
never part of historical acceptance. See `DATASETS.md` for provenance and
restrictions.

---

## 2. Published Acceptance Anchors

Anchors are values stated by the published ERN articles. They are independent
of the current implementation and must not be re-baselined when data or code
changes. Differences are findings to classify, not permission to update the
anchor.

### Part 1 SWR grid

The conformance matrix
`tests/fixtures/ern/swr_grid_oracle.csv` is generated by
`tools/ern/swr_grid_oracle.py` from the canonical returns and projection
rules, without the engine. The production full grid must match it exactly for its declared cells.

### Part 2 — Capital Preservation vs. Capital Depletion

| Equity | Rate | Horizon | Final target | Published |
|---:|---:|---:|---:|---:|
| 100% | 3.5% | 60Y | 0% | 98% |
| 100% | 3.5% | 60Y | 100% | 96% |
| 100% | 4.0% | 30Y | 0% | 97% |
| 100% | 4.0% | 30Y | 100% | 80% |

Acceptance: rounded success rate within 1 percentage point on the verified
canonical dataset with the article's cohort window.

Deterministic warm-up values (constant 4% real return, beginning-of-month
withdrawal): 5.66% (30Y, FV 0%), 4.79% (30Y, FV 50%), 4.33% (60Y, FV 0%),
4.12% (60Y, FV 50%), 3.92% (60Y, FV 100%).

### Part 3 — Equity Valuation Using CAPE

| Experiment | Horizon | Equity | CAPE condition | Published |
|---|---|---:|---|---:|
| A (4% SWR, 0% TV) | 30Y | 100% | 20-30 | 89% |
| A (4% SWR, 0% TV) | 60Y | 100% | 20-30 | 72% |
| B (4% SWR, 50% TV) | 60Y | 100% | 20-30 | 71% |
| C (3.5% SWR, 50% TV) | 60Y | 100% | overall | 96% |
| C (3.5% SWR, 50% TV) | 60Y | 100% | 20-30 | 88% |
| D (3.25% SWR, 50% TV) | 60Y | 100% | 20-30 | 97% |

Acceptance: within 1 percentage point. The 2023 article erratum changes the
CAPE failure threshold from 20 to 15; it does not change the four regime
boundaries.

The published D value is the `CAPE 20-30` result. The D overall-population
result is a diagnostic only and must not be compared with 97%.

#### 2016 historical replication configuration

`src/fbf/core/research/config/part3_2016.yaml` is a separate, non-canonical
configuration for the December 2016 article's Part 3 assumptions. It retains
the canonical `1,739`-cohort universe (`1871-02` through `2015-12`) and the
30-year and 60-year horizons, but uses a `2016-09-01` historical cutoff.

The forward projection uses `6.6%` real equity throughout, `0%` real bonds for
the first 120 projection months and `2.6%` thereafter, zero inflation, and a
`0.05%` additive annual expense ratio. With the September 2016 cutoff, the
first projection phase covers October 2016 through September 2026; the second
phase begins in October 2026.

Under this configuration, all six published anchors are within the one
percentage-point tolerance:

| Anchor | Simulated | Published |
|---|---:|---:|
| A/30Y/CAPE20-30 | `89.66%` (`321/358`) | 89% |
| A/60Y/CAPE20-30 | `72.07%` (`258/358`) | 72% |
| B/60Y/CAPE20-30 | `71.23%` (`255/358`) | 71% |
| C/60Y/overall | `96.26%` (`1674/1739`) | 96% |
| C/60Y/CAPE20-30 | `88.83%` (`318/358`) | 88% |
| D/60Y/CAPE20-30 | `97.21%` (`348/358`) | 97% |

The `D/60Y` overall diagnostic is `99.08%` (`1723/1739`) and is not a published
anchor. Under prior-month CAPE, the HIGH denominator is `358`, not `359`, and
`BELOW_15` contains `803` rather than `802` cohorts. Published article values
are rounded; rounded headline agreement does not imply exact count reproduction.

Published anchors are approximate integer or chart-derived values, so this
configuration does not claim exact reproduction of the article. The production path
values the portfolio at `W-1`, withdraws, and then applies the cohort-month return.
All six anchor counts match an [independent calculation](#independent-check). The canonical 2026
configuration is a separate study and is not expected to reproduce the 2016 anchors;
its E2E tests assert canonical regression snapshots, and its published-value
comparisons are diagnostic only.

This is not proof that every detail of the original 2016 GNU Octave research engine has been
reproduced.

#### Primary-source methodology evidence

The relevant published sources are:

- Part 1, [The Ultimate Guide to Safe Withdrawal Rates, Part 1](https://earlyretirementnow.com/2016/12/07/the-ultimate-guide-to-safe-withdrawal-rates-part-1-intro/) (2016-12-07).
- Part 3, [The Ultimate Guide to Safe Withdrawal Rates, Part 3](https://earlyretirementnow.com/2016/12/21/the-ultimate-guide-to-safe-withdrawal-rates-part-3-equity-valuation/) (2016-12-21).
- Part 8, [The Ultimate Guide to Safe Withdrawal Rates, Part 8](https://earlyretirementnow.com/2017/02/01/the-ultimate-guide-to-safe-withdrawal-rates-part-8-technical-appendix/) (2017-02-01).

Part 1 documents monthly inflation-adjusted total returns from January 1871
through September 2016. It states that the initial withdrawal is taken at the
previous month's closing price, the remaining portfolio grows through the
current month, and the next withdrawal and rebalancing occur at month-end. Part
8 formalizes beginning-of-month withdrawals and shows that the final month's
withdrawal still earns the final month's return. Part 3 identifies Shiller CAPE
as the valuation measure and defines the four CAPE buckets.

| Convention | Published evidence | Verification |
|---|---|---|
| Withdrawal at the previous month's close, before the cohort-month return | Part 1; Part 8 beginning-of-month formula | Planner starts at `W-1`; kernel withdraws before growth |
| Monthly target-weight rebalancing | Part 1 end-of-month rebalancing; Part 8 monthly return formulas | Constant-weight growth factor |
| Annual fee drag | Part 1 specifies `0.05%` | Articles do not state monthly placement; production subtracts `0.0005/12` from the blended return, as the author's own calculations do |
| CAPE buckets `<15`, `15-20`, `20-30`, `>30` | Part 3 | Production uses the prior month's CAPE and classifies exact `30` as `EXTREME`; Part 3 does not state the lag explicitly |
| Terminal wealth target | Parts 1, 3, and 8 | Success requires terminal wealth at least the target fraction of initial wealth; production applies the target at the end of the final month |

The specification supports verification of the documented method. It does not
establish source-code identity with the unavailable original Octave engine, and
it does not identify the exact Shiller data vintage used in 2016.

#### Controlled decomposition of the canonical 2026 C divergence

The run labels A-C here are decomposition labels, not Part 3 experiments. All
runs use experiment C (`3.5%` withdrawal, `50%` final target, `100%` equity,
60-year horizon); bond projection is irrelevant because equity is 100%.

| Run | Historical cutoff | Equity projection | Overall | CAPE 20-30 |
|---|---|---|---:|---:|
| A | 2016-09-01 | 6.6% | 96.26% (`1674/1739`) | 88.83% (`318/358`) |
| B | 2026-06-01 | 6.6% | 97.99% (`1704/1739`) | 91.62% (`328/358`) |
| C | 2016-09-01 | 4.0% then 5.5% | 95.69% (`1664/1739`) | 88.27% (`316/358`) |
| Canonical | 2026-06-01 | 4.0% then 5.5% | 97.76% (`1700/1739`) | 91.62% (`328/358`) |

Extending the cutoff adds realized returns from Oct 2016–Jun 2026, compounding
to `2.950x` versus `1.865x` under 6.6%, and accounts for about `1.73` points
overall and `2.79` points in CAPE 20-30. The lower canonical projection alone
subtracts about `0.58` points overall and `0.56` points in CAPE 20-30. Twenty-six
cohorts change from failure to success; ten are in CAPE 20-30 and sixteen above
30. The canonical C divergence is therefore expected from data vintage and
projection assumptions, not a C-specific implementation defect.

#### Independent check

A separate calculation with the author's own formulas gives the highest rate of each cohort. It
has no Part 3 four-regime table, so its per-cohort values are aggregated with prior-month Shiller
CAPE. This was a manual check, and no test repeats it. With aligned
cutoffs and projection starts, the counts match production:

| Comparison | Production and independent calculation |
|---|---|
| 2016 C/60Y overall | `1674/1739` |
| 2016 C/60Y CAPE 20-30 | `318/358` |
| 2016 D/60Y overall | `1723/1739` |
| 2016 D/60Y CAPE 20-30 | `348/358` |
| 2026 C/60Y overall | `1700/1739` |
| 2026 C/60Y CAPE 20-30 | `328/358` |

The 2016 C and D classifications match for each of the `1,739` cohorts. A cutoff or
projection start that differs by a few months changes A/30Y and B/60Y boundary cohorts,
so align both before comparing.

#### Cohort date range and count reconciliation

Part 1 describes "1,739 possible retirement start dates between February 1,
1871, and December 1, 2016." That range is internally inconsistent. February
1871 through December 2015 inclusive is exactly `1,739` months; extending
through December 2016 would produce `1,751`. The article's "1871-2015" chart
heading, Part 8's "1,700+ retirement cohorts (starting between 1871 and 2015)",
and the author's own calculations, which run from `1871-02` to `2015-12`, all support the
December 2015 endpoint.
No month in that interval is excluded, and the September 2016 data end is return
coverage, not the cohort-start endpoint. The December 2016 wording is treated as
a typographical error.

#### Historical CAPE provenance and 2016 vintage

Part 3 links Shiller's `ie_data.xls` and reports a September 2016 CAPE just under 27,
but gives no download date, file version, or vintage. A Wayback snapshot captured at
`20161202223950` reports `26.770...` for that month. It is contemporaneous, but not
proven identical to the data the author used.

The canonical series is not that vintage: every one of the `1,632` overlapping
months from 1881 through 2016 differs (mean absolute difference `0.241`, maximum
`3.973`). The canonical series also has values for `1871-1880`, which the archive marks as `NA`.
Their derivation is not documented.

The effect on the published anchors is small. Replacing only the CAPE series in
`part3_2016.yaml` changes no success or failure and no final wealth. It changes `38`
cohort regime classifications, which moves these anchors:

| Anchor | Current vintage | Archived vintage | Δ pp |
|---|---|---|---:|
| A/30Y/CAPE20-30 | `321/358` (89.66%) | `320/358` (89.39%) | -0.28 |
| C/60Y/CAPE20-30 | `318/358` (88.83%) | `317/358` (88.55%) | -0.28 |
| D/60Y/CAPE20-30 | `348/358` (97.21%) | `347/358` (96.93%) | -0.28 |

The other three do not change, and all six stay within tolerance. The exact 2016
Shiller vintage, the origin of the 1871-1880 values, and equivalence to the unavailable
GNU Octave source cannot be established. The bounded anchor
effect is shown above; the current CAPE series remains canonical.

### Part 19 — Equity Glidepaths

Published Experiment B evidence (CAPE > 20):

| Configuration | Published |
|---|---:|
| Static 75% failsafe | 3.25% |
| 60→100% glidepath failsafe, 0.3% and 0.4% passive | 3.44% and 3.42% |
| Same, 0.3% and 0.4% active | 3.42% and 3.47% |
| Static 80% 5th percentile | 3.47% |
| 60→100% glidepath 5th percentile, 0.3% and 0.4% passive | 3.61% and 3.57% |

Part 19 publishes 24 glidepath configurations and Part 20 publishes 32.
Hypothesis A, which reverses the sourced withdrawal-before-return order, is rejected. The market-first counterfactual improves 4 classifications, worsens 14,
and raises aggregate absolute error from `36.52` to `42.42`. Evidence is in
`tests/fixtures/ern/part20_market_first_counterfactual.json` and the article
sources cited in Ordering and fees and Active-glidepath ATH.

### Parts 19 and 20 with article data

All 2,096 published values of tables 01 and 02 of Part 19 and 02, 03, 04, and 06 of Part 20,
against a calculation that does not use the engine. One unit is the last digit shown:

| Data | Strategies | Values | Equal | One unit away | Further |
|---|---|---:|---:|---:|---:|
| Current data and future returns | Fixed | 506 | 226 | 69 | 211 |
| | Passive | 960 | 571 | 202 | 187 |
| | Active | 630 | 335 | 105 | 190 |
| To 2017-07 | Fixed | 506 | 353 | 102 | 51 |
| | Passive | 960 | 714 | 199 | 47 |
| | Active | 630 | 458 | 120 | 52 |
| To 2017-07, real peak since 1871 | Active | 630 | 207 | 167 | 256 |

- **Fixed and passive:** the data of the time removes about 75 % of the differences of more
  than one unit. The rest are small: at most 0.06 points in a withdrawal rate and 1 point in a
  failure rate.
- **Active:** they agree as well as the passive ones, but only with the nominal peak since the
  retirement: see [Active-glidepath ATH](#active-glidepath-ath). Of their 504 withdrawal rates in
  tables 01 of Part 19 and 02, 03, and 06 of Part 20, 91 % are within 0.01 points before rounding.
- **Part 19, table 02:** each date is the last day of the first month of retirement. The row "60 to
  100 %, 0.4 %, active" fits a slope of 0.3 % within 0.02 points.

**Percentiles:** the articles do not state the rule. This calculation uses that of `prctile` in Matlab, the
program of the author: it interpolates between the cohorts, and the one in position `i` of `n` is the
percentile `(i - 0.5) / n`. With the data to 2017-07 and the CAPE of 2017, 226 values are not reproduced,
against 298 with the largest rate that fails in at most that share of the cohorts, and 319 to 492 with the other
interpolations tried. In the 1 % columns they fall from 79 to 16. The studies of the engine use the
largest rate that fails in at most that share
([D050](DECISIONS.md#d050-two-percentile-rules-one-for-studies-one-to-compare-with-the-articles)).

**Future returns:** the author changes them with the market conditions of each date. All are real
and annual, for the first ten years and then after:

| Date | Source | Equity | Bonds |
|---|---|---|---|
| 2016-12 | [Part 1](https://earlyretirementnow.com/2016/12/07/the-ultimate-guide-to-safe-withdrawal-rates-part-1-intro/) | 6.6 % | 0 %, then 2.6 % |
| 2017-01 | [Part 6](https://earlyretirementnow.com/2017/01/18/the-ultimate-guide-to-safe-withdrawal-rates-part-6-a-2000-2016-case-study/) | 6.6 % | 0.5 %, then 2.6 % |
| 2017-01 | [Part 7](https://earlyretirementnow.com/2017/01/25/the-ultimate-guide-to-safe-withdrawal-rates-part-7-toolbox/) | 5 % | 0.5 %, then 2 % |
| 2017-08 | [Ten-year forecast](https://earlyretirementnow.com/2017/08/09/us-equity-returns-history-and-10-year-forecast/) | 3.75 % for ten years | - |
| 2017-09 | Parts 19 and 20 | "Conservative" | "Conservative" |
| 2018-08 | [Part 28](https://earlyretirementnow.com/2018/08/29/google-sheet-updates-swr-series-part-28/) | 3.75 %, then 5 % | 0.25 %, then 1.5 % |
| 2021-01 | Part 42 | 3.5 %, then 5 % | 0 %, then 1.5 % |
| 2026 | [Safe Retirement Spending](https://saferetirementspending.com/methodology/), the default ones of the project | 4 %, then 5.5 % | 2.5 %, then 2.25 % |

The studies of Parts 19 and 20 use 3.75 %, then 6.6 % for equity, and 1.5 %, then 2.6 % for bonds:

- **Equity, first ten years:** the forecast of 2017-08, which the author calls "the rate of return I
  use for my own projections".
- **After ten years:** the averages of Parts 1 and 6. That Parts 19 and 20 keep them is an
  assumption; the 5 and 1.5 % of Part 28 fit much worse.
- **Bonds, first ten years:** no article states the 1.5 %. It is the value that fits the fixed shares
  best, and also the glidepaths, which were not in the fit.

| Future returns, with data to 2017-07 | Values reproduced, of 2,096 |
|---|---:|
| Those of the studies | 1,841 |
| Default ones of the project | 1,685 |
| Part 1 | 1,477 |
| Part 42 | 1,280 |

**CAPE of 2017:** the published failure rates are multiples of 1/415, the number of cohorts above 20
with the CAPE that was public then; the current one gives 416. The studies use the current one, and
only the [classification](#classification-of-the-published-values) uses that of 2017.

### Part 19/20 residual differences

An older study covers 46 of the 69 values of Experiments A to D in
`tests/fixtures/ern_part20_e2e_audit.yaml`: 10, 7, 25, and 4 of the 10, 11, 42, and 6. It took them
from the list of an earlier report, made to test the order of withdrawal and return. No rule left
the other 23 out. The [classification](#classification-of-the-published-values) covers all
2,096 values of both articles and is the current answer.

With current data the study gives `22 REPRODUCED / 5 EXPLAINED / 19 UNEXPLAINED / 0 CAPABILITY
GAP`. The baseline of
`tests/fixtures/ern/part20_market_first_counterfactual.json` has the same counts.

What the primary sources establish:

- Part 19 uses monthly data from January 1871 to July 2017, retirement dates from
  January 1871 to December 2015, and conservative return forecasts beyond July 2017.
- `HIGH` means `CAPE > 20`. Failsafe is the minimum historical withdrawal rate, and
  percentiles are empirical failure frequencies.

What they do not state: the numerical forward returns, the CAPE lag, the return/CPI
vintage, and the percentile and rounding rules. The author ran
these simulations in Matlab and does not share the code (Part 19 comment of 2024-10-13).

Known sensitivities, none of which is an attribution. They are past results that no test repeats:

| Change to the canonical baseline | R/E/U/G over 46 anchors |
|---|---|
| None | 22/5/19/0 |
| Data cutoff 2017-07 | 25/8/13/0 |
| Data cutoff 2017-07 and recovered 2017 CAPE | 27/6/13/0 |
| Data cutoff 2017-07 and the Part 3 projection | 23/4/19/0 |

With prior-month CAPE, the canonical series gives 416 HIGH cohorts of 1,739 and the
recovered 2017 vintages give 415. Replacing only the CAPE series moves Experiment C
failure rates by at most `0.28` points. Compare the vintages with:

```bash
python tools/ern/compare_part1920_cape_vintages.py [--cutoff YYYY-MM-01] [ANCHOR ...]
```

### Part 20 — More Thoughts on Equity Glidepaths

The historical Experiments A–D anchors in
[`tests/fixtures/ern_part20_e2e_audit.yaml`](../tests/fixtures/ern_part20_e2e_audit.yaml)
are transcribed from the Part 19/20 article tables at displayed precision.

The deterministic 10-year case study is automated by the Experiment E adapter
in `src/fbf/core/research/part20_experiment_e.py`, which uses annual withdrawals
and annual rebalancing. Each annual return is realized in the twelfth month of
its twelve-month block, with eleven zero-return months before it; the expense
ratio is zero for table reproduction. These are research-adapter conventions for
the published table, not a claim that ERN's general methodology uses zero fees;
the general `0.05%` reference remains distinct and applies to historical Part 20
planner simulations. The case-study balances reconcile exactly without an
expense deduction, and the year-end realization convention does not establish
the canonical historical monthly path.

The canonical published-anchor inventory uses `E.<scenario>.<strategy>.<metric>`
for two scenarios (`bear_bull`, `bull_bear`) and two strategies
(`gp_070_090_annual`, `static_080`), comprising 18 directly published scalar
values from Tables 01 and 05:

| Scenario | Strategy | Metric | Published |
|---|---|---|---:|
| Bear→Bull | glidepath | `portfolio_y2` | `$733,314` |
| Bear→Bull | static 80% | `portfolio_y2` | `$691,746` |
| Bear→Bull | glidepath | `portfolio_y10` | `$1,074,558` |
| Bear→Bull | static 80% | `portfolio_y10` | `$995,378` |
| Bull→Bear | glidepath | `portfolio_y10` | `$1,089,990` |
| Bull→Bear | static 80% | `portfolio_y10` | `$1,162,099` |
| Bear→Bull | glidepath | `total_withdrawals` | `$383,240` |
| Bear→Bull | static 80% | `total_withdrawals` | `$383,240` |
| Bull→Bear | glidepath | `total_withdrawals` | `$383,240` |
| Bull→Bear | static 80% | `total_withdrawals` | `$383,240` |
| Bear→Bull | glidepath | `withdrawal_source_stock` | `39.7%` |
| Bear→Bull | glidepath | `withdrawal_source_bond` | `60.3%` |
| Bear→Bull | static 80% | `withdrawal_source_stock` | `85.5%` |
| Bear→Bull | static 80% | `withdrawal_source_bond` | `14.5%` |
| Bull→Bear | glidepath | `withdrawal_source_stock` | `56.3%` |
| Bull→Bear | glidepath | `withdrawal_source_bond` | `43.7%` |
| Bull→Bear | static 80% | `withdrawal_source_stock` | `115.1%` |
| Bull→Bear | static 80% | `withdrawal_source_bond` | `-15.1%` |

Withdrawal-source shares are cumulative net pre-withdrawal minus post-withdrawal
stock/bond funding percentages, including rebalancing trades. They are not
allocation weights and not gross-withdrawal sale shares; negative shares are
valid and must not be clipped. Portfolio and total-withdrawal values use `$1`
quantum; shares use `0.1` percentage-point quantum. No relative tolerance is
introduced.

The fee-free case reconciles exactly: `675,500 × 0.70 + 289,500 × 1.08 =
785,510`. The author's `0.05%` reference (comment of 2019-05-22) concerns
the article's calculations in general. Table 01 shows a Year 1 stock withdrawal of
`-67,013`, which only rebalancing purchases explain. Only the net
asset-funding interpretation matches all eight share anchors (and all 18
Experiment E anchors at display precision). Published-table evidence (image
hashes, exact cells, subtotals, quotes) is in
[`part20_experiment_e_primary_source.json`](../tests/fixtures/ern/part20_experiment_e_primary_source.json).
The canonical audit accepts all 18 anchors as `REPRODUCED`. An independent annual
recurrence matches them with maximum raw residuals of `$0.4227` and `0.0364 pp`, within
the half-quanta of `$0.50` and `0.05 pp`. Only the four prescribed cases are supported by
this adapter.

### Part 42 — One More Year Syndrome

The published tables agree with an independent calculation that uses the return assumptions
of the article, the 0.05 % fee, and data to 2020-12, which is assumed. The author's own returns of
2022 differ from ours in 218 months, usually by a value corrected in the next month
([`author_returns_2022.csv`](https://github.com/Raikuro/fbf-data/blob/v1/tests/fixtures/ern/author_returns_2022.csv)). They explain most of
the differences:

| Table | Values | With our returns | With the author's |
|---|---:|---|---|
| 05, failsafe budget by decade | 90 | 28 within $5; up to 0.55 % | 63 within $5; up to 0.11 % |
| 01, failures of the 4 % rule | 100 | 74 equal, 18 over 0.1 points away | 90 equal |

The [rest](UNEXPLAINED_DIFFERENCES.md) is small, and one number removes almost all of it: a portfolio 0.39 %
higher at the end of 2020. CAPE is that of the month before the first month of
retirement, and the distance from the peak uses the real total return index.

The production studies give the budgets of the independent calculation: in the ten scenarios, the
same cohorts fail the 4 % rule, and the lowest budget of every decade is the same within one part
in 10^9 (`test_part42_published_tables.py`).

The canonical fixed-horizon timeline counts are 361 snapshots for 30Y + 12m
(13 accumulation, 349 retirement, 348 retirement transitions), 601 for 50Y +
12m (13/589/588), and 601 for 50Y + 24m (25/577/576). The relations are
`total_snapshots = horizon_years * 12 + 1`,
`accumulation_snapshots = omy_months + 1`,
`retirement_snapshots = total_snapshots - accumulation_snapshots + 1`, and
`retirement_transitions = retirement_snapshots - 1`. The handoff snapshot is
counted once in the total and is the first retirement snapshot. The 30Y cohort count is
2,099 and the 45-cell grid has 94,455 units. Fixed-real withdrawals use the
original `$2M` base, not the post-OMY portfolio, and the final-value target is 25% of
that same `$2M` for 30 years and zero for 50 years. Missing the target can only turn a success into a failure. The
`$5,000` monthly contribution is constant in real terms: each accumulation month adds
it by target weights, rebalances, and then applies the market return. Amounts are
proportional, so storing the article's dollars under another currency label changes no
result. Social Security is modeled as
a signed external cash-flow schedule: a real `$3,000` monthly inflow starting
in total simulation month 361 and continuing through the original 50-year
horizon end. In retirement-transition space the payment interval is
`[360, 600)` with no OMY, `[348, 588)` with 12-month OMY, and `[336, 576)` with
24-month OMY, preserving the absolute payment dates. A 30-year horizon has no
payment period and is rejected before planning or execution.

### Part 49 — Using Leverage in Retirement

Part 49.1 (Experiment A) reconstructs the published Table 01 analytically. The
18 annual spending cells are reproduced within the table's `0.01` percentage
point display precision. It is an analytical reproduction with hardcoded inputs, not
canonical market-data validation.

The article calls the portfolio "buy-and-hold" when nothing is withdrawn, but it is
rebalanced every month. With rebalancing, the 0.05 % fee, and the draw before a simple monthly
interest of `r / 12`, an independent calculation gives:

| Case | Published | Calculated |
|---|---:|---:|
| 1929-09, loan only at 3 %, month 238: portfolio | 1,185,000 | 1,185,205 |
| Same: loan | 1,085,000 | 1,084,953 |
| 1929-09, 3 % and 1 %: six loan ratios | | All equal |
| 1965-11, 3 % and 1 %: six loan ratios | | 0.02 to 0.06 points above; equal with the [author's returns](#part-42--one-more-year-syndrome) |
| 1965-11, 2 % and 2 %, interest of 0 and 3 %: loan ratios | 71.60 and 93.11 % | 71.62 and 93.13 % |

An interest of `(1 + r)^(1/12) - 1` does not fit: the first loan would be 1,080,200.

One published ratio is a mistake in the article: 84.45 % for 1965-11 with 2 % and 2 % at 1.5 %.
The calculation gives 81.46 %. The next chart of the article has half of that loan, and its own
ratios imply 81.44 %.

The engine gives the same values. `test_part49_canonical_bf.py` accepts a difference of $1,000 in
the balances and 0.1 points in the ratios.

With a 3 % withdrawal, a 1 % loan, and cohorts of 1925 to 1990, no run with 75 % equity fails, as
the article says. With 100 % equity, which the article does not show for this case, 14 of 2,376
fail, all with the loan above the portfolio.

### Part 49/52 Debt Recurrence

Both articles use the monthly recurrence below, in kernel execution order. Part 49
spending is 3% portfolio withdrawal plus 1% loan draw, or 4% total. Net worth is
`portfolio - loan`.

1. Accrue interest on the prior loan balance. The articles do not say when interest is
   charged, but this is the order of ERN's own calculation for Part 52. Charging it at the
   end of the month, after the draw, gives the same balance at the start of the next one.
2. Draw: Part 49 uses `initial_wealth * loan_draw_rate / 12`; Part 52 borrows
   `Borrow%` of the monthly budget while drawdown is at or below its threshold.
   The draw pays for consumption and never enters the portfolio.
3. Withdraw from the portfolio for the remainder of consumption.
4. Part 52 only: when the index is back at its high since the start of the trajectory
   and there is debt, repay `min(loan, monthly budget)`
   from the portfolio, in addition to consumption.
5. Check LTV once per monthly data point. If enforcement is on and LTV exceeds its
   limit, liquidate `(loan - limit * portfolio) / (1 - limit)` to restore the
   limit. A satisfiable liquidation terminates as `margin_call_terminal`, unless
   `ltv_is_failure` is off: then the path goes on.
6. Check failure. A withdrawal or repayment that the portfolio cannot pay terminates as
   `depleted`, and so does a zero portfolio with a loan. Zero without a loan is not a failure:
   Part 1 asks for a final value of zero. If enforcement is on and the
   loan exceeds the portfolio, step 5 has sold everything, so the path also ends as
   `depleted`. If enforcement is off, a path whose LTV exceeds the limit is calculated to the
   end, but it is a failure (`ltv_exceeded`) at the first such month, unless `ltv_is_failure` is off. The limit is 100 %
   unless the study sets another: see
   [D023](DECISIONS.md#maximum-ltv-and-debt-failure).
7. Apply market growth, minus one twelfth of the annual fee.

A failure in period `m` is dated in month `m + 1`. Each row of the timeline has the portfolio
and the loan of step 1, before the flows, as the author publishes them, and the flows of the
period before it.

The last month is valuation only: accrue interest, but do not draw, withdraw,
or repay. The implementation is
`src/fbf/core/execution/strategies/numba_kernel.py`.
`tests/unit/execution/debt_recurrence_reference.py` checks its arithmetic, but follows the
same order, so it is not evidence that the order is right. For Part 52 the evidence is the
[author's monthly balances](#part-52-optimized-values).

### Part 52 — Timing Leverage in Retirement

The engine runs every loan rule of the article: no timing, a trigger on the fall of the index with
or without repayment, and a test of whether the portfolio is on track. With the rates and shares
of the author's 18 scenarios, `test_part52_replication.py` gives his final portfolio, final loan,
lowest net worth, and largest loan to portfolio. The balances of 1929-09 differ by less than
$0.08. Those of 1965-11 differ by up to $3,330 because of the
[equity returns](#part-52-optimized-values).

The test runs each scenario for all 1,739 cohorts and records how many survive. That is not an
acceptance criterion: the article optimizes one cohort at a time, and says nothing of the others.
Of the 1,739 cohorts, 1,506 end within the market data and 1,453 within the author's federal funds
rates; the others depend on projections.

**On-track rule:** the portfolio is on track if a projection to the end of the 30 years leaves more
than 25 % of the initial wealth. The projection grows the portfolio at a real 4 % and the loan at a
real 1 %, and pays every withdrawal from the portfolio. If it is on track, it pays the withdrawals
and repays the loan; if not, it borrows.

**Real 1.5 % loan:** the author compounds it, with a monthly rate of `1.015^(1/12) - 1`. The engine
divides the annual rate by 12, as in every other loan, so the equal annual rate is 1.4898 %.

### Part 52 Optimized Values

The article maximizes the withdrawal rate over the rate and the share of the budget that is
borrowed. The conditions are a net worth of at least $1,000 in every month, a final net worth
of at least $250,000, and a loan of at most 50 % of the portfolio.
[`optimize_part52`](DECISIONS.md#d044-part-52-optimizer-of-one-cohort) solves the same problem.
The author's results are in
[`part52_author_scenarios.json`](https://github.com/Raikuro/fbf-data/blob/v1/tests/fixtures/ern/part52_author_scenarios.json).

| Scenario | 1965-11, author | 1965-11, ours | 1929-09, author | 1929-09, ours |
|---|---:|---:|---:|---:|
| No timing | 3.7763 % / 10.76 % | 3.7755 % / 10.77 % | 4.3941 % / 31.86 % | 4.3941 % / 31.86 % |
| 20 % trigger | 3.9083 % / 41.08 % | 3.9078 % / 41.07 % | 4.6274 % / 44.23 % | 4.6274 % / 44.23 % |
| 25 % trigger | 3.9172 % / 51.29 % | 3.9167 % / 51.28 % | 4.6612 % / 50.45 % | 4.6612 % / 50.45 % |
| 30 % trigger | 3.9423 % / 75.73 % | 3.9418 % / 75.72 % | 4.7967 % / 68.41 % | 4.7967 % / 68.41 % |
| 35 % trigger | 3.7263 % / 100.00 % | 3.7254 % / 100.00 % | 4.9273 % / 86.49 % | 4.9273 % / 86.49 % |
| 20 % trigger without repayment | 3.8449 % / 26.48 % | 3.8439 % / 26.48 % | 4.5311 % / 35.22 % | 4.5311 % / 35.22 % |
| On track | 3.7926 % / 16.26 % | 3.8294 % / 40.51 % | 4.5215 % / 100.00 % | 4.5549 % / 67.79 % |
| 25 % trigger, spread 1.25 % | 3.8670 % / 49.89 % | 3.8665 % / 49.88 % | - | - |
| 25 % trigger, spread 2.75 % | 3.7512 % / 45.21 % | 3.7489 % / 44.85 % | - | - |

Each cell is the rate and the share. The spread is 0.5 % unless the row says otherwise. All rates
equal the article's two decimals, except the two on track.

- **Explained difference:** the equity returns. The author's data for Part 52 has other values
  in some months from 1968-08 on, usually corrected in the next month; its bonds and inflation
  are ours. With the author's returns, production gives the author's rates and shares, and there is
  no difference for 1929-09.
- **Monthly order:** production gives the author's balances for every month of the 20 % trigger of
  1965-11, and of both cohorts with a 4 % rate and a 25 % share. This is evidence, independent of
  our code, of the order of interest, borrowing, withdrawal, and repayment.
- **On track:** the author's pairs are valid, and production gives his balances, but there are
  better ones. With this rule the largest rate jumps as the share changes, and his solver stopped
  at a local maximum. The published values, 3.79 and 4.52 %, are therefore not the optimum.

### Part 63 — Worst Drawdowns

No study reproduces [Part 63](https://earlyretirementnow.com/2025/11/12/momentum-trend-following-swr-series-part-63/).
Its table "Simulated return stats: 1871 to 2025" only checks the data and the drawdown calculation, with
data to 2025-06 and monthly rebalancing. The bonds of the article lose 0.15 % a year, which it does not state:

| Portfolio | Value | Article | Our bonds | Ours minus 0.15 % a year |
|---|---|---:|---:|---:|
| Bonds | Annual return, nominal and real | 4.31 and 2.14 % | 4.46 and 2.29 % | 4.31 and 2.13 % |
| Bonds | Worst drawdown, nominal and real | -26.45 and -60.66 % | -26.09 and -58.21 % | -26.45 and -60.67 % |
| 75/25 | Annual return, nominal and real | 8.22 and 5.96 % | 8.25 and 6.00 % | 8.21 and 5.96 % |
| 75/25 | Worst drawdown, nominal | -72.32 % | -72.27 % | -72.30 % |
| 75/25 | Worst drawdown, real | **-61.72 %** | -64.99 % | -65.02 % |
| Equity | Worst drawdown, nominal and real | -83.67 and -79.37 % | -83.66 and -79.35 % | The same |

The real -61.72 % of 75/25 is a mistake in the article: it is the value of the next column, the 70/20/10
portfolio with gold. From 1929-08 to 1932-05 prices fell, and a real balance is 1.2628 times the nominal
one. The nominal drawdowns of the article therefore give -65.05 % for 75/25 and -61.71 % for 70/20/10.

---

## 3. Acceptance Categories

Keep these categories distinct:

1. **Published anchor** — a value stated by the article.
   Independent acceptance criterion.
2. **Structural invariant** — grid dimensions, cohort counts, classification
   populations, determinism, or provenance. Not a numerical replication claim.
3. **Canonical regression result** — a pinned fixture generated from a defined
   methodology (for example `swr_grid_oracle.csv`). It protects against
   unintended change; it is not an independent oracle.

Do not present a regression fixture as a published anchor. Do not update
expected values automatically when implementation or canonical inputs change.

---

## 4. Article Experiments

Every experiment of the eight articles, read on 2026-12-28 with their images. The published
tables are in
[`article_published_tables.json`](../tests/fixtures/ern/article_published_tables.json).
Values read from a chart without printed numbers are approximate and marked `≈`.

- **Run** is the study or research path that calculates the experiment. **Test** is the one
  that compares it with published values. Two tests cover most of the tables together:
  - **C**, `test_article_classification.py`, compares every value and statement with
    [`compare_published_tables.py`](../tools/ern/compare_published_tables.py), which does not use
    the engine.
  - **E**, `test_article_rates.py`, checks that the engine gives the same largest withdrawal rate
    in every cohort, within one part in 10^9.
- All use real monthly returns, a 0.05 % annual fee, and cohorts from 1871-02 to 2015-12,
  unless the row says otherwise.

### Classification of the published values

A value is **reproduced** if ours is at most 0.01 points or $0.01 away before rounding, or half
of the last digit in a table that shows fewer digits. It is **explained** if the probable data of the
author reproduces it: his [returns of 2022](#part-42--one-more-year-syndrome) for Part 42, Part 49,
and the updated table of Part 2, and the
[CAPE of 2017](#parts-19-and-20-with-article-data) for Parts 19 and 20. The updated table
of Part 2 needs fitted returns too: 4 and 1.5 %, then 7 and 2.25 %. The others are
[unexplained](UNEXPLAINED_DIFFERENCES.md).

| Table | Values | Reproduced | Explained | Unexplained | Largest unexplained |
|---|---:|---:|---:|---:|---:|
| Part 1, table 01 | 180 | 162 | 0 | 18 | 0.77 points |
| Part 2, table 01 | 450 | 425 | 0 | 25 | 0.81 points |
| Part 2, updated table | 200 | 85 | 100 | 15 | 0.23 points |
| Part 19, table 01 | 330 | 318 | 1 | 11 | 0.03 points |
| Part 19, table 02 | 24 | 16 | 4 | 4 | 0.02 points |
| Part 20, table 02 | 410 | 399 | 4 | 7 | 0.03 points |
| Part 20, table 03 | 410 | 374 | 19 | 17 | 0.02 points |
| Part 20, table 04 | 430 | 277 | 47 | 106 | 1.0 points |
| Part 20, table 06 | 492 | 457 | 1 | 34 | 0.06 points |
| Part 42, table 05 | 90 | 6 | 44 | 40 | $88 |
| Part 42, table 01 | 100 | 74 | 16 | 10 | 0.23 points |
| Part 49, chart 01 | 12 | 11 | 1 | 0 | - |
| Part 49, loan ratios | 15 | 6 | 9 | 0 | - |
| **Total** | 3,143 | 2,610 | 246 | 287 | |

The values of Part 20, tables 01 and 05, and of Part 52 have their own tests, listed below.

### Data cutoff and future returns

| Part | Cutoff | Real future returns: equity; bonds (first 10 years, then after) |
|---|---|---|
| 1 | 2016-09, stated | 6.6 %; 0 %, then 2.6 %, stated |
| 2 | Not stated; checked with those of Part 1. Updated table: 2023-05, stated | Not stated; checked with those of Part 1. Updated table: not stated |
| 3 | Not stated; its CAPE is of 2016-09 | Not stated; those of Part 1 reproduce its anchors |
| 19, 20 | 2017-07, stated in Part 19 | "Conservative", without numbers; 3.75 %, then 6.6 %, and 1.5 %, then 2.6 % are [assumed](#parts-19-and-20-with-article-data) |
| 42 | Not stated; published on 2021-01-13, so 2020-12 is assumed | 3.5 %, then 5 %; 0 %, then 1.5 %, shown in its input screen |
| 49 | Not stated; no effect: the last path ends in 2020-12 | Not needed |
| 52 | Not stated; no effect: paths end in 1959 and 1995 | Not needed |

### Studies with the data of each article

Each one is the study with current data plus the cutoff and future returns of the article. Later
revisions of the older data remain, so none restores the original data.

| Part | Study | Assumed |
|---|---|---|
| 1 | `ern_grid_2016.yaml` | Nothing |
| 2 | `ern_part2_2016.yaml` | Cutoff and future returns, those of Part 1 |
| 3 | [`part3_2016.yaml`](#2016-historical-replication-configuration) | The same |
| 19, 20 | `ern_part19_2017.yaml`, `ern_part20_2017.yaml` | [Future returns](#parts-19-and-20-with-article-data); only those of bonds in the first ten years are fitted |
| 42 | `ern_part42_2020.yaml` | Cutoff, 2020-12 |
| 49, 52 | None | The cutoff has no effect on the cohorts of the article |

This is how many published values agree with each set of data, in the calculation that does not use
the engine. The change from the first column to the second is the effect of the data; what is left
in the second has another cause:

| Table | Values | Current data | Data of the article |
|---|---:|---:|---:|
| Part 1, table 01 | 180 | 94 equal, 42 over one point away | 162 equal, the rest one point away |
| Part 2, table 01 | 450 | 175 equal, 111 over one point away | 425 equal, the rest one point away |
| Part 19, table 01 | 330 | 121 equal | 252 equal |
| Part 20, tables 02, 03, 04, and 06 | 1,742 | 1,010 equal | 1,272 equal |
| Part 42, budgets | 90 | Differences up to 3.67 % | Up to 0.55 % |
| Part 42, failures | 100 | 70 equal, 24 over 0.1 points away | 74 equal, 18 over 0.1 points away |

For Part 3, see the [decomposition](#controlled-decomposition-of-the-canonical-2026-c-divergence).

Effect of the assumed cutoffs: in Part 2, one month earlier gives 412 equal values, and one month
later 352. In Part 3, any cutoff from 2016-07 to 2016-11 gives the same percentages, except 0.06
points in one. In Part 42, 2020-10, 2020-11, and 2021-01 fit worse.

`ern_success_grid_2016.yaml` holds all the cells of the studies of Parts 1, 2, and 3 with these data
([D047](DECISIONS.md#d047-one-success-grid-for-parts-1-2-and-3)). `test_success_grid.py` runs it once,
checks the published values of the three articles, and compares it with the separate studies.
`test_article_data_published_tables.py` runs the study of Part 20, and
`test_part42_published_tables.py` that of Part 42.

### Part 1

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 1.1 Success table | 5 equity shares, 9 rates from 3 to 5 %, 30 to 60 years, target 0 | 180 values | `ern_grid.yaml`, `ern_grid_2016.yaml`, `ern_success_grid_2016.yaml` | `test_success_grid.py`, within one point; C, E |
| 1.2 Rate of each cohort (two charts) | 80/20, 30 and 60 years, target 0 | ≈; the 60-year rate is on average over 1 point lower, and about 0.5 when rates are low | `part20_planner.py` | C, E |

### Part 2

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 2.1 Constant return | 4 % real return, 30 and 60 years, targets 0, 50, and 100 % | 5.66, 4.79, 4.33, 4.12, 3.92 %; at 4.79 % the money lasts 520 months | Synthetic dataset | `test_part2_warmup.py` |
| 2.2 Success table | As 1.1, 30 and 60 years, targets 0 to 100 % in steps of 25 | 450 values | `ern_part2.yaml`, `ern_part2_2016.yaml`, `ern_success_grid_2016.yaml` | `test_success_grid.py`, within one point; C, E |
| 2.3 Success by equity share (two charts) | 3.5 and 4 %, 21 shares, 30 and 60 years, targets 0 and 100 % | ≈; the values at 5 shares are in 2.2 | `part20_planner.py` | C, E |
| 2.4 Depletion against preservation (two charts) | 80/20, rate of each cohort, targets 0 and 100 %, 30 and 60 years | Median distance: about 1.25 points in 30 years and 0.19 in 60 | `part20_planner.py` | C, E |
| 2.5 Updated table | As 1.1, data to 2023-05 | 20 failsafe rates and 180 success rates | `part20_planner.py` | C, E. All failsafe rates are reproduced |

### Part 3

All use 21 equity shares, 30 and 60 years, and four CAPE groups. The curves are charts (≈).

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 3.1 (A) | 4 %, target 0 | 89 and 72 % at 100 % equity and CAPE 20 to 30 | `part3_2016.yaml`, `ern_success_grid_2016.yaml` | `test_part3_canonical_ern_replication.py`, `test_success_grid.py`; C, E |
| 3.2 (B) | 4 %, target 50 % | 71 %, 60 years | Same | Same |
| 3.3 (C) | 3.5 %, target 50 % | 96 % for all; 88 % for CAPE 20 to 30; 100 % below 20 | Same | Same. "100 %" is 99.6 to 99.9 %: one or two cohorts of 1,323 fail |
| 3.4 (D) | 3.25 %, target 50 % | 97 %; close to 100 % with 80 to 90 % equity | Same | Same |

### Part 19

All use 60 years. Strategies: static shares and 24 glidepaths.

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 19.1 Failure rates (two charts) | 3.5 %, 27 strategies, 3 targets, all cohorts and CAPE > 20 | ≈; target 0 with CAPE > 20 is exact in 20.4 | `ern_part19.yaml` | C, E; `test_part19_canonical_ern_replication.py`, all cells with current data |
| 19.2 Rate percentiles (table 01) | 9 static shares and 24 glidepaths, target 0, all cohorts and CAPE > 20 | 330 values | `part19_pipeline.py` | C, E; `test_part19_experiment_b_e2e.py`, all values with current data |
| 19.3 Sample active paths (chart) | 60 to 100 %, 0.4 %, January cohorts of 1965 to 1980 | ≈ | `part20_planner.py` | No published numbers to compare. E checks the rates of these paths |
| 19.4 Market peaks and bottoms (table 02) | 4 strategies, 6 dates | 24 values | `part20_planner.py` | C, E |

### Part 20

Same data as Part 19. 9 static shares and 32 glidepaths.

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 20.1 Ten-year case (tables 01 and 05) | Annual, two orders of returns, no fee | 18 chosen values | `part20_experiment_e.py` | `test_part20_e2e_audit.py`, all equal |
| 20.2 Rate percentiles, 60 years (table 02) | CAPE above and below 20, target 0 | 410 values | `part20_pipeline.py` | C, E; `test_part20_e2e_audit.py`, 10 values with current data |
| 20.3 Rate percentiles, 30 years (table 03) | Same | 410 values | Same | Same, 11 values |
| 20.4 Failure rates (table 04) | 3 to 4 %, 30 and 60 years, CAPE > 20, 11 static shares | 430 values | Same, and `ern_part20_2017.yaml` | Same, 42 values; `test_article_data_published_tables.py`, the study |
| 20.5 Final targets (table 06) | 60 years, CAPE > 20, targets 0, 50, and 100 % | 492 values | Same | Same, 6 values |

### Part 42

$2,000,000, 75/25, cohorts of the 1920s to the 2000s. Ten scenarios: 30 years with a 25 %
target, 50 years, and 50 years with a pension of $3,000 a month from year 31. Each one without
delay, with one more year, and with $5,000 a month in that year; the last also with two years.

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 42.1 Failsafe budget by decade (tables 02 to 05) | Ten scenarios, 9 decades | 90 values | `run_failsafe_search` | C; `test_part42_published_tables.py` |
| 42.2 Failures of the 4 % rule (table 01) | Ten scenarios, 10 groups by date, CAPE, and distance from the peak | 100 values | `run_fixed_swr`; it does not group cohorts | Same |
| 42.3 Months of delay that make 4 % safe | 50 years with pension and contributions | 18 months | Part 42 planner | `test_part42_published_tables.py`: $79,842 with 17 months and $80,297 with 18 |

`ern_part42.yaml` is a grid of our own, with rates and shares that the article does not use.

### Part 49

$1,000,000 for 30 years. Loans at a real 0, 1.5, and 3 %. The portfolio is
[rebalanced every month](#part-49--using-leverage-in-retirement).

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 49.1 Loan size (table 01) | 6 loans, 3 interest rates | 18 values | `part49_preliminary.py` | `test_part49_preliminary.py` |
| 49.2 Growth without withdrawals (chart 01) | 75/25 and 100/0, cohorts of 1925 to 1990 | Multiples 2.63, 6.07, 13.25 and 3.23, 8.00, 26.42 | Study without withdrawals | C; `test_part49_canonical_bf.py` |
| 49.3 Loan only, 1965-11 (chart 02) | 4 % loan, 75/25 and 100/0, 1.5 and 3 % | The loan passes the portfolio in months 180 to 200 | `test_part49_canonical_bf.py` | Same file |
| 49.4 Loan only, 1929-09 (chart 03) | Same | Month 238: 1,185,000 and 1,085,000; 100/0 fails after 12 years | Same | Same: 1,185,205 and 1,084,953, and month 149 |
| 49.5 2 % and 2 % loan, 1965-11 (chart 04) | 75/25 | 3 ratios | Same | C; same file. One value is a [mistake of the article](#part-49--using-leverage-in-retirement) |
| 49.6 3 % and 1 % loan, 1965-11 (chart 05) | 75/25 | 6 ratios | Same | C; same file |
| 49.7 3 % and 1 % loan, 1929-09 (chart 06) | 75/25 | 6 ratios | Same | C; same file |
| 49.8 "Never failed" | 3 % and 1 % loan, all cohorts | No failures | Same, and `ern_part49.yaml` | Same |

### Part 52

$1,000,000, 75/25, 30 years, target 25 %, loan at the federal funds rate plus a spread, loan
limit 50 %. The author's own results for each scenario, with more decimals than the article, are in
[`part52_author_scenarios.json`](https://github.com/Raikuro/fbf-data/blob/v1/tests/fixtures/ern/part52_author_scenarios.json).

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 52.1 Loan spreads (charts 01 and 02) | 3 % and 1 % loan, 1965-11 and 1929-09, spreads of 0.5, 1.25, and 2.75 %, and a real 1.5 % | ≈ | Part 52 kernel | `test_part52_author_trajectory.py`, every month of the balances behind the charts |
| 52.2 1965-11, eight scenarios (table 01, charts 03 to 06) | No timing, three triggers, repayment, and a test of whether the portfolio is on track | Rates from 3.73 to 3.94 %, borrowed share, balances, months | `optimize_part52` | `test_part52_optimizer.py`, rates and shares; `test_part52_replication.py`, balances |
| 52.3 1965-11, loan cost | 25 % trigger, spreads of 1.25 and 2.75 % | 3.87 and 3.75 % | `optimize_part52` | `test_part52_optimizer.py` |
| 52.4 1929-09, eight scenarios (table 02) | As 52.2 | Rates from 4.39 to 4.93 % | `optimize_part52` | Same as 52.2 |

### Left out

| Content | Reason |
|---|---|
| Part 3, CAPE against the return of the next ten years | Describes the market data; it has no withdrawals |
| Part 20, returns of neighboring 15-year periods | Same |
| Part 19, charts of the passive glidepaths and of other authors | They are inputs or belong to others |
| Parts 1, 2, and 20, charts of a table already listed | Same values |

### One month of difference in the cohorts

The start date of a run is the month of the **first withdrawal**, taken at that month's close,
so it is one month before the label of the article ([Cohort window](#cohort-window)). The
November 1965 cohort is the run that starts in 1965-10, and September 1929 is 1929-08. The
month matters: in 49.4 the portfolio is 1,185,205 with the right one and 1,303,934 with the next.
