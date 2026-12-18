# ERN Methodology and Acceptance

This document is authoritative for current ERN research methodology, published
acceptance anchors, and settled methodological conclusions. Dataset inventory,
canonical source policy, provenance, and frozen artifacts are authoritative in
[`DATASETS.md`](../DATASETS.md). Extraction, regeneration, and validation
commands are in [`DEVELOPMENT.md`](DEVELOPMENT.md).

---

## 1. Simulation Methodology

### Cohort window

Retirement label `W` maps to runtime start `W-1`: the initial withdrawal is
taken at the previous month's closing price. A horizon of `T` months therefore
consumes `T+1` market snapshots and `T` return intervals. The canonical
`1,739`-cohort universe runs from `1871-02` through `2015-12`.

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
FBF's workbook-conformant `withdrawal → rebalance → market return` recurrence
applies the same target-weight return after withdrawal; because Part 1
rebalances to target at each month end, the two descriptions share the same
withdrawal-before-return cash-flow timing. The market-first alternative pairs
the withdrawal with the preceding return, contrary to Part 8 and Part 39.

The production workbook oracle uses the additive monthly expense ratio:

```text
portfolio_return_t = w_eq * equity_real_t + w_bond * bond_real_t - fee_annual / 12
```

The historical published-ERN comparison used a different convention: T+1 terms
and a multiplicative fee. That comparison is retired and is not an active
validation target; its p49 table and source fixture have been removed. The
distinction remains historical methodology context and must not determine
production expected values.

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
policy is authoritative; there is no global compatibility or legacy switch that
overrides it.

### Active-glidepath ATH

ERN's active glidepath increases equity only when the S&P 500 is below its
all-time high. The ATH basis is the CPI-adjusted real S&P 500 total-return
index; ATH observations use month-end values, and the nominal index is not the
ATH basis. The underwater condition compares the current real index level with
its running real ATH. Canonical historical data use `spx_tr_real.csv`, and the
running ATH is computed from the real equity level.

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

These sources explicitly establish the historical ATH basis. They do not
explicitly specify projected-period ATH handling. FBF continues the same real
ATH convention through projected periods, using projected real returns, as an
implementation choice for consistency. The nominal `spx_tr.csv` series is
auxiliary and is not used for ATH.

### CAPE conditioning

Four-level regimes: `BELOW_15` (<15), `MODERATE` (15-<20), `HIGH` (20-<30), and
`EXTREME` (>=30). Part 3 states that cohorts are classified by CAPE at the start
of retirement but does not explicitly document a lag. The previous-month Shiller
CAPE (`CAPE_{t-1}`) convention is established by the author-published workbook's
`CAPE (lag 1M)` layout and is used by production. The binary Part 19/20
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
no cohort is excluded. CAPE is the workbook-only series defined in
`DATASETS.md`; it is not evidence of the exact 2016 Shiller data vintage (see
[Historical CAPE provenance](#historical-cape-provenance-and-2016-vintage)).

### Part 52 FFR treatment

The Part 52 loan rate is FFR plus a fixed spread, divided by 12, deflated by
`CPI_{t-1}/CPI_t`, with a one-month FFR lag and interest applied before the
current draw/repayment. The historical FFR segment is workbook-native through
`2021-12`. The frozen FRED extension is the same H.15 effective-rate measure and
is admissible only in the historical diagnostic. Forward-filled months are
never part of historical acceptance. See `DATASETS.md` for provenance and
restrictions.

---

## 2. Published Acceptance Anchors

Anchors are values stated by the published ERN articles. They are independent
of the current implementation and must not be re-baselined when data or code
changes. Differences are findings to classify, not permission to update the
anchor.

### Part 1 / workbook SWR grid

The workbook-conformance matrix
`tests/fixtures/ern/workbook_oracle_table.csv` is generated by
`tools/ern/workbook_oracle.py` from the workbook's cached returns and projection
rules. The production full grid must match it exactly for its declared cells.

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
configuration for the December 2016 article's Part 3 assumptions. It retains the
canonical `1,739`-cohort universe (`1871-02` through `2015-12`) and the 30-year
and 60-year simulation horizons, but uses a `2016-09-01` historical cutoff.

The forward projection uses `6.6%` real equity throughout, `0%` real bonds for
the first 120 projection months and `2.6%` thereafter, zero inflation, and a
`0.05%` additive annual expense ratio. With the September 2016 cutoff, the
first projection phase covers October 2016 through September 2026; the second
phase begins in October 2026.

Under this configuration, all six published anchors are within the one
percentage-point tolerance:

| Anchor | Simulated | Published |
|---|---:|---:|
| A/30Y/CAPE20-30 | 89.66% (`321/358`) | 89% |
| A/60Y/CAPE20-30 | 72.07% (`258/358`) | 72% |
| B/60Y/CAPE20-30 | 71.23% (`255/358`) | 71% |
| C/60Y/overall | 96.26% (`1674/1739`) | 96% |
| C/60Y/CAPE20-30 | 88.83% (`318/358`) | 88% |
| D/60Y/CAPE20-30 | 97.21% (`348/358`) | 97% |

The D/60Y overall diagnostic is `99.08%` (`1723/1739`) and is not a published
anchor. The prior-month CAPE convention changes regime membership: under the
canonical universe the HIGH denominator is `358`, not `359`, and `BELOW_15`
contains `803` rather than `802` cohorts. Published article percentages are
rounded, so rounded headline agreement does not imply exact count reproduction.

This is a historical replication, not a claim of exact reproduction of the
article methodology. Published anchors are approximate integer or chart-derived
values. The corrected production path values the portfolio at `W-1`, withdraws,
and then applies the cohort-month return, matching the workbook's `Case Study`
recurrence and `SCR time series` indexing. All six published anchor counts match
the independently recalculated workbook. The A/30Y and B/60Y overall-only
differences observed in the initial comparison were caused by the
cutoff/projection-start mismatch documented in the return-timing section below;
they are not an implementation discrepancy. The 2016 cohort eligibility is
resolved to `1,739` monthly starts from `1871-02` through `2015-12`; Part 1's
December 2016 wording is an error, as documented below. The controlled
archived-vintage experiment bounds CAPE-vintage sensitivity at `0.28`
percentage points; all anchors remain within 1 point. Historical limitations are
the unidentified exact 2016 Shiller CAPE vintage and the undocumented pre-1881
workbook CAPE values, documented in the provenance section below. The original
GNU Octave implementation is unavailable; the published specification and
independent workbook are sufficient to verify the documented methodology, but
they cannot prove source-code identity with the original engine. The canonical
2026 configuration remains a separate study and is not expected to reproduce the
2016 article anchors without the article-era assumptions above. Its E2E tests
assert deterministic canonical regression snapshots, not the historical 2016
anchors; comparisons with the published values are diagnostic only.

The current v2.0 workbook is a methodological reference, not proof that every
detail of the original 2016 GNU Octave research engine has been reproduced.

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
| Withdrawal at the previous month's close, before the cohort-month return | Part 1; Part 8 beginning-of-month formula | Planner starts at `W-1`; kernel withdraws before growth; workbook `Case Study`/`SCR time series` indexing |
| Monthly target-weight rebalancing | Part 1 end-of-month rebalancing; Part 8 monthly return formulas | Constant-weight growth factor; workbook weighted portfolio return |
| Annual fee drag | Part 1 specifies `0.05%` | Articles do not state monthly placement; workbook `Asset Returns!AF` subtracts `0.0005/12` from the blended return; production follows |
| CAPE buckets `<15`, `15-20`, `20-30`, `>30` | Part 3 | Production uses the prior month's workbook CAPE and classifies exact `30` as `EXTREME`; Part 3 does not state the lag explicitly |
| Terminal wealth target | Parts 1, 3, and 8 | Success requires terminal wealth at least the target fraction of initial wealth; production applies the target at the end of the final month |

The specification supports verification of the documented method. It does not
establish source-code identity with the unavailable original Octave engine, and
it does not identify the exact Shiller data vintage used in 2016.

#### Controlled decomposition of the canonical 2026 C divergence

The run labels A-C in this subsection are decomposition labels, not Part 3
experiments A-C. All runs use experiment C (`3.5%` withdrawal, `50%` final
target, `100%` equity, 60-year horizon). Because C is 100% equity, its results
are independent of the bond projection; the relevant differences are the
historical cutoff and the equity projection.

| Run | Historical cutoff | Equity projection | Overall | CAPE 20-30 |
|---|---|---|---:|---:|
| A | 2016-09-01 | 6.6% | 96.26% (`1674/1739`) | 88.83% (`318/358`) |
| B | 2026-06-01 | 6.6% | 97.99% (`1704/1739`) | 91.62% (`328/358`) |
| C | 2016-09-01 | 4.0% then 5.5% | 95.69% (`1664/1739`) | 88.27% (`316/358`) |
| Canonical (both changes) | 2026-06-01 | 4.0% then 5.5% | 97.76% (`1700/1739`) | 91.62% (`328/358`) |

Relative to the 2016 run, extending the historical cutoff to June 2026 alone
adds about `1.73` percentage points overall and `2.79` points in CAPE 20-30.
The lower canonical equity projection alone subtracts about `0.58` points
overall and `0.56` points in CAPE 20-30. The combined canonical run is `1.50`
points above the 2016 overall result and `2.79` points above its CAPE 20-30
result.

The cutoff effect is caused by replacing projected returns with realized
returns. From October 2016 through June 2026, the canonical SPX real-return
series compounds to `2.950x` (`11.74%` annualized) versus `1.865x` under the
6.6% assumption. Relative to the 2016 run, 26 cohorts change from failure to
success, all starting in 1965-69, the 1990s, or the 2000s; 10 are in CAPE 20-30
and 16 are in CAPE above 30. The canonical C divergence is therefore an expected
consequence of the 2026 data vintage and projection assumptions, not a
C-specific implementation defect.

#### Independent workbook recalculation

Copies of `SWR_Toolbox_v2.0.xlsx` were recalculated with LibreOffice using the
workbook's own `Asset Returns` and `SCR time series` formulas. The workbook does
not expose the Part 3 four-regime table directly; its per-cohort SCR values
(`SCR time series!E8:E1746`) were aggregated externally using prior-month
Shiller CAPE (`Asset Returns!O`) with `20 < CAPE <= 30`. This is an independent
workbook recurrence path, not an export from the production engine.

The 2016 comparison used a workbook copy with historical data through
`2016-06` and projection beginning `2016-07`; the canonical 2026 comparison uses
the full v2.0 history through `2026-06`. Production's `part3_2016.yaml` uses a
`2016-09` historical cutoff and projection beginning `2016-10`. Comparisons of
overall results require aligned historical cutoffs and projection start dates.
The 2016 C comparisons below are insensitive to this three-month difference; the
A/30Y and B/60Y boundary comparisons are not, as documented in the return-timing
section.

The workbook exactly reproduces the four C comparisons:

| C comparison | Production | Workbook |
|---|---:|---:|
| 2016 overall | `1674/1739` | `1674/1739` |
| 2016 CAPE 20-30 | `318/358` | `318/358` |
| 2026 overall | `1700/1739` | `1700/1739` |
| 2026 CAPE 20-30 | `328/358` | `328/358` |

The workbook's historical inputs also agree exactly with the canonical
datasets: `Asset Returns!Q` matches `spx_tr_real.csv` and `Asset Returns!O`
matches `cape_shiller.csv` across 1,865 monthly real-return observations and
1,866 CAPE observations, with a maximum absolute difference of `0.0`. The
workbook and production therefore consume identical historical inputs for these
columns.

#### Cohort date range and count reconciliation

Part 1 describes "1,739 possible retirement start dates between February 1,
1871, and December 1, 2016." That range is internally inconsistent. February
1871 through December 2015 inclusive is exactly `1,739` months; extending
through December 2016 would produce `1,751`. The article's "1871-2015" chart
heading, Part 8's "1,700+ retirement cohorts (starting between 1871 and 2015)",
and the workbook's `SCR time series` rows `8:1746` all support the December 2015
endpoint. The workbook's first row is `1871-02` and its last row is `2015-12`.
No month in that interval is excluded, and the September 2016 data end is return
coverage, not the cohort-start endpoint. The December 2016 wording is treated as
a typographical error.

#### Historical CAPE provenance and 2016 vintage

Part 3 identifies Shiller CAPE and links Shiller's `ie_data.xls`, and reports
that the `2016-09-30` CAPE was just under 27. It does not identify a download
date, file version, or historical data vintage.

A Wayback Machine snapshot of `ie_data.xls` (`20161202223950`) provides a
recoverable contemporaneous source. It contains data through December 2016 and
reports `26.770189...` for September 2016, consistent with the article's
qualitative statement. This establishes a recovery path for a contemporaneous
Shiller file, not proof of the exact file the author used.

The current v2.0 workbook CAPE series is not that 2016 vintage. Across the
`1,632` overlapping months from 1881 through 2016, every value differs from the
archived Shiller snapshot; the mean absolute difference is `0.241` CAPE points
and the maximum is `3.973` (`1929-10`). Using prior-month CAPE, `38` cohort
regime classifications change among starts from `1881-02` through `2015-12`.
The archived file marks `1871-1880` CAPE as `NA`, while the workbook
contains values from 1871 and does not document their derivation. The exact 2016
CAPE vintage is therefore not reproduced. The controlled experiment below
bounds the effect of the reproduced-vintage difference, but the archive must not
be substituted for the canonical series or treated as the exact 2016 source.

#### Controlled CAPE-vintage sensitivity experiment

A controlled experiment isolated the CAPE vintage by replacing only the CAPE
observation series and holding every other input, plan, and configuration fixed.
The current run uses the canonical workbook extraction. The archived run uses
the verified Wayback snapshot of Shiller's `ie_data.xls` captured at
`20161202223950`.

| Vintage | Source and range | Observations used through `2016-09` | CAPE CSV SHA-256 |
|---|---|---|---:|
| Current | `SWR_Toolbox_v2.0.xlsx`, `Asset Returns!O6:O1871`; `1871-01..2026-06` | 1,749 | `8b486b95f4ec332923c71a8abef306b89d5d0eddc2dd1755541c66fddd9d8c59` |
| Archived | Original `ie_data.xls`, Wayback `20161202223950`; `1871-01..2016-12` | 1,629 numeric | `e2dcc4e66e7107e44d36569a1fbcee9244907ff0d870978cdbd0889afb239a68` |

The current workbook is `SWR_Toolbox_v2.0.xlsx` with SHA-256
`d393e898a918e179d381768b187c8d5b54f58050500190b9e69403321acdf2c6`. The
archived original `.xls` has SHA-1 Base32
`BSJOZ733VM3HS4TIM5QJ2MNBPISJAN4W`, matching the Wayback CDX digest, and was
last saved `2016-12-02 22:35:17`. Its `Data` sheet has 1,752 monthly rows from
`1871-01` through `2016-12`; CAPE is `NA` for the 120 months `1871-01..1880-12`
and numeric for the 1,632 months `1881-01..2016-12`.
The archive reports `26.7701890837232` for September 2016; the current workbook
reports `26.90111014`; the article states only that the value was just under 27.
The archived file is a verified contemporaneous snapshot, not proof of the exact
file or download date used by the author.

Both runs used `part3_2016.yaml`, the `1,739` cohorts from `1871-02` through
`2015-12`, 168 parameter configurations, 21 equity weights, 2 horizons, and 4
experiments: 292,152 simulation units per vintage. Cohort membership, plan
units, per-unit datasets, horizons, fees, and terminal targets were identical;
only the CAPE CSV differed. The current run reproduced the validated baseline
counts. The outcome digest was identical across both runs: **0 success/failure
changes and 0 final-wealth changes across all 292,152 units**.

| Anchor | Current vintage | Archived vintage | Vintage Δ pp | Published |
|---|---:|---:|---:|---:|
| A/30Y/CAPE20-30 | `321/358` (89.66%) | `320/358` (89.39%) | -0.28 | 89% |
| A/60Y/CAPE20-30 | `258/358` (72.07%) | `258/358` (72.07%) | 0.00 | 72% |
| B/60Y/CAPE20-30 | `255/358` (71.23%) | `255/358` (71.23%) | 0.00 | 71% |
| C/60Y/overall | `1674/1739` (96.26%) | `1674/1739` (96.26%) | 0.00 | 96% |
| C/60Y/CAPE20-30 | `318/358` (88.83%) | `317/358` (88.55%) | -0.28 | 88% |
| D/60Y/CAPE20-30 | `348/358` (97.21%) | `347/358` (96.93%) | -0.28 | 97% |

All six anchors remain within the one-percentage-point acceptance tolerance.
The maximum published-anchor change is `0.28` percentage points. The A/30Y raw
value moves from `89.66%` to `89.39%`, so its nearest-integer display changes
from `90%` to `89%`; both remain within `0.66` and `0.39` points of the
published `89%`. The published subgroup-count differences arise from cohort
classification, not from different financial simulation outcomes.

Among the `1,619` cohorts with observations in both series (`1881-02` through
`2015-12`):

| Population | BELOW_15 | MODERATE | HIGH | EXTREME | Unclassified |
|---|---:|---:|---:|---:|---:|
| Current, all 1,739 | 803 | 520 | 358 | 58 | 0 |
| Archived, all 1,739 | 690 | 514 | 358 | 57 | 120 |
| Current, common 1,619 | 694 | 509 | 358 | 58 | 0 |
| Archived, common 1,619 | 690 | 514 | 358 | 57 | 0 |

`38` cohorts change regime. HIGH membership remains `358`, with `11` cohorts
entering and `11` leaving. The other `16` changes are between `BELOW_15` and
`MODERATE` and do not affect the published HIGH anchors.

- Entered HIGH: `1901-01`, `1929-08`, `1930-10`, `1937-05`, `1962-05`,
  `1994-07`, `1994-12`, `1997-06`, `2008-10`, `2010-02`, `2010-06`.
- Left HIGH: `1928-04`, `1937-08`, `1961-04`, `1963-08`, `1968-04`, `1992-08`,
  `1992-12`, `1995-01`, `2002-02`, `2010-03`, `2010-08`.

`1929-08` fails every anchor cell after entering HIGH; all other entering
cohorts succeed. `1968-04` fails A/60Y and B/60Y after leaving HIGH; all other
leaving cohorts succeed in every anchor cell. The net anchor-count effects are:
A/30Y `-1`, A/60Y `0`, B/60Y `0`, C/60Y overall `0`, C/60Y CAPE20-30 `-1`, and
D/60Y CAPE20-30 `-1`.

Restricting the C/60Y overall denominator to the `1,619` common cohorts yields
`1554/1619` (95.99%) under both vintages. The CAPE-conditioned anchor counts in
that restricted population are identical to the archived all-cohort results
above. The vintage effects are therefore not caused by the archived missing
early observations.

The archive has no CAPE from `1871-01` through `1880-12`. In the full universe,
`119` cohorts starting `1871-02..1880-12` lack a cohort-month CAPE value, and
`120` cohorts starting `1871-02..1881-01` lack a prior-month CAPE value;
`1881-01` has a CAPE observation but no prior month. With `require_cape=True`,
construction fails at `1871-02`; with the existing supported
`require_cape=False` behavior, those cohorts remain in overall metrics but are
excluded from four-regime statistics. No imputation, forward-fill, or
interpolation was used.

The workbook's 120 early CAPE values are numeric constants in
`Asset Returns!O6:O125`, with no formulas, comments, or documented derivation.
They are not validated historical Shiller observations. Under the current
series they comprise `109` `BELOW_15` and `10` `MODERATE` cohorts, and all `120`
early C/60Y cohorts (`1871-02..1881-01`) succeed. This is why the archive's
missing early CAPE does not change C/60Y overall.

#### Historical uncertainty assessment

**Exact 2016 CAPE vintage.** Available evidence cannot identify the author's
exact Shiller file or download date. Part 3 gives no date or version; the
archived file is contemporaneous but not proven identical; the current workbook
differs from it across every overlapping month; and both the archived and
current Shiller files omit pre-1881 CAPE. No practical recovery path remains
beyond unverifiable speculation, so this is a historical provenance limitation,
not an active research task.

**1871-1880 CAPE values.** The workbook's 120 early values have no documented
source, formula, or derivation. The available Shiller files mark this period
`NA`, and the underlying Shiller price/earnings series begin in 1871, so a
ten-year CAPE for 1871-1880 cannot be reconstructed without an undocumented
pre-1871 earnings history. A speculative reconstruction from external pre-1871
earnings could produce a candidate series, but it could not establish the
workbook's actual source. This is an unresolved data-provenance limitation.
It affects only the earliest cohorts' CAPE-regime membership; those cohorts
remain in overall metrics and are excluded from CAPE-conditioned statistics
when no prior CAPE exists. The controlled experiment shows the published
anchors are robust to the archive's missing early CAPE, so the limitation does
not invalidate the current published-anchor replication.

#### Return-timing correction and D reconciliation

The workbook values the portfolio at the previous month-end, withdraws, and then
applies the return for cohort month `W`. `Case Study!H26` resolves to
`Asset Returns!AF` for month `W`, and `SCR time series!E_r` uses the cumulative
factors from row `r-1`. Production previously sliced the dataset at `W`, so its
first factor was `W -> W+1`, one month late. Part 3 now starts at the manifest's
prior-month snapshot (`W-1`) and still consumes `T+1` snapshots, yielding return
intervals `W-1 -> W` through `W+T-2 -> W+T-1`.

After the correction the 2016 C and D per-cohort success classifications match
the independently recalculated workbook for all `1,739` cohorts:

| 2016 comparison | Production | Workbook |
|---|---:|---:|
| C/60Y overall | `1674/1739` | `1674/1739` |
| C/60Y CAPE 20-30 | `318/358` | `318/358` |
| D/60Y overall | `1723/1739` | `1723/1739` |
| D/60Y CAPE 20-30 | `348/358` | `348/358` |

The former five-cohort D/CAPE boundary disagreement was therefore caused by the
one-month offset, not by float64 sensitivity or formula-evaluation differences.
The canonical D/60Y/CAPE20-30 regression snapshot moves from `348/358` to
`349/358`; canonical overall remains `1727/1739`. The 2016 A/30Y, A/60Y, and
B/60Y CAPE 20-30 counts continue to match the workbook (`321`, `258`, and `255`).

The five A/30Y and B/60Y overall-only status differences are fully explained by
a cutoff and projection-start mismatch. The workbook copy used in the initial
2016 comparison contained historical data through `2016-06` and began
projection in `2016-07`; `part3_2016.yaml` uses a `2016-09` historical cutoff
and begins projection in `2016-10`. The affected cohorts are A/30Y `1999-05`,
`1999-11`, `2000-11` and B/60Y `1969-12`, `1972-07`; their first divergence is
`2016-07-01`. All five lie outside CAPE 20-30, so no published anchor is
affected. Aligning the workbook projection start to October 2016 removes all
five per-cohort differences. The aligned workbook reproduces production exactly:
A/30Y `1688/1739` overall and `321/358` in CAPE 20-30, and B/60Y `1529/1739`
overall and `255/358` in CAPE 20-30. No unresolved A/30Y or B/60Y engine
discrepancy remains.

### Part 19 — Equity Glidepaths

Published Experiment B evidence (CAPE > 20):

| Configuration | Published |
|---|---:|
| Static 75% failsafe | 3.25% |
| 60→100% glidepath failsafe | 3.42%-3.47% |
| Static 80% 5th percentile | 3.47% |
| 60→100% glidepath 5th percentile | 3.57%-3.63% |

Ranges reflect distinct 60→100% variants. Compare at the article's displayed
precision; do not invent a tolerance when the unrounded value is unpublished.

The published Part 19 and Part 20 “variants” are the 24 and 32 glidepath
configurations described in those articles. They are distinct from the internal
Part 20 audit difference-attribution hypotheses A/B/C (execution ordering,
nominal ATH, and their combination), which are not ERN-published methodology;
see [DECISIONS.md](DECISIONS.md#part-1920-difference-attribution-variants-are-internal-audit-hypotheses).
Legacy T2.1 runtime evidence strings using “variant isolation” describe the
historical baseline and do not imply that A/B/C are published ERN variants or
that current-canonical-data attribution is complete.

Primary sources establish that ERN used withdrawal-first ordering for the
monthly Part 19 A–D simulations: the withdrawal is taken at the beginning of
the month, then the month's real market return is applied, and the next
withdrawal/rebalance occurs at month end. Part 1 describes the initial
withdrawal before current-month growth; Part 8 states that the final month's
withdrawal earns the final month's return because it is taken at the beginning
of the month; Part 39 places the first withdrawal at the prior month-end and
confirms monthly rebalancing throughout the series, including Part 19 and
Part 20. The market-first alternative (`return → withdrawal → rebalance`) pairs
the withdrawal with the preceding return and is contrary to those sources.
Part 20's annual beginning-of-period example is specific to that deterministic
case study and is not needed for this conclusion.

Historical V1's reorder was a structural no-op, not a valid execution-order
experiment. A separate market-first counterfactual on the 46 historical A–D
anchors is sensitivity evidence only; it changed 33/46 anchors, produced more
worsenings than improvements, and raised aggregate absolute error, so it does not
explain the residual. The durable artifact retains the per-anchor and
per-cohort results with pinned input hashes and is regenerated by
`tools/ern/build_part20_market_first_counterfactual.py`; it remains sensitivity
evidence and does not change production or canonical acceptance. Variant A is
rejected because it is not ERN's method, Variant B is superseded by the real-ATH
clarification, and Variant C (A + B)
remains withdrawn and was not independently executed; its status follows from
A and B. None is an attribution for the current canonical baseline drift. The
residual UNEXPLAINED anchors remain unattributed and require independent
hypotheses. See
[DECISIONS.md](DECISIONS.md#part-1920-difference-attribution-variants-are-internal-audit-hypotheses).

### Part 20 — More Thoughts on Equity Glidepaths

The deterministic 10-year case study is automated by the Experiment E adapter
in `src/fbf/core/research/part20_experiment_e.py`, which uses annual withdrawals
and annual rebalancing. The adapter reproduces the published annual table with
two explicitly Experiment E-specific conventions: each annual return is
realized in the twelfth month of its twelve-month block, with eleven
zero-return months before it, and the expense ratio is zero for table
reproduction. These are research-adapter conventions for the published Part 20
table, not a claim that ERN's general methodology uses a zero expense ratio;
the general 0.05% expense-ratio reference remains distinct and applies to the
historical Part 20 planner simulations. The published case-study balances
reconcile exactly without an expense deduction. The year-end realization
convention does not establish the canonical historical monthly path or resolve
every methodological question.

The canonical published-anchor inventory uses the composite identity
`E.<scenario>.<strategy>.<metric>` for two scenarios (`bear_bull`, `bull_bear`)
and two strategies (`gp_070_090_annual`, `static_080`). It contains 18 directly
published scalar values from Tables 01 and 05:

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

Withdrawal-source shares are the percentages of total withdrawals funded from
stocks or bonds. They are not portfolio allocation weights, and they are not
Year-2 or Year-10 allocation checkpoints. They are cumulative over the 10-year
case. Negative shares are valid and must not be clipped. The four
total-withdrawal anchors share the printed `$383,240` value but remain separate
published cells.

Comparison uses the existing displayed-precision protocol: whole-dollar
portfolio and total-withdrawal values use a `$1` quantum; withdrawal-source
shares use a `0.1` percentage-point quantum. No relative acceptance tolerance is
introduced.

The canonical audit executes the four Experiment E cases and accepts all 18
deterministic Table 01/05 anchors as `REPRODUCED` at display precision: all six
portfolio-value anchors, all eight withdrawal-source percentage anchors, and
all four total-withdrawal anchors. A separate review-only comparison path
remains available as a diagnostic and is not used for canonical classification.
The six portfolio observations are:

| Scenario | Strategy | Metric | Published | Displayed observation |
|---|---|---|---:|---:|
| Bear→Bull | glidepath | `portfolio_y2` | `$733,314` | `$733,314` |
| Bear→Bull | static 80% | `portfolio_y2` | `$691,746` | `$691,746` |
| Bear→Bull | glidepath | `portfolio_y10` | `$1,074,558` | `$1,074,558` |
| Bear→Bull | static 80% | `portfolio_y10` | `$995,378` | `$995,378` |
| Bull→Bear | glidepath | `portfolio_y10` | `$1,089,990` | `$1,089,990` |
| Bull→Bear | static 80% | `portfolio_y10` | `$1,162,099` | `$1,162,099` |

This acceptance is scoped to the published Table 01/05 values under documented
conventions; it does not validate ERN's general methodology. The zero expense
ratio is a table-reproduction convention; the author's general `0.05% p.a.`
expense-ratio reference applies to the historical Part 20 planner simulations.
The published case-study balances confirm this fee-free convention. The 11 zero
monthly returns followed by the annual return are a year-end-realization convention
that reproduces the table, not a historical monthly return path. Experiment E
supports only the four prescribed Bear→Bull and Bull→Bear cases and does not
expose arbitrary synthetic sequences through the canonical dataset or CLI
configuration. This is an accepted research-adapter scope limitation, not a
pending canonical workflow; see [DECISIONS.md](DECISIONS.md).

### Part 42 — One More Year Syndrome

The historical published-table audit is retired. No Part 42 published table is
an acceptance target. Current coverage is structural and oracle-based only.
The article's approximate baseline failsafe (`~3.6%`) and OMY improvement
(`just under 7.8%`) are research references, not hard gates.

The canonical fixed-horizon timeline counts are 361 snapshots for 30Y + 12m
(13 accumulation, 349 retirement, 348 retirement transitions), 601 for 50Y +
12m (13/589/588), and 601 for 50Y + 24m (25/577/576). The 30Y cohort count is
2,099 and the 45-cell grid has 94,455 units. Fixed-real withdrawals use the
original `$2M` base, not the post-OMY portfolio. Social Security is modeled as
a signed external cash-flow schedule: a real `$3,000` monthly inflow starting
in total simulation month 361 and continuing through the original 50-year
horizon end. In retirement-transition space the payment interval is
`[360, 600)` with no OMY, `[348, 588)` with 12-month OMY, and `[336, 576)` with
24-month OMY, preserving the absolute payment dates. A 30-year horizon has no
payment period and is rejected before planning or execution.

### Part 49 — Using Leverage in Retirement

Part 49.1 (Experiment A) reconstructs the published Table 01 analytically. The
18 annual spending cells are reproduced within the table's `0.01` percentage
point display precision. This is an analytical reproduction, not canonical
market-data validation, and must be rechecked after canonical data
regeneration.

Parts 49 B-F retain their pinned anchors and tolerances. Published chart values
are diagnostic evidence; do not promote visual estimates to exact oracles.

### Part 52 — Timing Leverage in Retirement

Canonical acceptance is the published-anchor fixed-parameter feasibility
surface:

| Anchor | Retirement | Requirement |
|---|---|---|
| A2 | `1965-11` | Gross survival plus all three workbook feasibility conditions |
| A3 | `1965-11` | Gross survival plus all three workbook feasibility conditions |
| A10 | `1929-09` | Gross survival plus all three workbook feasibility conditions |

The published optimized WR/Borrow% values are Solver outputs. A test-only
reproduction in
`tests/integration/ern/test_part52_workbook_solver_reproduction.py` recovers
the workbook's Solver model: maximize `Calc!B12` (monthly consumption),
equivalently WR (`Calc!B11`), over WR and Borrow% (`Calc!B21`), subject to
`S32 >= 1000`, `S33 >= 250000`, `B29 <= 0.50`, and `B21 <= 1`. The workbook's
OFFSET base maps its effective cohort to `1965-10..1995-10` (360 withdrawal
months plus a terminal valuation), one month before the canonical `1965-11`
anchor; the two conventions are intentionally separate.

A deterministic scan-and-refine optimizer on the exact cached `Return Data`
fixture reproduces the recorded `WR = 3.9083138465%` and
`Borrow% = 41.0775049508%` within `1e-6`. This reproduces the recorded
optimum; it does not replay GRG's iteration path or prove global optimality of
the original run. Canonical acceptance remains the A2/A3/A10 fixed-parameter
feasibility surface.

The active `Calc` result is the primary exact workbook anchor. The workbook also
stores a near-identical secondary Solver result in the `BE:BL` summary; the two
are recorded separately and are not averaged or reconciled. The workbook stores
`solver_pre = 1e-6`, but the effective interpretation of that setting for these
constraints is not established: available Frontline documentation describes
Constraint Precision as a tolerance on the difference between a constraint's
calculated left-hand side and right-hand side, while the workbook also enables
automatic scaling (`solver_scl=1`). The active point is not strictly feasible.
Its recorded terminal-net-worth shortfall is `0.22429620166` and its maximum-LTV
excess is `2.0153e-7`; these residuals are reported independently rather than
characterized as within Solver precision.

A test-only formula-level evaluator in
`tests/support/ern/part52_workbook_formula.py` evaluates the workbook formulas
for the effective `1965-10..1995-10` cohort without calling the production
Part 52 trajectory kernel. Its recovered specification and cached active
trajectory are in `tests/fixtures/ern/part52_solver_workbook_spec.json` and
`tests/fixtures/ern/part52_solver_workbook_1965_10_trajectory.csv`. Workbook
constraints remain separate from implementation search assumptions: the
workbook has no lower bounds on WR or Borrow% and Solver non-negativity is
unchecked.

Phase D1 workbook-independent coverage exercises the deterministic 121 x 41
WR/Borrow grid over the documented domain (`4,961` pairs), checking the exact
cash, debt, LTV, trigger, and recurrence identities for all 361 rows plus
supported response invariants. It also covers the `AB40` zero/negative-portfolio
LTV fallback, invalid/missing inputs, synthetic specification cases, and
generalized initial-row flags under the documented `B23`/`B24` formulas. The
full-grid test is marked slow and is materially slower than the sampled checks.
These checks do not assert global LTV monotonicity.

Recovered workbook-dependent D1 coverage extends the same test-only evaluator
and fixtures using the verified original workbook. It recovers
`M34`/`M35`/`M36` model semantics (including the cached `M35` monthly real rate
and `M36=1` debt-rate branch), `B25` values `1` through `4` with OFFSET-selected
draw/repay columns, nominal SPX drawdown and repayment from `Return Data`
column `D`, SPX-TR and real branches, portfolio draw/repay behavior, alternate
solvency/on-track formulas, terminal-row handling, and initial-row semantics
including recovered branches. The legacy `draw_threshold_hit` and
`repay_signal` fields are selected-branch aliases (`AP`/`AU`), not fixed
`AN`/`AS` mappings; the branch-specific fields retain their actual workbook
column mappings. The specification, trajectory, and input fixtures were
regenerated from the verified workbook, including the appended `spx` input
column and branch/solvency trajectory columns; extraction validation replays
the workbook artifacts byte-for-byte. The active `B25=3` trajectory and
recorded optimum remain unchanged. D1 was subsequently completed and committed
at `ef84f03`. D2.1 was completed and committed at `45e870d`. D2.2 was
subsequently authorized, implemented, independently reviewed, and committed at
`c79b60d`. D2.3 was subsequently authorized, implemented, independently
reviewed, and committed at `5d21855`. D2.4 documentation and phase-closure work
is complete pending independent review and acceptance; see `TODO.md` for the
current phase record.

A test-only optimizer in `tests/support/ern/part52_workbook_optimizer.py` uses a
deterministic scan-and-refine search over that evaluator. Fixed-WR growth
feasibility is not globally monotonic in Borrow%. At WR `0.0463`, growth is
feasible at Borrow% `0.975` and `0.98` but infeasible at `0.99` and `1.0`. The
minimum net worth is `2339.8636497`, `1788.0791373`, `684.5101125`, and
`-419.0589123` at those four points. The earlier upper-endpoint rejection was
therefore invalid: Borrow% `1.0` being growth-infeasible does not establish
that no lower Borrow% is feasible. The same model also makes maximum-growth WR
and maximum LTV decrease from Borrow% `0.975` to `1.0`, so maximum-growth
LTV is not a valid feasibility proxy.

The corrected optimizer scans Borrow% on a configurable grid, including both
endpoints. It groups consecutive growth-feasible samples into regions and
refines each region's first and last observed transition locally with
bisection. It then evaluates LTV feasibility at the growth-region endpoints and
at all Borrow% samples inside each region, groups consecutive LTV-feasible
points, and refines observed true-to-false LTV boundaries. Disconnected growth
and LTV regions represented by the scan are preserved; the largest feasible
Borrow% across all intersections is selected. A WR is feasible when any such
Borrow% exists. WR is scanned on a configurable grid, including both endpoints,
and the highest feasible WR bracket is refined with bisection.

The default search uses WR `[0, 0.06]` with `120` intervals (step `0.0005`) and
Borrow% `[0, 1]` with `40` intervals (step `0.025`), a convergence tolerance of
`1e-10`, and `100` maximum iterations per boundary. Both scans include their
endpoints. A growth or LTV region narrower than the Borrow% scan interval can
be missed. A transition hidden between adjacent Borrow% samples can also be
missed. LTV upper-bound refinement assumes a locally observed true-to-false
bracket has no additional transition inside it. WR refinement only considers
the bracket between the highest feasible sampled WR and the next higher sample,
and assumes no isolated feasible WR pocket inside that bracket. It does not
refine or rule out every possible higher pocket. Numerical refinement precision
is separate from scan coverage.

Phase D2.2 adds a separate test-only deterministic branch-and-bound optimizer in
`tests/support/ern/part52_workbook_certified_optimizer.py`. Its objective is to
maximize the workbook withdrawal rate (`Calc!B11`, equivalently the active
workbook's monthly-consumption objective `Calc!B12`) over the decision
variables withdrawal rate (`WR`) and Borrow% (`Calc!B21`). The search domain is
the explicit implementation assumption `WR in [0, 0.06]` and `Borrow% in
[0, 1]`; it is not a workbook constraint. Feasible points must satisfy the
recovered workbook limits: `min_net_worth >= limit` (`S32 >= 1000` for the
active specification), `terminal_net_worth >= limit` (`S33 >= 250000`),
`max_ltv <= limit` (`B29 <= 0.50`), and `borrow_pct <= limit` (`B21 <= 1`).
This optimizer is separate from the scan-and-refine optimizer above, which
remains D1 reproduction behavior. The certified optimizer is test-only: it does
not replace production Part 52 execution, canonical anchors, fixtures,
acceptance criteria, or the scan-and-refine optimizer.

The branch-and-bound search obtains scalar-verified feasible candidates from a
deterministic default 9 x 9 initial grid (`8` WR steps and `8` Borrow% steps) or
from caller-supplied candidates. A candidate becomes an incumbent only after
the formula evaluator verifies every feasibility constraint. Open boxes are
processed best-first by WR upper bound, then Borrow% upper bound and insertion
order. A box is pruned as infeasible only when an interval enclosure proves a
constraint fails for every point using strict comparisons: `min_net_worth.upper
< limit`, `terminal_net_worth.upper < limit`, a finite unresolved-free
`max_ltv.lower > limit`, or the box Borrow% lower bound above the Borrow% limit.
Equality at a feasibility boundary is retained. A box is pruned as
non-improving only when its WR upper bound is no greater than a verified
incumbent's WR. Uncertain boxes, unresolved LTV denominator intervals, and
failed evaluations are never converted into infeasibility proofs; they are
subdivided where possible or retained with their WR upper bounds in the
certificate. Boxes are split by exact-rational midpoint along the wider
normalized dimension, so the search uses deterministic Decimal boxes.

The **global lower bound** is the highest scalar-verified feasible WR, namely
the incumbent's WR, or is absent when no incumbent exists. The **global upper
bound** is the maximum WR upper bound over all open, uncertain, retained, or
failed boxes and the verified incumbent; if no box or incumbent accounts for an
upper bound, it defaults to the configured domain upper endpoint. The
**optimality gap** is `global_upper_bound - global_lower_bound` and is defined
only when an incumbent and upper bound exist. Because every unresolved or
failed box remains in the upper-bound accounting, these bounds form a
conditional certificate for the configured domain and active model, assuming
the D2.1 interval enclosures are sound and scalar verification is valid for the
supported inputs. The certificate measures distance from the best verified WR;
it is not a proof of the exact global optimum or a replay of Excel Solver/GRG
iterations.

Termination statuses have distinct meanings:

- **`CERTIFIED_GAP`** — a verified incumbent exists and `global_upper_bound -
  incumbent.withdrawal_rate <= tolerance`. This is a certified
  epsilon-optimality statement within the configured domain and active model:
  no feasible point in that scope can improve WR by more than the requested
  tolerance, subject to the interval and scalar assumptions above. The default
  is tolerance `1e-3` with deterministic budgets of `256` processed boxes,
  `256` interval evaluations, and `1024` scalar evaluations; there is no
  wall-clock timeout. The search stops early once the gap condition holds.
- **`UNRESOLVED`** — a verified incumbent exists, but the gap was not closed
  within the deterministic node/interval/scalar budgets or boxes remain open.
  Reported bounds retain sound accounting, but the epsilon-optimality
  guarantee is not certified.
- **`CERTIFIED_UPPER_ONLY`** — no scalar-verified feasible incumbent was found;
  only a sound upper bound is reported. No feasible point, lower bound, or
  optimality gap is claimed.
- **`UNSUPPORTED`** — specification or model validation failed, including
  unsupported active-branch requests. No certificate or infeasibility proof is
  reported.

The certificate applies only to the active `B25=3` model and the configured
domain. The D2.1 interval evaluator explicitly rejects `B25=1`, `B25=2`, and
`B25=4`, supports the recovered active branches including `M36=1` within its
exact-root domain, and leaves maximum LTV unresolved when a portfolio/LTV
denominator interval contains zero. Conservative branch hulls, denominator
uncertainty, or evaluation failures can retain boxes and widen the gap; they
never justify a false infeasibility prune. The certificate depends on the D2.1
outward-rounded Decimal interval guarantee and does not certify production
behavior, public API behavior, additional cohorts, or unsupported branches. No
global-optimality proof outside the reported certificate and no exact GRG
iteration replay is claimed.

Under a default active implementation-validation run, D2.2 returned
`CERTIFIED_GAP` in `4.181` seconds with `126` processed boxes, `126` interval
evaluations, `119` scalar evaluations, `9` unresolved boxes, lower bound
`0.0384375`, upper bound `0.039375`, and gap `0.0009375`. A `1e-4` tolerance run
with `256`-node/`256`-interval budgets exhausted the budget in `8.400` seconds
with gap `0.0001171875` and status `UNRESOLVED`. These values are
implementation-validation records for D2.2; D2.2 was independently reviewed and
committed at `c79b60d`.

Phase D2.3 adds deterministic adversarial and regression validation for the
certified optimizer without changing its implementation or canonical data.
Synthetic unit tests cover narrow and disconnected feasible regions missed by
the initial grid, retained unresolved high pockets, high-Borrow% non-monotonic
feasibility, equality and strict-violation boundaries for minimum net worth,
terminal net worth, maximum LTV, and Borrow%, unresolved LTV denominator
intervals, scalar-budget exhaustion, early gap termination with an unprocessed
root, failed-child upper-bound retention, malformed specifications, and
unsupported interval branches. Integration tests use the actual active
evaluator on copied specifications: one relaxes maximum LTV to `1.01` to
exercise non-monotonic high-Borrow% growth near WR `0.0463`, and one uses a
near-zero `B5` with zero net-worth limits to exercise an unresolved LTV
denominator without false infeasibility pruning.

Two expensive manual runs in
`tests/functional/ern/test_part52_workbook_certified_adversarial_research.py`
check certificate properties against the known strictly feasible point WR
`0.0390831346512` and Borrow% `0.4107749409173`; they are marked
`research_validation`, are skipped by default, and require the documented
manual command with `RUN_ERN_E2E=1`. Implementation validation did not execute
them with `RUN_ERN_E2E=1`. Independent D2.3 review executed both functions
directly without setting `RUN_ERN_E2E=1`: the default run returned
`CERTIFIED_GAP` with bounds `[0.0384375, 0.039375]` and gap `0.0009375`; the
extended run (`tolerance=1e-4`, `512` nodes, `512` interval evaluations, `2048`
scalar evaluations) returned `CERTIFIED_GAP` with bounds
`[0.0390234375, 0.039111328125]` and gap `0.000087890625`. The full default
suite result (`3200 passed, 134 skipped` in `413.99` seconds) remains
implementation-reported and was not independently rerun during D2.3 review.
Independent focused review reported combined D2.3/D2.1/D2.2 tests (`105 passed,
2 skipped`), contract tests (`22 passed`), and `ruff`, strict `mypy`, and
`git diff --check` passing. These tests provide adversarial regression evidence
and bounds only for the configured domain and model; they do not establish
global optimality.

Phase D2.4 closes the documentation and phase record only. It records the
certified objective, domain, constraints, bound and status semantics, active
model scope, and limitations here; records D2 design decisions and non-goals in
`DECISIONS.md`; documents focused D2.1/D2.2/D2.3, contract, and manual
research-validation commands in `DEVELOPMENT.md`; and reconciles status across
`TODO.md` and these documents. D2.4 makes no changes to production code, the
D2.1/D2.2 implementation, D2.3 tests, canonical fixtures, classifications,
accepted ERN constants, or the acceptance matrix.

The fixed-WR counterexample is directly verified by the evaluator. The region
helpers preserve sampled disconnected growth and LTV regions, including
endpoint-touching, single-sample, multiple-LTV-subregion, and
adjacent-transition cases, as exercised by synthetic tests. Those tests also
record the finite-scan miss for a too-narrow region. The optimizer tests also
check that no strictly feasible point occurs on the complete documented
WR/Borrow grid above the returned WR; this is bounded grid evidence, not a
global-optimality proof. Preservation is therefore sampled evidence, not an
exhaustive scan proof. The local transition and WR pocket assumptions remain
assumptions. No global-optimality claim is supported.

The optimizer returns WR `0.0390831346512`, Borrow% `0.4107749409173`, and
monthly consumption `3256.92788760`. The result is strictly feasible: terminal
net worth is `250000.0030160`, minimum net worth is `170344.0547664`, maximum
LTV is `0.4999999999668`, and draw/repayment months are `125`/`47`. It is
compared separately with the active and secondary `BE:BL` anchors, never
averaged. Differences from the active point are WR `-3.81e-9`, Borrow%
`-1.09e-7`, and monthly consumption `-3.18e-4`; differences from the secondary
summary are WR `+1.90e-9`, Borrow% `+9.25e-8`, and monthly consumption
`+1.58e-4`. The comparison tolerances are `1e-6` for WR and Borrow%, and
`1e-3` for monthly consumption. This reproduces the recorded optimum but does
not replay GRG's iteration path or prove global optimality.

The production-kernel comparison in the reproduction test uses the same
bounded scan-and-refine structure with production feasibility metrics and
cached evaluations: WR `[0, 0.06]` with `120` intervals, Borrow% `[0, 1]` with
`40` intervals, local growth/LTV boundary refinement, and a `1e-14` search
tolerance to preserve the existing terminal-net-worth cash tolerance. It scans
Borrow% regions at each sampled WR and preserves represented disconnected
growth and LTV regions instead of assuming monotonicity; its coarse-grid
regression asserts non-decrease only at its sampled Borrow% points, and its
high-Borrow% regression preserves the `0.975`/`0.98`/`0.99`/`1.0` behavior at
WR `0.0463`. The finite-scan and local-bracket assumptions above apply to both
searches, and neither proves global optimality.

The fixture-based reproduction commands, required fixtures, expected results,
and the separate workbook-dependent extraction validation procedure are
documented in
[`DEVELOPMENT.md`](DEVELOPMENT.md#7-part-52-solver-reproduction).

Full-universe results are diagnostics, not canonical acceptance:

| Universe | Cohorts | Role |
|---|---:|---|
| Historical market/CPI with observed FFR | 1,506 | Primary historical diagnostic |
| Workbook-native FFR sensitivity | 1,453 | Mandatory sensitivity |
| Distribution/projection | 1,739 | Projection-only diagnostic |
| Legacy terminal filter | 1,452 | Retired from eligibility policy |

There is no article- or workbook-defined complete Part 52 universe. Do not
choose one merely because it has more observations.

---

## 3. Acceptance Categories

Keep these categories distinct:

1. **Published anchor** — a value stated by the article or workbook.
   Independent acceptance criterion.
2. **Structural invariant** — grid dimensions, cohort counts, classification
   populations, determinism, or provenance. Not a numerical replication claim.
3. **Canonical regression result** — a pinned fixture generated from a defined
   methodology (for example `workbook_oracle_table.csv`). It protects against
   unintended change; it is not an independent oracle.

Do not present a regression fixture as a published anchor. Do not update
expected values automatically when implementation or canonical inputs change.

---

## 4. Current Project Conclusions

- **Part 2.3**: no additional independent, source-supported Part 2 anchors exist
  beyond the four listed above. The 65% and 95% values are Part 1
  cross-references, the warm-up values are already pinned, and remaining
  article figures are aggregate or qualitative.
- **Part 3 CAPE vintage sensitivity**: the archived 2016 Shiller snapshot
  changes no simulation outcomes and at most `0.28` percentage points of any
  published anchor; all six remain within 1 point. The exact 2016 vintage and
  the pre-1881 workbook CAPE values remain historical limitations.
- **Part 42**: retired; structural/oracle coverage only.
- **Part 49.1**: analytical reconstruction, not canonical market-data
  validation.
- **Part 52**: canonical acceptance is the A2/A3/A10 published-anchor
  feasibility surface; full-universe reporting is diagnostic-only.
- **Part 52 Solver reproduction**: implemented as a test-only deterministic
  formula evaluator and scan-and-refine optimizer. Phase B2 is complete and
  independently reviewed. They reproduce the recorded workbook optimum but do
  not prove global optimality or replay GRG's iteration path. D1
  workbook-independent and recovered workbook-dependent evaluator/optimizer
  coverage is complete and committed at `ef84f03`. D2.1 was completed and
  committed at `45e870d`; D2.2 was subsequently authorized, implemented,
  independently reviewed, and committed at `c79b60d`; D2.3 was authorized,
  implemented, independently reviewed, and committed at `5d21855`. D2.1–D2.3
  provide a test-only active-`B25=3`, configured-domain certified
  epsilon-optimality bound and adversarial regression validation; they do not
  establish general global optimality or production functionality. D2.4
  documentation and phase-closure work is complete pending independent review
  and acceptance; D2.4 commit is not authorized. The certified certificate is
  conditional on the documented interval and scalar assumptions and does not
  replace the scan-and-refine optimizer, canonical anchors, or acceptance
  surface.
- **UI timeline persistence**: completed in `fbf-ui`; it requires no Core
  execution change.

Frozen artifacts and their modification restrictions are listed in
[`DATASETS.md`](../DATASETS.md).
