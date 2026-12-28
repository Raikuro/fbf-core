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

This is a historical replication, not a claim of exact reproduction of the
article methodology. Published anchors are approximate integer or chart-derived
values. The corrected production path values the portfolio at `W-1`, withdraws,
and then applies the cohort-month return, matching the workbook's `Case Study`
recurrence and `SCR time series` indexing. All six published anchor counts match
the independently recalculated workbook. The canonical 2026 configuration remains
a separate study and is not expected to reproduce the 2016 anchors without the
article-era assumptions above; its E2E tests assert deterministic canonical
regression snapshots, and published-value comparisons are diagnostic only.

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

#### Independent workbook recalculation

Copies of `SWR_Toolbox_v2.0.xlsx` were recalculated with LibreOffice using the
workbook's own `Asset Returns` and `SCR time series` formulas. The workbook does
not expose the Part 3 four-regime table directly; per-cohort SCR values were
aggregated externally using prior-month Shiller CAPE. This is an independent
workbook recurrence path, not an export from production.

The 2016 copy contained history through `2016-06` and projected from `2016-07`;
the canonical copy contains history through `2026-06`. Production's
`part3_2016.yaml` uses a `2016-09` cutoff and projects from `2016-10`. Overall
comparisons require aligned cutoffs and projection starts; the 2016 C
comparisons are insensitive to this three-month difference, but A/30Y and B/60Y
boundary comparisons are not.

The workbook exactly reproduces the four C comparisons:

| C comparison | Production | Workbook |
|---|---|---|
| 2016 overall | `1674/1739` | `1674/1739` |
| 2016 CAPE 20-30 | `318/358` | `318/358` |
| 2026 overall | `1700/1739` | `1700/1739` |
| 2026 CAPE 20-30 | `328/358` | `328/358` |

Workbook historical inputs agree exactly with canonical datasets:
`Asset Returns!Q` matches `spx_tr_real.csv` and `Asset Returns!O` matches
`cape_shiller.csv` across 1,865 monthly real-return observations and 1,866 CAPE
observations, maximum absolute difference `0.0`.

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

Part 3 identifies Shiller CAPE and links Shiller's `ie_data.xls`, reporting that
the September 2016 CAPE was just under 27. It does not identify a download
date, file version, or historical data vintage.

A Wayback snapshot of `ie_data.xls` captured at `20161202223950` contains data
through December 2016 and reports `26.770...` for September 2016, consistent
with the article's qualitative statement. It is a verified contemporaneous
source, not proof of the exact file or download date used by the author.

The current workbook CAPE series is not that 2016 vintage. Across the
`1,632` overlapping months from 1881 through 2016, every value differs from the
archived snapshot; mean absolute difference is `0.241` CAPE points, maximum is
`3.973` (`1929-10`). With prior-month CAPE, `38` cohort regime classifications
change among starts from `1881-02` through `2015-12`. The archived file marks
`1871-1880` as `NA`, while the workbook contains values from 1871 with no
documented derivation. The exact 2016 CAPE vintage is therefore not reproduced,
and the archive must not be substituted for the canonical series.

#### Controlled CAPE-vintage sensitivity experiment

A controlled experiment replaced only the CAPE observation series while holding
every other input, plan, and configuration fixed.

| Vintage | Source and range | Observations used through `2016-09` | CAPE CSV SHA-256 |
|---|---|---|---:|
| Current | `SWR_Toolbox_v2.0.xlsx`, `Asset Returns!O6:O1871`; `1871-01..2026-06` | 1,749 | `8b486b95f4ec332923c71a8abef306b89d5d0eddc2dd1755541c66fddd9d8c59` |
| Archived | Wayback `ie_data.xls`, `20161202223950`; `1871-01..2016-12` | 1,629 numeric | `e2dcc4e66e7107e44d36569a1fbcee9244907ff0d870978cdbd0889afb239a68` |

The current workbook has SHA-256
`d393e898a918e179d381768b187c8d5b54f58050500190b9e69403321acdf2c6`. Both
runs used `part3_2016.yaml`, the `1,739` cohorts, 168 configurations, 21 equity
weights, 2 horizons, and 4 experiments: 292,152 units per vintage. Only the
CAPE CSV differed, and the outcome digest was identical: **0 success/failure
changes and 0 final-wealth changes**.

| Anchor | Current vintage | Archived vintage | Vintage Δ pp | Published |
|---|---|---|---:|---:|
| A/30Y/CAPE20-30 | `321/358` (89.66%) | `320/358` (89.39%) | -0.28 | 89% |
| A/60Y/CAPE20-30 | `258/358` (72.07%) | `258/358` (72.07%) | 0.00 | 72% |
| B/60Y/CAPE20-30 | `255/358` (71.23%) | `255/358` (71.23%) | 0.00 | 71% |
| C/60Y/overall | `1674/1739` (96.26%) | `1674/1739` (96.26%) | 0.00 | 96% |
| C/60Y/CAPE20-30 | `318/358` (88.83%) | `317/358` (88.55%) | -0.28 | 88% |
| D/60Y/CAPE20-30 | `348/358` (97.21%) | `347/358` (96.93%) | -0.28 | 97% |

All six anchors remain within tolerance; maximum change is `0.28` points. Among
the `1,619` cohorts observed in both series, restricting C/60Y overall to the
common population yields `1554/1619` under both vintages; CAPE-conditioned counts
match archived all-cohort results.

`38` cohorts change regime: `11` enter HIGH and `11` leave HIGH; the other 16
changes are between `BELOW_15` and `MODERATE`. Entering HIGH cohorts are not
listed here because none alters a published anchor beyond the table above; net
anchor-count effects are A/30Y `-1`, C/60Y CAPE20-30 `-1`, and D/60Y CAPE20-30
`-1`.

The archive has no CAPE for `1871-01..1880-12`. In the full universe, `119`
cohorts starting `1871-02..1880-12` lack a cohort-month CAPE value and `120`
cohorts starting `1871-02..1881-01` lack a prior-month CAPE value. With
`require_cape=False`, those cohorts remain in overall metrics but are excluded
from four-regime statistics when no prior CAPE exists. No imputation,
forward-fill, or interpolation was used.

The workbook's 120 early CAPE values are numeric constants in
`Asset Returns!O6:O125`, with no formulas, comments, or documented derivation.
They comprise `109` `BELOW_15` and `10` `MODERATE` cohorts under the current
series, and all 120 early C/60Y cohorts succeed; hence missing early archive
CAPE does not change C/60Y overall.

#### Historical uncertainty assessment

**Exact 2016 CAPE vintage.** Available evidence cannot identify the author's
exact Shiller file or download date. Part 3 gives no date or version; the
archived file is contemporaneous but not proven identical; the current workbook
differs from it across every overlapping month; both files omit pre-1881 CAPE.
No practical recovery path remains beyond unverifiable speculation. This is a
historical provenance limitation, not an active research task.

**1871-1880 CAPE values.** The workbook's 120 early values have no documented
source, formula, or derivation. A ten-year CAPE for 1871-1880 cannot be
reconstructed without undocumented pre-1871 earnings history. This affects only
earliest cohorts' regime membership and does not invalidate the current
published-anchor replication. Revisit only if new primary-source evidence
becomes available, such as the author's exact 2016 file or documented
pre-1871 earnings history.

#### Return-timing correction and D reconciliation

The workbook values the portfolio at the previous month-end, withdraws, and then
applies the return for cohort month `W`. Production previously sliced at `W`,
so its first factor was one month late. Part 3 now starts at the prior-month
snapshot (`W-1`) while still consuming `T+1` snapshots, yielding return
intervals `W-1 → W` through `W+T-2 → W+T-1`.

After correction, 2016 C and D per-cohort classifications match the workbook for
all `1,739` cohorts:

| 2016 comparison | Production | Workbook |
|---|---|---|
| C/60Y overall | `1674/1739` | `1674/1739` |
| C/60Y CAPE 20-30 | `318/358` | `318/358` |
| D/60Y overall | `1723/1739` | `1723/1739` |
| D/60Y CAPE 20-30 | `348/358` | `348/358` |

The former five-cohort D/CAPE boundary disagreement was caused by the one-month
offset, not by float sensitivity or formula differences. Canonical D/60Y/CAPE20-30
moves from `348/358` to `349/358`; canonical overall remains `1727/1739`.

The five A/30Y and B/60Y overall-only status differences were fully explained by
a cutoff/projection-start mismatch: the initial 2016 workbook compared history
through `2016-06` and projected from `2016-07`, while `part3_2016.yaml` uses a
`2016-09` cutoff and projects from `2016-10`. Aligning the workbook projection
start to October 2016 removes all five per-cohort differences. No unresolved
A/30Y or B/60Y engine discrepancy remains.

### Part 19 — Equity Glidepaths

Published Experiment B evidence (CAPE > 20):

| Configuration | Published |
|---|---:|
| Static 75% failsafe | 3.25% |
| 60→100% glidepath failsafe | 3.42%-3.47% |
| Static 80% 5th percentile | 3.47% |
| 60→100% glidepath 5th percentile | 3.57%-3.63% |

Ranges reflect distinct 60→100% variants. Compare at displayed precision; do not
invent tolerance where unrounded values are unpublished.

Published Part 19/20 variants are the 24 and 32 glidepath configurations
described in the articles. They are distinct from internal audit hypotheses A/B/C
(execution ordering, nominal ATH, and their combination), which are not ERN
published methodology; see
[`DECISIONS.md`](DECISIONS.md#part-1920-difference-attribution-variants-are-internal-audit-hypotheses).

Primary sources establish withdrawal-first ordering for monthly Part 19 A–D
simulations: withdrawal is taken at beginning of month, then month's real
return is applied, next withdrawal/rebalance at month end. Part 1 describes
initial withdrawal before current-month growth; Part 8 states final withdrawal
earns final return because it is taken at beginning of month; Part 39 places
first withdrawal at prior month-end and confirms monthly rebalancing throughout,
including Part 19/20. The market-first alternative pairs withdrawal with the
preceding return and is contrary to those sources.

Historical V1's reorder was a structural no-op. The separate market-first
counterfactual on 46 historical A–D anchors changed 33/46 anchors, produced more
worsenings than improvements, and raised aggregate absolute error, so it does
not explain residual differences. The durable artifact under
`tests/fixtures/ern/` retains per-anchor and per-cohort results with pinned
input hashes and is regenerated by
`tools/ern/build_part20_market_first_counterfactual.py`; it is sensitivity
evidence only and changes no production or canonical acceptance.

Variant A is rejected, Variant B is superseded by the real-ATH clarification,
and Variant C (A+B) remains withdrawn and was not independently executed. None
is an attribution for current canonical baseline drift. Residual UNEXPLAINED
anchors remain `UNATTRIBUTED` accepted unresolved limitations under the
[closure decision](DECISIONS.md#part-1920-residual-anchor-attribution-closure),
not pending work items; see also
[`DECISIONS.md`](DECISIONS.md#part-1920-difference-attribution-variants-are-internal-audit-hypotheses).

The corrected 46-anchor baseline is frozen at `23 REPRODUCED / 3 EXPLAINED /
20 UNEXPLAINED / 0 CAPABILITY GAP` in
[`tests/fixtures/ern/part1920_residual_attribution_matrix.json`](../tests/fixtures/ern/part1920_residual_attribution_matrix.json),
with reproducibility checks in
[`test_part1920_residual_attribution_matrix.py`](../tests/unit/research/test_part1920_residual_attribution_matrix.py).
The fixture pins source provenance and dataset vintage and records a controlled
comparison matrix that distinguishes prior evidence from outstanding
return/CPI, projection, population, CAPE, ordering, fee, ATH, aggregation, and
historical-cutoff factors. This freezes the baseline and investigation controls
without changing production or acceptance rules.

The first controlled comparison batch is frozen in
[`tests/fixtures/ern/part1920_residual_attribution_batch.json`](../tests/fixtures/ern/part1920_residual_attribution_batch.json)
and reproduced by
[`test_part1920_residual_batch.py`](../tests/unit/research/test_part1920_residual_batch.py).
The source-supported 2017-07 cutoff changes the all-46 baseline from
`23/3/20/0` to `24/6/16/0` with canonical CAPE and to `26/4/16/0` with recovered
2017 CAPE (`2017-08-21` and `2017-10-13` give the same results). The batch
initially proposed `DATA_VINTAGE_DIFFERENCE` for C11 and C23 and
`EXPLAINED_COMBINED_EFFECT` for C02, C08, C12, and C15; accepted closure
downgraded all six to `UNATTRIBUTED` because exact reproduction requires
unestablished projection and CAPE-lag conventions. Nine anchors have only a
source-supported partial reduction (A03, C01, C04, C05, C07, C09, C10, C16,
C24), and five (B03, C17, C19, C22, D04) have no meaningful supported change.
Those fourteen also remain `UNATTRIBUTED`. The 2016 cutoff, Part 3 projection,
historical-complete population, and aggregation alternatives are diagnostic:
the historical-complete population degrades the baseline to `15/3/28/0`, the
other diagnostic counts remain `23/3/20/0`, and no alternate return/CPI vintage
artifact exists. Unsupported closer results do not establish attribution.

The evidence-validation ledger and regressions are frozen in
[`tests/fixtures/ern/part1920_residual_validation_batch.json`](../tests/fixtures/ern/part1920_residual_validation_batch.json)
and
[`test_part1920_residual_validation_batch.py`](../tests/unit/research/test_part1920_residual_validation_batch.py).
They confirm the July 2017 cutoff, CAPE > 20 threshold, absent explicit
article CAPE-lag statement, raw Wayback provenance, and the prior-month cohort
counts: 1,739 executable cohorts, canonical 416 HIGH / 1,323 non-HIGH, recovered
415 HIGH / 1,204 observable non-HIGH / 120 missing prior-month CAPE (1871-02
through 1881-01), and 10 canonical-only versus 9 vintage-only memberships (19
symmetric differences). Same-month CAPE selection yields 417 canonical and 416
recovered, which is the source of the earlier 417-versus-416 ambiguity; the
documented prior-month convention remains canonical. Cohort decompositions
confirm the partial effects but leave nine anchors and five non-responsive
anchors `UNATTRIBUTED`; all aggregate controls remain unchanged.

The accepted closure-evidence ledger and regressions are frozen in
[`tests/fixtures/ern/part1920_residual_closure_ledger.json`](../tests/fixtures/ern/part1920_residual_closure_ledger.json)
and
[`test_part1920_residual_closure_ledger.py`](../tests/unit/research/test_part1920_residual_closure_ledger.py).
The primary-source review records that Part 1's 1,739-date statement has an
inconsistent December 2016 endpoint, while its workbook window and Part 19's
January 1871–December 2015 wording reconcile to 1,739 executable cohorts from
February 1871; January 1871–December 2015 would contain 1,740 calendar months.
Part 19 defines failsafe as the minimum historical safe withdrawal rate and
describes percentiles by empirical failure frequency, but the articles do not
specify the finite-sample order-statistic, interpolation, tie, or display
rounding rule. Part 19 states only that conservative return forecasts are used
beyond July 2017; Part 19/20 do not publish numerical forward assumptions, so
Part 1's 2016-era projection cannot be assumed as Part 19/20 methodology. The
Part 19 author comment dated 2024-10-13 states that the glidepath simulations
were done in Matlab and the code will not be shared; publication-era cohort rows
and table-generation code remain unavailable.

All 20 residual anchors are accepted `UNATTRIBUTED` unresolved limitations. The
six former full-attribution proposals are downgraded: C11 and C23 reproduce
their displays under the 2017-07 cutoff, canonical projection, and prior-month
CAPE, but Part 3 2016 projection restores baseline values (`0.7` and `3.8`) and
same-month CAPE gives C11 `0.7`; C02, C08, C12, and C15 require cutoff plus
recovered CAPE membership/denominator and the same unstated projection and lag,
with same-month displays `26.2`, `11.5`, `13.9`, and `27.4`. Independent
recomputation matched all 60 baseline/cutoff/recovered states at `1e-6`, and
prior-month versus same-month selection gives HIGH counts `416/415` versus
`417/416`; arithmetic agreement does not establish the author's conventions.
The nine partial and five non-responsive anchors are likewise accepted
unresolved limitations under `UNATTRIBUTED`. The accepted decision is recorded
in `DECISIONS.md`, and no canonical anchors, data, thresholds, or production
behaviour changed. The historical
cutoff/coverage diagnostic remains distinct from CAPE revision/vintage even
though neither establishes causal attribution. Same-month displays are
diagnostic only, not replacement anchors.

### Part 20 — More Thoughts on Equity Glidepaths

The historical Experiments A–D anchors in
[`tests/fixtures/ern_part20_e2e_audit.yaml`](../tests/fixtures/ern_part20_e2e_audit.yaml)
are transcribed from the Part 19/20 article tables. Primary-source
reconciliation corrected ten transcription errors: Experiment A Table 02
`A04=3.44`, `A06=3.42`, `A07=3.47`, and Experiment C Table 04 `C01=8.4`,
`C02=26.5`, `C03=0.2`, `C04=7.2`, `C05=26.5`, `C11=1.0`, `C18=0.2`. The
corrected Experiment A values also apply to the Part 19 cross-validation
anchors that duplicate Part 20 Experiment A. These corrections align the
external published references with the article tables; they do not change any
acceptance threshold, classification rule, or production implementation.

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

Primary-source evidence for this interpretation is recorded in
[`tests/fixtures/ern/part20_experiment_e_primary_source.json`](../tests/fixtures/ern/part20_experiment_e_primary_source.json):
Table 01/05 image URLs and SHA256 hashes, captions, exact cells for all 18
anchors, source subtotals, supporting quotes, and the Table 01 Year 1
reconciliation row. The article's table headers label the values `Withdrawals at
the beginning of the Year — Stocks / Bonds`, and the source states that
rebalancing occurs with withdrawals so that the post-withdrawal portfolio
displays the target weights. Table 01 Year 1 confirms that the negative stock
withdrawal (`-67,013`) results from buying stocks to reach the `72%` target
while withdrawing `$35,700`. With a post-withdrawal target, net cumulative
stock/bond funding is invariant to gross sale ordering.

Competing interpretations fail all eight share anchors: allocation-weight
candidates (initial/final/average target, average actual, dollar-weighted
actual) and gross-sale orderings (`pro-rata`, stock-first, bond-first). The
bull→bear static `115.1%` / `-15.1%` shares are outside the allocation-weight
range. The independent test-only annual recurrence matches all 18 anchors at
display precision; maximum raw absolute residuals are `$0.4227` for USD anchors
and `0.0364 pp` for share anchors, within the declared half-quanta (`$0.50` and
`0.05 pp`).

The on-demand formula workbook documented in
[`EXPERIMENT_E_WORKBOOK.md`](EXPERIMENT_E_WORKBOOK.md) independently reproduces
all 18 anchors from the primary-source/article inputs and live Excel formulas.
Its 18 anchors classify `REPRODUCED`; maximum raw absolute residuals are
`$0.4227` and `0.0364 pp`, with zero quantized residual. The workbook shares the
article-derived return/assumption source with Python, so it is an independent
calculation-engine check rather than independent evidence of the published
tables. It is generated transiently on demand under the ignored
`build/ern/part20_experiment_e/` default location; it is not a repository
deliverable, is not committed or published, and is not required for normal
project operation. Original workbooks remain unmodified and contain no
Experiment E data. The verification contract covers live formulas, fresh
headless recalculation, independent Decimal recurrence, provenance hashes,
mutation and input-sensitivity behavior, candidate failures, and ordering
invariance; it establishes calculation-engine consistency, not independent
evidence of the published tables.

The canonical audit executes the four Experiment E cases and accepts all 18
Table 01/05 anchors as `REPRODUCED` at display precision. No anchor value or
classification changed in this reconciliation. A review-only comparison path
remains available as a diagnostic but is not used for canonical classification.
Experiment E supports only the four prescribed cases and does not expose
arbitrary synthetic sequences through canonical dataset or CLI configuration.
See
[`DECISIONS.md`](DECISIONS.md#experiment-e-presets-remain-research-adapter-only)
for the settled product-scope exclusion and
[`DECISIONS.md`](DECISIONS.md#experiment-e-withdrawal-source-anchors-are-net-asset-funding-shares)
for the withdrawal-source decision.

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
market-data validation. Its current hardcoded analytical inputs have no
canonical dataset dependency, so canonical data regeneration does not require a
recheck. A future change to its inputs or approved scope may justify
reassessment.

Parts 49 B-F retain their pinned anchors and tolerances. Published chart values
are diagnostic evidence; do not promote visual estimates to exact oracles.

### Part 52 — Timing Leverage in Retirement

Canonical acceptance is the published-anchor fixed-parameter feasibility surface:

| Anchor | Retirement | Requirement |
|---|---|---|
| A2 | `1965-11` | Gross survival plus all three workbook feasibility conditions |
| A3 | `1965-11` | Gross survival plus all three workbook feasibility conditions |
| A10 | `1929-09` | Gross survival plus all three workbook feasibility conditions |

Published optimized WR/Borrow% values are Solver outputs. A test-only
reproduction in
`tests/integration/ern/test_part52_workbook_solver_reproduction.py` recovers
the workbook model: maximize `Calc!B12` (monthly consumption), equivalently WR
(`Calc!B11`), over WR and Borrow% (`Calc!B21`), subject to
`S32 >= 1000`, `S33 >= 250000`, `B29 <= 0.50`, and `B21 <= 1`. The workbook's
OFFSET base maps its effective cohort to `1965-10..1995-10` (360 withdrawal
months plus terminal valuation), one month before canonical `1965-11`; the
conventions are separate.

The deterministic scan-and-refine optimizer on the exact cached `Return Data`
fixture reproduces the recorded workbook optimum within `1e-6` for WR and
Borrow%:

- **Recorded workbook optimum** (source:
  `tests/integration/ern/test_part52_workbook_solver_reproduction.py`): WR
  `0.039083138465484564`, Borrow% `0.41077504950778576`, monthly consumption
  `3256.9282054570467`. This is the active workbook `Calc` point. It is not
  strictly feasible: terminal-net-worth shortfall is `0.22429620166` and
  maximum-LTV excess is `2.0153e-7`; residuals are reported independently rather
  than characterized as within Solver precision.

- **Strictly feasible scan-and-refine point** (source:
  `tests/functional/ern/test_part52_workbook_certified_adversarial_research.py`):
  WR `0.0390831346512`, Borrow% `0.4107749409173`. This is a distinct, strictly
  feasible point recovered by the scan-and-refine search; its monthly
  consumption is not pinned in the cited test source and is not reproduced here
  as a confirmed constant. The two points must not be treated as identical, and
  neither is silently substituted for the other.

This reproduces the recorded optimum; it does not replay GRG's iteration path or
prove global optimality. The scan-and-refine optimizer and GRG solver use
different search algorithms but share `part52_workbook_formula`; the optimizer is
not an independently implemented mathematical model, and no golden-section
oracle exists. Agreement does not independently validate workbook formula
transcription.

A test-only formula evaluator in
`tests/support/ern/part52_workbook_formula.py` evaluates the recovered workbook
formulas for the effective cohort without calling the production Part 52 kernel.
Recovered specification and cached active trajectory are in
`tests/fixtures/ern/part52_solver_workbook_spec.json` and
`tests/fixtures/ern/part52_solver_workbook_1965_10_trajectory.csv`. Workbook
constraints remain separate from implementation search assumptions: the workbook
has no lower bounds on WR or Borrow%, and Solver non-negativity is unchecked.

Phase D1 coverage exercises the deterministic `121 x 41` WR/Borrow grid over
the documented domain (`4,961` pairs), checking exact cash, debt, LTV, trigger,
and recurrence identities for all 361 rows plus supported response invariants.
It also covers `AB40` zero/negative-portfolio LTV fallback, invalid/missing and
synthetic evaluator cases, generalized initial-row flags under documented
`B23`/`B24` formulas, and optimizer regressions justified by existing
evaluators/fixtures. The full-grid test is marked slow and does not assert
global LTV monotonicity.

Recovered workbook-dependent D1 coverage extends the same evaluator and
fixtures using the verified original workbook. It recovers `M34`/`M35`/`M36`
model semantics (including cached `M35` monthly real rate and `M36=1` debt-rate
branch), `B25` values `1` through `4` with OFFSET-selected draw/repay columns,
nominal SPX drawdown and repayment from `Return Data` column `D`, SPX-TR and
real branches, portfolio draw/repay behavior, alternate solvency/on-track
formulas, terminal-row handling, and initial-row semantics including recovered
branches. Legacy `draw_threshold_hit` and `repay_signal` fields are
selected-branch aliases (`AP`/`AU`), not fixed `AN`/`AS` mappings. Specification,
trajectory, and input fixtures were regenerated from the verified workbook,
including appended `spx` input column and branch/solvency trajectory columns;
extraction validation replays workbook artifacts byte-for-byte. Active `B25=3`
trajectory and recorded optimum remain unchanged.

Recovered workbook evidence also includes a 1929-08..1959-08 cohort input
fixture, 1929 and 1965 case-study trajectory fixtures, cached scenario summary
blocks (`BE:BL` and `BP:BW`, eight scenarios each), and 1965 loan alternatives
(`CC:CE`, three alternatives). The evidence manifest
`tests/fixtures/ern/part52_solver_workbook_evidence.json` records source cells,
cached values, labels, complete case-study formula provenance (1,444 formula
cells per sheet: one normal formula and shared-formula master definitions with
dependent-cell ranges), cohort ranges, and Solver configuration. The independent
formula evaluator reproduces both 361-row case-study trajectories and the
supported formula rows (`10`, `12`, `13`, `14`, `15`, `16`, `17`, `18`, `26`,
`27`, and `29` where present) of all 19 recovered scenario summaries at their
recorded WR/Borrow% inputs within documented tolerances; row `27` is absent only
where the workbook scenario cell is blank. Baseline SWR (row `10`) reproduces
`Calc!B10` from the cumulative portfolio real-return series, and real IRR (row
`18`) reproduces `Calc!B18` with a Decimal Excel `RATE` solver. Scenario summary
reproduction is formula reproduction, not Solver optimization reproduction.

The manifest also records four unnamed historical Store Results summary blocks on
`Calc` rows `2:29` (`U:AC`, `AE:AM`, `AT:AW`, `AY:BB`; 26 columns). They are
classified `historical_cached_summary`, `unnamed`, `non_authoritative`, and
`not_a_solver_target`; their cached values, configuration inputs, and row
semantics are preserved with no summary-row formulas, no formula, defined-name,
or chart references to summary cells, and distinctness/non-match checks against
the 19 named scenarios. Only `U` and `V` fully reproduce all available formula rows
under the current test-only evaluator; the other 24 columns reproduce some rows
but diverge on others. Historical Store Results remain cached evidence only and
are not promoted to named scenarios, Solver targets, or current-model acceptance
targets.

The workbook evidences one active Solver target only: no additional Solver
defined names, objective cells, decision-variable bindings, constraints, or
starting points exist for the cached scenario blocks, loan alternatives, or
historical Store Results summaries. Exact Frontline GRG iteration-by-iteration
replay is not reproducible from available workbook evidence and is an accepted
limitation.

The corrected optimizer scans Borrow% on a configurable grid, including both
endpoints, groups consecutive growth-feasible samples into regions, refines
first/last observed transitions locally, then evaluates LTV feasibility at
region endpoints and all in-region samples. Disconnected growth/LTV regions
represented by the scan are preserved; largest feasible Borrow% across
intersections is selected. WR is scanned similarly and highest feasible bracket
refined with bisection. Default WR `[0, 0.06]` with `120` intervals
(step `0.0005`), Borrow% `[0, 1]` with `40` intervals (step `0.025`),
convergence `1e-10`, max `100` iterations per boundary.

Fixed-WR growth feasibility is not globally monotonic in Borrow%. At WR
`0.0463`, growth is feasible at Borrow% `0.975`/`0.98` but infeasible at
`0.99`/`1.0`; minimum net worth is `2339.8636497`, `1788.0791373`,
`684.5101125`, and `-419.0589123`. A region narrower than the scan interval or
a transition between adjacent samples can be missed; LTV upper-bound refinement
assumes no additional transition inside a locally observed bracket; WR
refinement assumes no isolated feasible pocket inside the final bracket. These
are bounded diagnostics, not global proofs.

Phase D2/B5 adds separate test-only interval evaluation and a deterministic
branch-and-bound optimizer in
`tests/support/ern/part52_workbook_interval_evaluator.py` and
`tests/support/ern/part52_workbook_certified_optimizer.py`, with objective,
decision variables, domain, and constraints as specified in
[`DECISIONS.md`](DECISIONS.md#part-52-certified-optimization). It supports all
recovered `B25=1, 2, 3, 4` branches and both `M36=0, 1` debt-rate modes. The
primary certified-validation cohort is the workbook-effective
`1965-10..1995-10`; the recovered `1929-08..1959-08` cohort remains
containment/branching evidence and is not a primary certified-optimization
cohort. The layer supplies outward-rounded interval containment, conservative
hulling across uncertain draw/repayment/solvency branches, exact-real
monthly-rate and twelfth-root enclosures, division-free LTV one-sided bounds,
deterministic box processing, strict pruning, and sound upper-bound accounting.
The weighted annual rate is enclosed by interval arithmetic before
monthly-rate conversion, so validation and branch evaluation share a sound
construction path.

The default configuration uses WR `[0, 0.06]`, Borrow% `[0, 1]`, tolerance
`1e-3`, budgets `256` nodes / `256` interval evaluations / `1024` scalar
evaluations, and `8` initial steps on each axis (a 9 x 9 grid of points). An
expanded WR upper bound `0.10` and tighter tolerance `1e-4` are approved only by
explicit configuration and do not change defaults. The configured domain is an
explicit implementation assumption, not a workbook or historical canonical
limit. Point verification uses degenerate point-interval evaluation and
consumes the interval-evaluation budget; scalar evaluation is candidate
discovery only. Inconclusive verification, root resource/precision exhaustion,
and containment failures are distinct non-certifying outcomes and are never
converted into infeasibility proofs. Statuses `CERTIFIED_GAP`, `UNRESOLVED`,
`CERTIFIED_UPPER_ONLY`, `CERTIFIED_INFEASIBLE`, `CONTAINMENT_FAILURE`, and
`UNSUPPORTED` follow the deterministic precedence and scope stated in
`DECISIONS.md`; `CERTIFIED_GAP` requires a verified incumbent,
`failed_evaluations == 0`, and gap within tolerance.

Under current default active validation, D2.2 returned `CERTIFIED_GAP` with
lower bound `0.0384375`, upper bound `0.039375`, gap `0.0009375`; a default-
budget `1e-4` run returned `CERTIFIED_GAP` with lower bound `0.0390234375`,
upper bound `0.039111328125`, gap `0.000087890625`. These are implementation
validation records, not general global-optimality claims. The scan-and-refine
production-kernel comparison uses the same bounded search structure over WR
`[0, 0.06]`/`Borrow% [0, 1]`; its coarse-grid regression asserts non-decrease
only at sampled Borrow% points, and its high-Borrow% regression preserves
`0.975`/`0.98`/`0.99`/`1.0` behavior at WR `0.0463`.

Fixture-based reproduction commands, required fixtures, expected results, and
the workbook-dependent extraction validation procedure are documented in
[`DEVELOPMENT.md`](DEVELOPMENT.md#7-part-52-solver-reproduction).

Full-universe results are diagnostics, not canonical acceptance:

| Universe | Cohorts | Role |
|---|---:|---|
| Historical market/CPI with observed FFR | 1,506 | Primary historical diagnostic |
| Workbook-native FFR sensitivity | 1,453 | Mandatory sensitivity |
| Distribution/projection | 1,739 | Projection-only diagnostic |
| Legacy terminal filter | 1,452 | Retired from eligibility policy |

There is no article- or workbook-defined complete Part 52 universe. Full-universe
reports must state layer and vintage, report 1,506 alongside 1,453 sensitivity,
and never present either as canonical acceptance. The approved expanded
certification scope (`B25=1..4`, `M36=0..1`, explicit expanded domains/tolerance,
one-sided LTV handling, point-interval verification, and the primary `1965-10`
validation cohort) is documented above and in `DECISIONS.md`. The exact global
optimum of the active instance is
[proved separately](#part-52-exact-global-optimum); no additional Solver target is
evidenced, and canonical acceptance does not require it.

### Part 52 Exact Global Optimum

For the active workbook instance (`1965-10..1995-10`, `B25=3`, `M36=0`), an exact
rational certificate proves the global maximum withdrawal rate and that a single
point attains it:

| Quantity | Exact value, rounded |
|---|---|
| WR | `0.0390831346739855368935675` |
| Borrow% | `0.4107749398103372621942772` |
| Active constraints | terminal net worth; LTV after the action at `t=225` |

The result covers every real WR and every Borrow% up to 1, which is the workbook's
literal Solver domain: it needs no WR cap and no lower bounds. The proof has four
steps:

1. Dividing by WR makes every constraint `WR * load(Borrow%) <= 1`. Draw and
   repay months depend only on market data, so they are fixed.
2. Each load is affine in Borrow% between the points where normalized debt equals
   one month of consumption at a repay month. These points split `[0, 1]` into 48
   closed cells.
3. In each cell, a convex combination of at most two loads is at least `1/WR` at
   both ends, and therefore throughout. Outside the optimal point, some load is
   strictly greater.
4. With negative Borrow%, debt is never positive and no repayment occurs. The
   terminal net-worth load is then affine and decreasing, so every such point
   admits only a lower WR.

The recorded workbook point has a higher WR (`0.039083138465484564`) because it
slightly violates two constraints. The arithmetic is exact over the recovered decimal
strings, not over Excel's binary doubles. The solver and checker are
`tests/support/ern/part52_workbook_exact_optimizer.py`; see
[D042](DECISIONS.md#d042-exact-global-optimum-of-the-recovered-part-52-instance) for the scope limits.

### Part 52 GRG-Style Solver Reproduction

A deterministic GRG-style solver with full iteration tracing is implemented in
`tests/support/ern/part52_workbook_grg_solver.py`. It uses the Solver settings
recovered from the workbook's hidden defined names:

| Setting | Recovered Value |
|---|---|
| Engine | GRG Nonlinear (code 1) |
| Objective | Maximize `Calc!B12` (monthly consumption = B5 × B11 / 12) |
| Decision variables | `Calc!B11` (WR), `Calc!B21` (Borrow%) |
| Convergence | `0.0001` (`solver_cvg`) |
| Constraint precision | `1e-06` (`solver_pre`) |
| Assume non-negative | Unchecked (code 2) |
| Automatic scaling | Enabled (`solver_scl = 1`) |
| Max iterations | Unbounded (`solver_itr = 2147483647`) |
| Unique constraints | 6 (8 stored, 2 duplicates) |

Recovered `convergence`, automatic-scaling, and unbounded-iteration settings
are retained as configuration evidence. This implementation's KKT and failure
statuses, finite-difference scale, practical `max_iterations` safety budget,
normalized active-tolerance/domain choices, and objective-improvement tolerance
are deterministic implementation choices, not claims to replicate Frontline's
convergence or scaling semantics.

The solver reproduces the recorded workbook optimum within documented tolerances
(WR `1e-06`, Borrow% `1e-06`, monthly consumption `1e-03`) from its default
configuration and from materially different feasible starts (including zero,
moderate, and high Borrow% away from the recorded point), returning a strictly
feasible point. The requested high start `(WR=0.05, Borrow%=0.8)` is infeasible
and is explicitly repaired to `(0.03, 0.8)` before iteration 0; the high
feasible-start case uses `(0.03, 0.8)`. It traces every iteration for
comparison with the original Solver run.

Active-constraint classification uses the per-constraint normalized residual
`|slack| / max(|limit|, |evaluated value|, floor)`, with floor `$1` for monetary
constraints and `1e-6` for dimensionless ratios. This handles zero, near-zero,
and badly scaled limits safely. The dimensionless implementation setting
`active_tolerance` is supported for `0 < active_tolerance <= 1e-3` and exercised
through `1e-12`; it is not recovered from the workbook.

Strict feasibility requires all raw constraint slacks to be nonnegative and is
checked separately from approximate activity. The KKT certificate covers every
explicit inequality: the four recovered workbook constraints (`min_net_worth`,
`terminal_net_worth`, `max_ltv`, and `borrow_pct`, which is the Borrow% upper
bound) plus the WR lower/upper bounds and Borrow% lower bound. KKT certification
requires strict feasibility, active normalized residuals no larger than
`min(active_tolerance, 1e-9)`, nonnegative-multiplier stationarity on a
numerically independent subset of active finite-difference gradients, and
explicit dual feasibility and complementary slackness. Stationarity uses a
fixed relative residual tolerance of `1e-9` independent of
`active_tolerance`; dual feasibility uses `1e-12`; complementary slackness uses
the scale-aware relative residual
`max_i |mu_i * slack_i| / max(1, |mu_i| * constraint_scale_i) <= 1e-12` over
all inequalities, with per-inequality raw products reported for diagnostics.
Equality correction may propose a near-boundary equality using the floor
`max(active_tolerance, 1e-9)`; the constraint is not classified active in the
trace/certificate unless its residual meets `active_tolerance`, and a proposal
is accepted only when the full evaluator confirms strict feasibility and
objective improvement.

`precision` is a local implementation parameter with multiple roles: it scales
the objective-improvement floor `max(1e-12, precision * min_step)`, sets the
candidate-direction floor `precision * max(1, ||grad_f||)`, and participates in
the line-search minimum-step threshold (`max_step <= precision`, with
`max_step <= min_step` checked separately). These roles are not claims about
Frontline Systems' recovered precision semantics. Central finite-difference
gradients use `gradient_step`: the linear WR-only objective derivative is
stable apart from Decimal cancellation. Constraint outputs are path-dependent
and piecewise; at the tested canonical point, large selected steps changed
piecewise envelope choices such as the month attaining maximum LTV without
changing discrete draw, repayment, or on-track branch flags, and tiny selected
steps lost precision through Decimal rounding. Discrete solvency-branch
switching is tested separately during `B25=4` restoration. On the tested
canonical point, selected steps `1e-6` through `1e-10` and `1e-12` stayed
within the characterized constraint-gradient reference deviation, whereas
selected steps `1e-5` through `1e-2` exceeded it. These are point-specific test
values, not universal step-size guarantees.

The backtracking line search re-evaluates the full formula model, restores
feasibility by conservatively reducing WR for infeasible trials, and uses the
separate objective-improvement tolerance
`max(1e-12, precision * min_step)`. Restoration loops and re-evaluates
constraints after each correction; a deterministic canonical trial exercises a
second correction driven by a tiny residual under exact nonnegative
feasibility checking, which is not evidence of substantial curved correction.
Accepted points are freshly evaluated for strict feasibility and objective
improvement. A deterministic `B25=4`/`M36=1` restoration crossing a solvency
predicate recomputes `on_track`, `portfolio_draw_flag`, `draw_flag`, and
repayment flags from the restored point rather than reusing trial data.
Under the default configuration, recovered `B25=4` with `M36=0` and `M36=1`
terminates `restoration_failed` while preserving the last accepted strictly
feasible iterate and never certifying KKT; this is a characterized limitation,
not a claim about all branches or a new workbook target, and does not alter the
separate certified optimization scope for all `B25=1..4`/`M36=0..1`.

Termination statuses are distinct: only `kkt_certified` sets `converged=True`;
`approximate_stationary`, `line_search_failed`, `restoration_failed`,
`infeasible_trial`, `minimum_step`, `iteration_budget_exhausted`, and
`infeasible_start` are non-KKT outcomes and never imply optimality. Empty
failure classification yields `approximate_stationary`; `inconclusive` is
reserved for incomplete/default result objects and is not returned by a current
solver path. These numerical methods and statuses are implementation choices,
not recovered Frontline internals.

The integration tests exercise finite-difference step sensitivity,
`precision`/`min_step`/objective-floor/direction-floor/line-search
interactions, false-KKT counterexamples with feasible improving directions,
active-tolerance sensitivity (`1e-6`, `1e-10`, `1e-12`) including stationarity
independence from `active_tolerance`, explicit complementary slackness and
variable-bound multipliers, restoration exact-feasibility rechecking and
fresh evaluation, discrete solvency-branch switching, naturally occurring
default `B25=4` restoration failures, failed restoration, failed line search,
minimum-step and iteration-budget exits, infeasible starts including repair of
the requested high start, and requested-versus-repaired start coordinates.
Finite-difference gradients, WR-only restoration, and the tested tolerances are
validated for the active workbook model and synthetic edge cases, not proved
universal.

Exact iteration-by-iteration replay of Frontline Systems' proprietary GRG
implementation is **not possible** from available evidence:

1. The workbook stores only cached values at convergence; Excel Solver does not
   write an iteration trail to the file.
2. The Solver starting point (initial values of B11 and B21 before optimization)
   is not recorded anywhere in the workbook or repository.
3. Frontline Systems' GRG internals (scaling application, active-set
   management, line-search details, precision interaction with automatic
   scaling) are proprietary and not publicly documented.

The recovered specification records `solver_precision_interpretation` as
`unknown` for this reason. The GRG-style solver deterministically reproduces
the recorded workbook optimum within documented tolerances from the default
start and tested materially different feasible starts, using the recovered
settings; this is result reproduction, not exact Frontline GRG iteration replay
and not a proof of global optimality. Tests live in
`tests/integration/ern/test_part52_workbook_grg_replay.py`.

Exact Frontline GRG iteration-by-iteration replay is not reproducible from
available workbook evidence and is an accepted limitation, not an actionable
TODO task. The approved expanded certification scope and AF35 interval
construction are documented in `DECISIONS.md`. The
[exact global optimum](#part-52-exact-global-optimum) is proved separately.
Canonical acceptance does not require it.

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
  cross-references, warm-up values are already pinned, and remaining article
  figures are aggregate or qualitative.
- **Part 3 CAPE vintage sensitivity**: the archived 2016 Shiller snapshot
  changes no simulation outcomes and at most `0.28` percentage points of any
  published anchor; all six remain within 1 point. The exact 2016 vintage and
  the pre-1881 workbook CAPE values remain historical provenance limitations.
- **Part 19/20 CAPE vintage sensitivity**: recovered 2017 publication-time
  Shiller snapshots (`2017-08-21` and `2017-10-13`) select 415 HIGH-CAPE
  cohorts versus 416 canonical (19 cohort-membership changes). Replacing only
  CAPE shifts Experiment C failure rates by at most `0.28` pp and does not
  close the multi-point residual gaps (for example corrected published C02 is
  `26.5%`, versus canonical `21.15%` and recovered 2017 `21.20%`). With the
  article's `2017-07-01` historical cutoff, C02 becomes `26.68%` with canonical
  CAPE and `26.51%` with recovered 2017 CAPE; across the 25 Experiment C
  anchors the cutoff changes classifications from `8/0/17` to `10/2/13`
  (REPRODUCED/EXPLAINED/UNEXPLAINED), or `12/0/13` with recovered CAPE. The
  corrected 46-anchor historical baseline is `23/3/20`. Accepted closure
  classifies all 20 residual anchors as `UNATTRIBUTED` accepted unresolved
  limitations, downgrading the six former full-attribution proposals (C02, C08,
  C11, C12, C15, C23): exact matches require unestablished forward projection
  and CAPE-lag conventions, the author's Matlab code is not shared, and
  same-month CAPE diagnostics give HIGH counts `417/416` and displayed results
  `A03=3.47`, `C02=26.2`, `C08=11.5`, `C11=0.7`, `C12=13.9`, `C15=27.4`; see
  [`docs/DECISIONS.md`](DECISIONS.md#part-1920-residual-anchor-attribution-closure)
  and the closure ledger. The recovered fixture is research-only and does not
  replace canonical CAPE.
- **Part 42**: retired; structural/oracle coverage only.
- **Part 49.1**: analytical reconstruction, not canonical market-data
  validation; its hardcoded analytical inputs import no canonical dataset
  module and require no canonical-regeneration recheck under the current
  design.
- **Part 52**: canonical acceptance is the A2/A3/A10 published-anchor
  feasibility surface; full-universe reporting is diagnostic-only.
- **Part 52 Solver reproduction**: implemented as test-only deterministic
  formula evaluator, scan-and-refine optimizer, and GRG-style local solver. It
  reproduces the recorded workbook optimum but does not prove global optimality
  or replay GRG's iteration path. The approved certified-optimization expansion
  (`B25=1..4`, `M36=0..1`, explicit expanded domains/tolerance, and one-sided
  LTV/verification semantics) and AF35 interval construction and accepted
  limitations are documented in `DECISIONS.md`. A separate certificate proves the
  [exact global optimum](#part-52-exact-global-optimum) of the active instance. No
  additional Solver target is evidenced, historical Store Results summaries are
  non-authoritative cached evidence, and exact Frontline GRG iteration replay
  is an accepted limitation.

Frozen artifacts and their modification restrictions are listed in
[`DATASETS.md`](../DATASETS.md).
