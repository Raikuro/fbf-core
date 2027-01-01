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

The start date of a run is the month of the first withdrawal, one month before the label of
the article: the November 1965 cohort starts in 1965-10, and September 1929 is 1929-08. The
month matters: in [experiment 49.4](#part-49) the portfolio is 1,185,205 with the right one
and 1,303,934 with the next.

### Ordering and fees

The calendar order is `withdrawal → market return → rebalance`, the order that the
articles publish:

- [Part 1](https://earlyretirementnow.com/2016/12/07/the-ultimate-guide-to-safe-withdrawal-rates-part-1-intro/)
  takes the initial withdrawal at the previous month's close, grows the remainder
  through the current month, then withdraws the next installment and rebalances at
  month end.
- [Part 8](https://earlyretirementnow.com/2017/02/01/the-ultimate-guide-to-safe-withdrawal-rates-part-8-technical-appendix/):
  the final month's withdrawal earns the final month's return, because it is taken at
  the beginning of the month and the final value is marked at the end.
- [Part 39](https://earlyretirementnow.com/2020/08/05/rebalance-swr-series-part-39/):
  the first withdrawal is on the prior month-end (August 31 for a September 1
  retirement), with monthly rebalancing throughout the series, Parts 19 and 20
  included. Its description of withdrawing and rebalancing after a month's returns is
  the next month-end installment of Part 1.

FBF's `withdrawal → rebalance → market return` recurrence applies the same
target-weight return after the withdrawal, so both have the same cash-flow timing.
The market-first alternative pairs the withdrawal with the preceding return,
contrary to Parts 8 and 39, and is rejected.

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
forward assumptions. Monthly forward rates use
`(1 + annual_rate) ** (1/12) - 1`:

| Asset | Months 1-120 | Month 121 onward |
|---|---:|---:|
| Equity | 4.0% | 5.5% |
| Bonds | 2.5% | 2.25% |

FFR observations beyond the effective historical cutoff are controlled by
`dataset.projection.ffr.policy` in study YAML (or `ProjectionConfig.ffr` in the
Core API): `last_observed_at_cutoff` (default), `constant_rate`, or `fail`.

### Active-glidepath ATH

ERN's active glidepath increases equity only when the S&P 500 is below its
all-time high. In the glidepaths of Parts 19 and 20, the index is the nominal S&P 500
total return index with month-end values, and the peak is the highest value since the
start of the retirement, so the first month never advances. The nominal level is the
real level of `spx_tr_real.csv` multiplied by the CPI.

Part 52 uses the CPI-adjusted real index, with its peak since the start of the
trajectory ([decision](DECISIONS.md#part-52-index-level-drawdown-and-repayment-triggers)).
The `running_ath` of each snapshot is the peak of the real index since the base snapshot
of 1871-01; neither rule reads it.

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
  (2023-06-16), section "Why 5.5% isn't the new 4%…", states: "I use the S&P500 (and
  predecessors) total return index… I adjust the equity index with CPI inflation to
  determine the real drawdowns". It also uses month-end values.

The published tables of Parts 19 and 20 contradict the comment of 2025: active glidepaths fit
much better with the nominal index and its peak since the retirement
([evidence](#parts-19-and-20-with-article-data)).
So does the chart of active glidepaths of Part 19: the mean distance to its 16 curves is
about 1.5 pixels, against over 40 with the real index and the same peak, and over 60 with
its peak since 1871.

The sources do not explicitly specify projected-period ATH handling. FBF continues the same
conventions through projected periods, using projected real returns and the CPI projection,
which is constant by default. The nominal `spx_tr.csv` series is auxiliary: only
`compare_published_tables.py` uses it, to check the rule without the engine.

### CAPE conditioning

The results by the state of the market use the first snapshot of each run, which is the
month before the first month of retirement: its CAPE, and the fall of the real index from
its peak since 1871 (`cohort_start_states`). A study with one more year of work uses the
start of the work, as Part 42 does. A run that starts in the projection has no CAPE.

Four-level regimes: `BELOW_15` (<15), `MODERATE` (15-<20), `HIGH` (20-<30), and
`EXTREME` (>=30), as in the chart legends of Part 3. It classifies cohorts by CAPE at the
start of retirement but does not document a lag. Production uses the previous month's
Shiller CAPE (`CAPE_{t-1}`): it follows the author's own calculations, not the
text of an article. The binary Part 19/20 population also uses `CAPE at t-1 > 20`,
falling back to the first cohort's own CAPE when no prior observation exists.
A cohort without a prior-month observation is excluded from the four-regime
statistics; the canonical universe has none. The fields of the manifest are
described in [`cohort_manifest.py`](../tests/support/ern/cohort_manifest.py).
The CAPE series is not the vintage of 2016: see
[Historical CAPE provenance](#historical-cape-provenance-and-2016-vintage).

### Part 52 FFR treatment

The Part 52 loan rate is FFR plus a fixed spread, divided by 12, deflated by
`CPI_{t-1}/CPI_t`, with a one-month FFR lag and interest applied before the
current draw or repayment. The sources and limits of the series are in
[`DATASETS.md`](../DATASETS.md#ffr-frozen-exception). Its FRED extension is the same
H.15 effective-rate measure and is admissible only in the historical diagnostic.
Forward-filled months are never part of historical acceptance.

---

## 2. Published Acceptance Anchors

Anchors are values stated by the published ERN articles. They are independent
of the current implementation and must not be re-baselined when data or code
changes. Differences are findings to classify, not permission to update the
anchor.

### Part 1 SWR grid

The conformance matrix
`tests/fixtures/ern/swr_grid_oracle.csv` is generated by
[`tools/ern/swr_grid_oracle.py`](../tools/ern/swr_grid_oracle.py) from the canonical
returns and projection rules, without the engine. The production full grid must match it
exactly for its declared cells. A matrix that uses `T+1` terms and a multiplicative fee is
not a validation target.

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
result (`99.02%`, `1722/1739` with the 2016 configuration) is a diagnostic only and must not
be compared with 97%.

#### 2016 historical replication configuration

`examples/studies/ern_part3_2016.yaml` is a separate, non-canonical
study with the December 2016 article's Part 3 assumptions and the
[data of that date](../DATASETS.md#data-of-the-articles). It retains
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
| A/30Y/CAPE20-30 | `89.39%` (`320/358`) | 89% |
| A/60Y/CAPE20-30 | `72.07%` (`258/358`) | 72% |
| B/60Y/CAPE20-30 | `71.23%` (`255/358`) | 71% |
| C/60Y/overall | `96.26%` (`1674/1739`) | 96% |
| C/60Y/CAPE20-30 | `88.55%` (`317/358`) | 88% |
| D/60Y/CAPE20-30 | `97.21%` (`348/358`) | 97% |

Under prior-month CAPE, the 20-30 denominator is `358` and `BELOW_15` has `803` cohorts.
Published values are rounded, so this agreement does not imply that the counts of the
article are reproduced, or that the original GNU Octave engine is. The calculation of
[`compare_published_tables.py`](../tools/ern/compare_published_tables.py), which does not
use the engine, uses the author's formulas, and `test_article_rates.py` checks that the
engine gives the same rate in every cohort.

The canonical 2026 configuration is a separate study and is not expected to reproduce the
2016 anchors: its E2E tests assert canonical regression snapshots, and its published-value
comparisons are diagnostic only.

#### Primary-source methodology evidence

[Part 1](REFERENCES.md) documents monthly inflation-adjusted total returns from January 1871
through September 2016, and [Part 3](REFERENCES.md) identifies Shiller CAPE as the valuation
measure and defines the four CAPE buckets. The cash-flow timing is in
[Ordering and fees](#ordering-and-fees).

| Convention | Published evidence | Verification |
|---|---|---|
| Withdrawal at the previous month's close, before the cohort-month return | Part 1; Part 8 beginning-of-month formula | Planner starts at `W-1`; kernel withdraws before growth |
| Monthly target-weight rebalancing | Part 1 end-of-month rebalancing; Part 8 monthly return formulas | Constant-weight growth factor |
| Annual fee drag | Part 1 specifies `0.05%` | Articles do not state monthly placement; production subtracts `0.0005/12` from the blended return, as the author's own calculations do |
| CAPE buckets `<15`, `15-20`, `20-30`, `>=30` | Part 3, chart legends | Production uses the [prior month's CAPE](#cape-conditioning); Part 3 does not state the lag |
| Terminal wealth target | Parts 1, 3, and 8 | Success requires terminal wealth at least the target fraction of initial wealth; production applies the target at the end of the final month |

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

#### Cohort date range and count reconciliation

Part 1 describes "1,739 possible retirement start dates between February 1,
1871, and December 1, 2016." February 1871 through December 2015 is exactly `1,739`
months; through December 2016 there are `1,751`. The article's "1871-2015" chart
heading, Part 8's "1,700+ retirement cohorts (starting between 1871 and 2015)",
and the author's own calculations, which run from `1871-02` to `2015-12`, support the
December 2015 endpoint. The September 2016 data end is return coverage, not the
cohort-start endpoint. The "December 2016" wording is treated as a typographical error.

#### Historical CAPE provenance and 2016 vintage

Part 3 links Shiller's `ie_data.xls` and reports a September 2016 CAPE just under 27,
but gives no download date, file version, or vintage. A Wayback snapshot captured at
`20161202223950` reports `26.770...` for that month. It is contemporaneous, but not
proven identical to the data the author used.

The canonical series is not that vintage: every one of the `1,632` overlapping
months from 1881 through 2016 differs (mean absolute difference `0.241`, maximum
`3.973`). The canonical series also has values for `1871-1880`, which the archive marks as `NA`.
Their derivation is not documented.
These values are a comparison with the snapshot, which is not in the repository.

The effect on the published anchors is small. Replacing only the CAPE series in
`ern_part3_2016.yaml` changes no success or failure and no final wealth. It changes `38`
cohort regime classifications, which moves these anchors. It was measured with the current returns, before the study
had those of its date:

| Anchor | Current vintage | Archived vintage | Δ pp |
|---|---|---|---:|
| A/30Y/CAPE20-30 | `321/358` (89.66%) | `320/358` (89.39%) | -0.28 |
| C/60Y/CAPE20-30 | `318/358` (88.83%) | `317/358` (88.55%) | -0.28 |
| D/60Y/CAPE20-30 | `348/358` (97.21%) | `347/358` (96.93%) | -0.28 |

The other three do not change, and all six stay within tolerance. The exact 2016
Shiller vintage, the origin of the 1871-1880 values, and equivalence to the unavailable
GNU Octave source cannot be established. The current CAPE series remains canonical.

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

### Parts 19 and 20 with article data

All 2,096 published values of tables 01 and 02 of Part 19 and 02, 03, 04, and 06 of Part 20,
against a calculation that does not use the engine. One unit is the last digit shown:

| Data | Strategies | Values | Equal | One unit away | Further |
|---|---|---:|---:|---:|---:|
| Current data and future returns | Fixed | 506 | 226 | 69 | 211 |
| | Passive | 960 | 571 | 202 | 187 |
| | Active | 630 | 335 | 105 | 190 |
| Current data to 2017-07 | Fixed | 506 | 353 | 102 | 51 |
| | Passive | 960 | 714 | 199 | 47 |
| | Active | 630 | 458 | 120 | 52 |
| [Data of the article](#data-of-each-article) | Fixed | 506 | 404 | 82 | 20 |
| | Passive | 960 | 794 | 133 | 33 |
| | Active | 630 | 511 | 80 | 39 |
| The same, real peak since 1871 | Active | 630 | 209 | 151 | 270 |

- **Fixed and passive:** the data of the article removes 87 % of the differences of more
  than one unit. The rest are small: under 0.04 points in a withdrawal rate and 1 point in a
  failure rate.
- **Active:** they agree almost as well as the passive ones, but only with the nominal peak since the
  retirement: see [Active-glidepath ATH](#active-glidepath-ath).
- **Part 19, table 02:** each date is the last day of the first month of retirement. The row "60 to
  100 %, 0.4 %, active" fits a slope of 0.3 % within 0.02 points.

**Percentiles:** the articles do not state the rule. This calculation uses that of `prctile` in Matlab, the
program of the author: it interpolates between the cohorts, and the one in position `i` of `n` is the
percentile `(i - 0.5) / n`. With the data of the article, the CAPE of 2017, and the slope of 0.3 % in that row,
142 values are not reproduced, against 212 with the largest rate that fails in at most that share of the
cohorts, and 148 to 400 with the other rules of NumPy. In the 1 % columns they fall from 78 to 7. The studies of the engine use the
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

| Future returns, with the data of the article | Values reproduced, of 2,096 |
|---|---:|
| Those of the studies | 1,913 |
| Default ones of the project | 1,738 |
| Part 1 | 1,520 |
| Part 42 | 1,322 |

**CAPE of 2017:** the published failure rates are multiples of 1/415, the number of cohorts above 20
with the CAPE that was public then; the current one gives 416. The studies use the current one, and
only the [classification](#classification-of-the-published-values) uses that of 2017. Replacing only the
CAPE series moves the failure rates of Experiment C by at most 0.28 points:

```bash
python tools/ern/compare_part1920_cape_vintages.py [--cutoff YYYY-MM-01] [ANCHOR ...]
```

### Part 19/20 residual differences

The [classification](#classification-of-the-published-values) of all the published values of both
articles is the current answer.

- Part 19 uses monthly data from January 1871 to July 2017, retirement dates from
  January 1871 to December 2015, and conservative return forecasts beyond July 2017.
- `HIGH` means `CAPE > 20`. Failsafe is the minimum historical withdrawal rate, and
  percentiles are empirical failure frequencies.
- The articles do not state the numerical forward returns, the CAPE lag, the return and CPI
  vintage, or the percentile and rounding rules. The author ran these simulations in Matlab
  and does not share the code (Part 19 comment of 2024-10-13).

**Rejected: the market-first order.** It reverses the sourced
[order](#ordering-and-fees). Over 46 anchors of Experiments A to D, it improves 4
classifications, worsens 14, and raises the aggregate absolute error from `36.52` to `42.42`.
With current data the sourced order gives `22 REPRODUCED / 5 EXPLAINED / 19 UNEXPLAINED /
0 CAPABILITY GAP`
([evidence](../tests/fixtures/ern/part20_market_first_counterfactual.json)).

### Part 20 — More Thoughts on Equity Glidepaths

The historical Experiments A–D anchors in
[`tests/fixtures/ern_part20_e2e_audit.yaml`](../tests/fixtures/ern_part20_e2e_audit.yaml)
are transcribed from the Part 19/20 article tables at displayed precision.

The deterministic 10-year case study is automated by the Experiment E adapter
in `tests/support/ern/part20_experiment_e.py`, which uses annual withdrawals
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

| Metric | Bear→Bull glidepath | Bear→Bull static 80% | Bull→Bear glidepath | Bull→Bear static 80% |
|---|---:|---:|---:|---:|
| `portfolio_y2` | `$733,314` | `$691,746` | - | - |
| `portfolio_y10` | `$1,074,558` | `$995,378` | `$1,089,990` | `$1,162,099` |
| `total_withdrawals` | `$383,240` | `$383,240` | `$383,240` | `$383,240` |
| `withdrawal_source_stock` | `39.7%` | `85.5%` | `56.3%` | `115.1%` |
| `withdrawal_source_bond` | `60.3%` | `14.5%` | `43.7%` | `-15.1%` |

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
of the article, the 0.05 % fee, and data to 2020-12, which is assumed. The
[data that the author had](#data-of-each-article) explains most of the differences:

| Table | Values | Current data to 2020-12 | Author's returns of 2022 | Data of the article |
|---|---:|---|---|---|
| 05, failsafe budget by decade | 90 | 28 within $5; up to 0.55 % | 63 within $5; up to 0.11 % | 63 within $5; up to 0.03 % ($22) |
| 01, failures of the 4 % rule | 100 | 74 equal, 18 over 0.1 points away | 90 equal | 99 equal |

One number removes the rest: with a portfolio 0.095 % higher at the end of 2020, every budget is within $4. The data
cannot tell in which month it arises. CAPE is that of the month before the first month of
retirement, and the distance from the peak uses the real total return index.

The production studies give the budgets of the independent calculation: in the ten scenarios, the
same cohorts fail the 4 % rule, and the lowest budget of every decade is the same within one part
in 10^9 (`test_part42_published_tables.py`).

An OMY study has one fixed horizon: the months of delay come out of it
([`resolve_omy_timeline`](../src/fbf/core/study/internal/omy_timeline.py)). The 30-year
grid has 2,099 cohorts and 45 cells, 94,455 units. Fixed-real withdrawals use the
original `$2M` base, not the post-OMY portfolio, and the final-value target is 25% of
that same `$2M` for 30 years and zero for 50 years. Missing the target can only turn a
success into a failure. The `$5,000` monthly contribution is constant in real terms: each
accumulation month adds it by target weights, rebalances, and then applies the market
return. Amounts are proportional, so storing the article's dollars under another currency
label changes no result. Social Security is a signed external cash-flow schedule: a real
`$3,000` monthly inflow from total simulation month 361 through the original 50-year
horizon end, so the delay does not move its dates. A 30-year horizon has no payment period
and is rejected before planning or execution.

### Part 49 — Using Leverage in Retirement

Part 49.1 (Experiment A) reconstructs the published Table 01 analytically. The
18 annual spending cells are equal to the published ones after rounding, with the same monthly rule as
the charts below: the draw first, and then an interest of `r / 12`. It is an analytical reproduction with hardcoded inputs, not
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
   Part 1 asks for a final value of zero. The limit is 100 % unless the study sets another,
   and the effect of the two LTV settings is in [D023](DECISIONS.md#maximum-ltv-and-debt-failure).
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
The values of "ours" are those that an optimizer of one cohort, which no longer exists, found on
2026-12-31. `test_part52_published_pairs.py` checks that, with the author's data, each of his pairs meets
the conditions and a rate 0.0001 points higher with the same share does not. With our data, it checks the
pairs of "ours" that stay valid with the decimals of this table, with 0.01 points.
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
  are ours. With the author's returns, the optimizer gave the author's rates and shares, and there is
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
monthly rebalancing and the annual costs that the article states: 0.03 % for equity and 0.15 % for
bonds. With data to 2025-09, every value below is equal except one. The article says June 2025, but the annual
returns to that month are up to 0.04 points lower.

| Portfolio | Annual return, nominal and real | Worst drawdown, nominal and real |
|---|---:|---:|
| Equity | 9.16 and 6.89 % | -83.67 and -79.37 % |
| Bonds | 4.31 and 2.14 % | -26.45 and -60.66 % |
| 75/25 | 8.22 and 5.96 % | -72.32 and **-61.72 %**; ours, -65.05 % |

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

- **Run** is the study or research path that calculates the experiment; its Python files are in
  [`tests/support/ern/`](../tests/support/ern/). **Test** is the one that compares it with published values. Two tests cover most of the tables together:
  - **C**, `test_article_classification.py`, compares the values of the next table, and what the
    articles say of the charts marked C, with
    [`compare_published_tables.py`](../tools/ern/compare_published_tables.py), which does not use
    the engine.
  - **E**, `test_article_rates.py`, checks that the engine gives the same largest withdrawal rate
    in every cohort, within one part in 10^9.
- All use real monthly returns, a 0.05 % annual fee, and cohorts from 1871-02 to 2015-12,
  unless the row says otherwise.

### Classification of the published values

Each value is compared with the [data of its article](#data-of-each-article):

- **Reproduced:** ours is at most 0.01 away before rounding, or half of the last digit in a table that shows
  fewer digits.
- **Explained:** it is one of two mistakes of the article, the [slope of one row](#parts-19-and-20-with-article-data)
  of table 02 of Part 19 and [one loan ratio](#part-49--using-leverage-in-retirement) of Part 49.
- **Fitted:** it is reproduced only with a return that no article states, and that we fitted to its tables. In Parts 1
  and 2, bonds at 2.55 % after ten years, which the article would show as 2.6 %. In the updated table of Part 2, 4 and 1.5 %,
  then 7 and 2.25 %. In Parts 19 and 20, equity at 6.5 % after ten years instead of 6.6 %. In Part 42, the 0.095 % of
  [its section](#part-42--one-more-year-syndrome).
- **Unexplained:** the rest. Their [probable cause](#what-is-left-and-why) cannot be confirmed.

| Table | Values | Reproduced | Explained | Fitted | Unexplained | Largest unexplained |
|---|---:|---:|---:|---:|---:|---:|
| Part 1, table 01 | 180 | 171 | 0 | 6 | 3 | 0.64 points |
| Part 2, table 01 | 450 | 427 | 0 | 12 | 11 | 0.92 points |
| Part 2, updated table | 200 | 103 | 0 | 83 | 14 | 0.23 points |
| Part 19, table 01 | 330 | 321 | 0 | 5 | 4 | 0.04 points |
| Part 19, table 02 | 24 | 17 | 4 | 3 | 0 | - |
| Part 20, table 02 | 410 | 398 | 0 | 5 | 7 | 0.04 points |
| Part 20, table 03 | 410 | 387 | 0 | 0 | 23 | 0.03 points |
| Part 20, table 04 | 430 | 356 | 0 | 16 | 58 | 0.72 points |
| Part 20, table 06 | 492 | 471 | 0 | 8 | 13 | 0.04 points |
| Part 42, table 05 | 90 | 50 | 0 | 7 | 33 | $4 |
| Part 42, table 01 | 100 | 99 | 0 | 0 | 1 | 0.07 points |
| Part 49, chart 01 | 12 | 12 | 0 | 0 | 0 | - |
| Part 49, loan ratios | 15 | 14 | 1 | 0 | 0 | - |
| **Total** | 3,143 | 2,826 | 5 | 145 | 167 | |

`python tools/ern/compare_published_tables.py --unexplained` lists the unexplained ones.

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

### Data of each article

The studies of each article with its data change only the cutoff, the future returns, and the
[files](../DATASETS.md#data-of-the-articles) of equity, bonds, and CPI.

| Part | Study | Assumed |
|---|---|---|
| 1 | `ern_grid_2016.yaml` | Nothing |
| 2 | `ern_part2_2016.yaml` | Cutoff and future returns, those of Part 1 |
| 3 | [`ern_part3_2016.yaml`](#2016-historical-replication-configuration) | The same |
| 19, 20 | `ern_part19_2017.yaml`, `ern_part20_2017.yaml` | [Future returns](#parts-19-and-20-with-article-data); only those of bonds in the first ten years are fitted |
| 42 | `ern_part42_2020.yaml` | Cutoff, 2020-12 |
| 49, 52 | None | The cutoff has no effect on the cohorts of the article |

The files of the author are not available. These are a reconstruction: his returns of 2022, deflated with the CPI that
was public when he wrote.

- **Parts 1, 2, 3, 19, and 20:** `CPIAUCNS`, without seasonal adjustment, which is not revised. The evidence is strong for Parts 19
  and 20 and weak for Parts 1 and 2: of the values that the current data leaves unexplained, the same returns with the
  adjusted CPI reproduce 37 of 179 in Parts 19 and 20, against 96 with this one, and 16 of 43 in Parts 1 and 2, against 25.
- **Part 42:** `CPIAUCSL`, adjusted, as published until 2021-01-12. The value of 2020-12 came out on 2021-01-13, the day of the
  article, so its inflation is zero. With the CPI without adjustment the tables fit worse.
- **His returns of 2022** use the adjusted CPI: from 2014-01 to 2019-04 they match the one published in February 2019, and from
  2019-06 to 2020-12 that of February 2021, month by month.
- **The updated table of Part 2 and Part 49** have no data of their date: the classification compares them
  with the returns of 2022. In the updated table, the CPI without adjustment fits worse.

How many published values are equal after rounding, in the calculation that does not use the engine. The change from the
first column to the third is the effect of the data:

| Table | Values | Current data | Current data to the cutoff | Data of the article |
|---|---:|---:|---:|---:|
| Part 1, table 01 | 180 | 94 | 162 | 171 |
| Part 2, table 01 | 450 | 175 | 425 | 427 |
| Part 19, table 01 | 330 | 121 | 252 | 289 |
| Part 20, tables 02, 03, 04, and 06 | 1,742 | 1,010 | 1,272 | 1,410 |
| Part 42, failures | 100 | 70 | 74 | 99 |

### What is left, and why

167 values are unexplained. They are small, and no rule of the calculation is behind them: the engine gives
the same rate for each cohort as the independent calculation. In the first tables of Parts 1 and 2, 13 of the 14 are
success rates above those of the article, most of them with little equity, so its returns of bonds were probably slightly lower. In the others
the differences go both ways.

| Values | Unexplained | Size |
|---|---:|---|
| Success rates of Parts 1 and 2 | 28 | At most 8 cohorts of 1,739 beyond the rounding of the article; half of them, 1 or less |
| Failure rates of Part 20, table 04 | 58 | At most 3 cohorts of 415 |
| Withdrawal rates of Parts 19 and 20 | 47 | At most 0.04 points |
| Budgets of Part 42 | 33 | At most $4 in $80,000, after the fitted number |
| Failure rates of Part 42 | 1 | 0.07 points |

**Probable cause:** what the reconstruction cannot restore, which are the returns that the author had on each date, before his
own corrections, and the decimals of his future returns. A change of 0.02 or 0.05 points a year in the returns of equity or of bonds
reproduces 88 of the 167, among them the 14 of the first tables of Parts 1 and 2, and 32 of the 34 of table 01 of Part 19
and 02 and 03 of Part 20. It shows how sensitive these values are, and is not a correction: each one needs its
own change, and no single one reproduces them all. Only the files of the author could confirm it.

**Ruled out:** simple instead of compound monthly future returns; the exact historical averages as future returns, 6.64 and
2.64 %; other cutoffs and cohort ranges; other percentile rules; and, in Part 42, a CAPE without the lag of one month.

For Part 3, see the [decomposition](#controlled-decomposition-of-the-canonical-2026-c-divergence).

Effect of the assumed cutoffs: in Part 2, one month earlier gives 412 equal values, and one month
later 352. In Part 3, any cutoff from 2016-07 to 2016-11 gives the same percentages, except 0.06
points in one. In Part 42, 2020-10, 2020-11, and 2021-01 fit worse.

`ern_success_grid_2016.yaml` holds all the cells of the studies of Parts 1, 2, and 3 with these data
([D047](DECISIONS.md#d047-one-success-grid-for-parts-1-2-and-3)). The study of Part 20 is compared with the
published values by `test_article_data_published_tables.py`, and that of Part 42 by
`test_part42_published_tables.py`.

### Part 1

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 1.1 Success table | 5 equity shares, 9 rates from 3 to 5 %, 30 to 60 years, target 0 | 180 values | `ern_grid.yaml`, `ern_grid_2016.yaml`, `ern_success_grid_2016.yaml` | `test_success_grid.py`, within one point; C, E |
| 1.2 Rate of each cohort (two charts) | 80/20, 30 and 60 years, target 0 | ≈; the 60-year rate is on average over 1 point lower, and about 0.5 when rates are low | `part20_planner.py` | C, E |

### Part 2

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 2.1 Constant return | 4 % real return, 30 and 60 years, targets 0, 50, and 100 % | 5.66, 4.79, 4.33, 4.12, 3.92 %; at 4.79 % the money lasts 520 months | Synthetic dataset | `test_part2_warmup.py` |
| 2.2 Success table | As 1.1, 30 and 60 years, targets 0 to 100 % in steps of 25 | 450 values | `ern_part2.yaml`, `ern_part2_2016.yaml`, `ern_success_grid_2016.yaml` | `test_success_grid.py`, within one point; C; E for the targets 0, 50, and 100 % |
| 2.3 Success by equity share (two charts) | 3.5 and 4 %, 21 shares, 30 and 60 years, targets 0 and 100 % | ≈; the values at 5 shares are in 2.2 | `part20_planner.py` | C, E |
| 2.4 Depletion against preservation (two charts) | 80/20, rate of each cohort, targets 0 and 100 %, 30 and 60 years | Median distance: about 1.25 points in 30 years and 0.19 in 60 | `part20_planner.py` | C, E |
| 2.5 Updated table | As 1.1, data to 2023-05 | 20 failsafe rates and 180 success rates | `part20_planner.py` | C, E. All failsafe rates are reproduced |

### Part 3

All use 21 equity shares, 30 and 60 years, and four CAPE groups. The curves are charts (≈).

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 3.1 (A) | 4 %, target 0 | 89 and 72 % at 100 % equity and CAPE 20 to 30 | `ern_part3_2016.yaml`, `ern_success_grid_2016.yaml` | `test_part3_canonical_ern_replication.py`, `test_success_grid.py`; C, E |
| 3.2 (B) | 4 %, target 50 % | 71 %, 60 years | Same | The same two; E |
| 3.3 (C) | 3.5 %, target 50 % | 96 % for all; 88 % for CAPE 20 to 30; 100 % below 20 | Same | As 3.1. "100 %" is 99.9 %: one cohort of 1,323 fails in 30 years, and two in 60 |
| 3.4 (D) | 3.25 %, target 50 % | 97 %; close to 100 % with 80 to 90 % equity | Same | As 3.1 |

### Part 19

All use 60 years. Strategies: static shares and 24 glidepaths.

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 19.1 Failure rates (two charts) | 3.5 %, 27 strategies, 3 targets, all cohorts and CAPE > 20 | ≈; target 0 with CAPE > 20 is exact in 20.4 | `ern_part19.yaml` | C, E; `test_part19_canonical_ern_replication.py`, all cells with current data |
| 19.2 Rate percentiles (table 01) | 9 static shares and 24 glidepaths, target 0, all cohorts and CAPE > 20 | 330 values | `part20_pipeline.py` | C, E; `test_part19_experiment_b_e2e.py`, all values with current data |
| 19.3 Sample active paths (chart) | 60 to 100 %, 0.4 %, January cohorts of 1965 to 1980 | ≈ | `part20_planner.py` | No published numbers to compare. E checks the rates of these paths |
| 19.4 Market peaks and bottoms (table 02) | 4 strategies, 6 dates | 24 values | `part20_planner.py` | C, E |

### Part 20

Same data as Part 19. 9 static shares and 32 glidepaths.

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 20.1 Ten-year case (tables 01 and 05) | Annual, two orders of returns, no fee | 18 chosen values | `part20_experiment_e.py` | `test_part20_e2e_audit.py`, all equal |
| 20.2 Rate percentiles, 60 years (table 02) | CAPE above and below 20, target 0 | 410 values | `part20_pipeline.py` | C, E; `test_part20_e2e_audit.py`, 10 values with current data |
| 20.3 Rate percentiles, 30 years (table 03) | Same | 410 values | Same | Same, 11 values |
| 20.4 Failure rates (table 04) | 3 to 4 %, 30 and 60 years, CAPE > 20, 11 static shares | 430 values | Same, `ern_part20_failure_rates.yaml`, and its `_2017` | Same, 42 values; `test_article_behaviour_studies.py`, all 430 values of the `_2017` study within 0.8 points; `test_article_data_published_tables.py`, the glidepaths of `ern_part20_2017.yaml` |
| 20.5 Final targets (table 06) | 60 years, CAPE > 20, targets 0, 50, and 100 % | 492 values | `part20_pipeline.py`, `ern_part20_final_targets.yaml`, and its `_2017` | Same, 6 values; `test_article_behaviour_studies.py`, the failures of five rates |

### Part 42

$2,000,000, 75/25, cohorts of the 1920s to the 2000s. Ten scenarios: 30 years with a 25 %
target, 50 years, and 50 years with a pension of $3,000 a month from year 31. Each one without
delay, with one more year, and with $5,000 a month in that year; the last also with two years.

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 42.1 Failsafe budget by decade (tables 02 to 05) | Ten scenarios, 9 decades | 90 values | One study for each scenario, `ern_part42_*y*_2020.yaml` | C; `test_part42_published_tables.py` |
| 42.2 Failures of the 4 % rule (table 01) | Ten scenarios, 10 groups by date, CAPE, and distance from the peak | 100 values | The same studies, grouped with `cohort_start_states` | C; `test_cohort_start_states.py` |
| 42.3 Months of delay that make 4 % safe | 50 years with pension and contributions | 18 months | The same study with another delay | `test_part42_published_tables.py`: $79,842 with 17 months and $80,297 with 18 |

The studies `ern_part42_*y*_2020.yaml` are the ten scenarios, with a grid of rates, and need an initial capital of
$2,000,000. `test_article_behaviour_studies.py` checks that they are the scenarios of these tests. Their highest rate without
failures can be below the budget of the article, whose tables start in the 1920s: in 50 years, $66,000 against $67,874.

`ern_part42.yaml` is a grid of our own: 9 fixed rates and 5 shares, all with one more year. The article has only 4 % and 75/25.

### Part 49

$1,000,000 for 30 years. Loans at a real 0, 1.5, and 3 %. The portfolio is
[rebalanced every month](#part-49--using-leverage-in-retirement).

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 49.1 Loan size (table 01) | 6 loans, 3 interest rates | 18 values | `tests/support/ern/part49_preliminary.py` | `test_part49_preliminary.py` |
| 49.2 Growth without withdrawals (chart 01) | 75/25 and 100/0, cohorts of 1925 to 1990 | Multiples 2.63, 6.07, 13.25 and 3.23, 8.00, 26.42 | Study without withdrawals | C; `test_part49_canonical_bf.py` |
| 49.3 Loan only, 1965-11 (chart 02) | 4 % loan, 75/25 and 100/0, 1.5 and 3 % | The loan passes the portfolio in months 180 to 200 | `test_part49_canonical_bf.py` | Same file |
| 49.4 Loan only, 1929-09 (chart 03) | Same | Month 238: 1,185,000 and 1,085,000; 100/0 fails after 12 years | Same | Same: 1,185,205 and 1,084,953, and month 149 |
| 49.5 2 % and 2 % loan, 1965-11 (chart 04) | 75/25 | 3 ratios | Same | C; same file. One value is a [mistake of the article](#part-49--using-leverage-in-retirement) |
| 49.6 3 % and 1 % loan, 1965-11 (chart 05) | 75/25 | 6 ratios | Same | C; same file |
| 49.7 3 % and 1 % loan, 1929-09 (chart 06) | 75/25 | 6 ratios | Same | C; same file |
| 49.8 "Never failed" | 3 % and 1 % loan, 75/25, cohorts of 1925 to 1990 | No failures | Same, and `ern_part49.yaml` | Same |

The shipped studies run each split of a 4 % spending for all 1,739 cohorts. With 75 % equity and a real interest of 3 %, these fail:

| Portfolio and loan | Study | Failures |
|---|---|---:|
| 4 % and none | `ern_part49_no_loan.yaml` | 1.4 % |
| 3 and 1 % | `ern_part49.yaml` | 0.7 %, all from 1902 to 1906 |
| 2 and 2 % | `ern_part49_half_loan.yaml` | 2.3 % |
| None and 4 % | `ern_part49_loan_only.yaml` | 19.6 % |

The failures with 3 and 1 % are outside the cohorts of the article, which start in 1925.

### Part 52

$1,000,000, 75/25, 30 years, target 25 %, loan at the federal funds rate plus a spread, loan
limit 50 %. The author's own results for each scenario, with more decimals than the article, are in
[`part52_author_scenarios.json`](https://github.com/Raikuro/fbf-data/blob/v1/tests/fixtures/ern/part52_author_scenarios.json).

| Experiment | Parameters | Published | Run | Test |
|---|---|---|---|---|
| 52.1 Loan spreads (charts 01 and 02) | 3 % and 1 % loan, 1965-11 and 1929-09, spreads of 0.5, 1.25, and 2.75 %, and a real 1.5 % | ≈ | Debt executor | `test_part52_author_trajectory.py`, every month of the balances behind the charts |
| 52.2 1965-11, eight scenarios (table 01, charts 03 to 06) | 4 % with a 25 % share; the largest rate with no timing, with triggers of 20, 25, 30, and 35 %, with 20 % and no repayment, and with the on-track test | Largest rates from 3.73 to 3.94 %, borrowed share, balances, months | Debt executor | `test_part52_published_pairs.py`, rates and shares; `test_part52_replication.py`, balances |
| 52.3 1965-11, loan cost | 25 % trigger, spreads of 1.25 and 2.75 % | 3.87 and 3.75 % | Debt executor | `test_part52_published_pairs.py` |
| 52.4 1929-09, eight scenarios (table 02) | As 52.2 | Largest rates from 4.39 to 4.93 % | Debt executor | Same as 52.2 |
| 52.5 Without a loan | 1965-11 and 1929-09 | Largest rates of 3.58 and 3.61 % | Debt executor | `test_part52_published_pairs.py`: 3.583 and 3.614 % |

`ern_part52.yaml` is a grid of our own: 3.58 %, the rate of the article without a loan for 1965-11, with
shares of 0 and 41.08 % and three triggers. All its runs succeed. These studies show the effect of the loan:

- `ern_part52_1965.yaml` and `ern_part52_1929.yaml` have the cohort, the conditions, and the triggers of 52.2 and 52.4. Their highest
  rate with each trigger is the published one, less what the steps of the grid cost: up to 0.02 points in 1965 and 0.08 in 1929.
  They leave out the 20 % trigger without repayment and the on-track test, which have only tests.
- `ern_part52_all_cohorts.yaml` is a grid of our own. At 4 %, 6.0 % of the cohorts fail without a loan, and with a share of 41.08 %,
  1.7 % with a trigger of 20 %, 4.5 % with one of 35 %, and 3.7 % without timing. Timing helps only when the loan is large: with a
  share of 25 %, 2.4 % fail without timing, and 3.6 % with a trigger of 20 %.

### Left out

| Content | Reason |
|---|---|
| Part 3, CAPE against the return of the next ten years | Describes the market data; it has no withdrawals |
| Part 20, returns of neighboring 15-year periods | Same |
| Part 19, charts of the passive glidepaths and of other authors | They are inputs or belong to others |
| Parts 1, 2, and 20, charts of a table already listed | Same values |
| Part 20, tables 01 and 05, the other balances of each year | They lead to the 18 chosen values |
| Part 52, "Improvement" and "Real IRR" | Derived from the results of the same scenarios |
