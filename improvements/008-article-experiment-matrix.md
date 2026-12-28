# 008 - List Every Experiment of the Eight Articles

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 010 to 012

## Motivation
The project aims to reproduce Parts 1, 2, 3, 19, 20, 42, 49, and 52 of the Early Retirement
Now series. No document lists every experiment of each article and the run that covers it,
so nobody can say whether the project meets its goal. One article may need several runs,
and one run may serve several articles.

Part 42 has never been compared with its published tables. The owner deleted the decision
that prevented it (D021): different data give different results in every article, and that is
a reason to classify a difference, not to skip the comparison.

## Proposal
Add a matrix to `docs/ERN_METHODOLOGY.md`, checked against the articles, including tables
published as images. For each experiment record its parameters, data cutoff, published
values, the run that covers it, and its test. Mark what an article does not state.

First inventory, taken from automatic summaries and still to be confirmed:

| Part | Experiments | Data cutoff |
|---|---|---|
| 1 | Success table (30 to 60 years); withdrawal rate per cohort, 80/20, 30 and 60 years | 2016-09 |
| 2 | Deterministic case; success table with five final targets; success by equity share; rate per cohort, 80/20, with depletion and preservation | Not stated; updated in 2023 |
| 3 | 4 % with targets 0 and 50 %; 3.5 % and 3.25 % with target 50 %; all by CAPE regime, 30 and 60 years | Not stated; its CAPE is of 2016-09 |
| 19 | Failure rates at 3.5 %; failsafe and percentile rates; sample active paths; market peaks and bottoms | 2017-07 |
| 20 | Ten-year case; rates at 60 and 30 years; failure rates from 3 to 4 %; final targets | Not stated |
| 42 | 30 and 50 years, with and without the extra year, contributions, and pension; failures by CAPE and distance from the peak | Not stated |
| 49 | Loan sizing; buy and hold 1925 to 1990; 1929 and 1965 cohorts | Not stated |
| 52 | 1929 and 1965 cohorts: loan spreads, triggers, repayment, optimization | Little effect: paths end in 1959 and 1995 |

Include the published tables of Part 42.

### When a run with debt fails

Decided by the owner on 2026-12-28 and recorded in
[D023](../docs/DECISIONS.md#maximum-ltv-and-debt-failure). Card 024 implements it, so that
Part 49 results change only once. This is the evidence.

**What the articles say**, read on 2026-12-28 in
[Part 49](https://earlyretirementnow.com/2021/11/16/leverage-in-retirement-swr-series-part-49/)
and [Part 52](https://earlyretirementnow.com/2022/03/21/timing-leverage-in-retirement-swr-series-part-52/):

- Debt above the portfolio is a failure, even if the portfolio recovers later. On the 1965
  cohort, whose loan passes the portfolio around months 180 to 200 and which ends with close to
  $4m: "You would have wiped out your portfolio and actually run out of money after only about
  15 years. And by the way, the subsequent recovery of the portfolio during the 1980s stock
  market rally is irrelevant."
- The calculation does not sell anything at a loan limit. The charts continue for 30 years after
  the crossing. The 93 % and 84 % ratios of the 1965 cohort are values at month 201 of a path
  that continues; they "would have likely triggered a margin call". They are not final
  values.
- The limit is a constraint on the plan: 75 % is an example from one broker in Part 49, and
  50 % is a bound for the solver in Part 52.

**What must change in the code:**

1. The maximum LTV defaults to 100 %. Today it has no default, and 100 % is rejected because
   the liquidation formula divides by `1 - ltv_limit` (`docs/DOMAIN.md`).
2. Exceeding it in any month marks the run as failed at the first such month. Without
   enforcement the path is still calculated to the end: the published charts and the month
   238 anchor of the 1929 cohort need the later months.
3. `ern_part49.yaml` sets 75 % without enforcing it. Under the new rule that would fail 142 runs,
   so it must use the default. `ern_part52.yaml` sets 50 % in the same way, and needs the same
   check. The 50 % bound of the Part 52 solver is separate and does not change.
4. `docs/ERN_METHODOLOGY.md` and `docs/DOMAIN.md` describe the new rule.

**Effect**, measured on 2026-12-28 by running the current kernels with a limit of 99.9999 %:

| Runs | Total | Failures now | With a 100 % maximum | With the 75 % limit enforced |
|---|---|---|---|---|
| Shipped Part 49 study | 10,434 | 3 | 32 | 142 |
| 3 % + 1 % loan, buy and hold, 1925 to 1990 | 4,752 | 3 | 12 | 30 |
| 4 % loan only, buy and hold, 1925 to 1990 | 4,752 | 0 | 272 | 973 |
| Shipped Part 52 study | 10,434 | 0 | 0 | Not measured |

- The article says that 3 % + 1 % "would have never failed". With 75 % equity, 1925 to 1990, the
  100 % maximum gives no failures; enforcing 75 % gives 2. The 12 failures have 100 % equity,
  a case the article does not show, and retire between April and September 1929.
- With the loan alone, the 1965 cohort crosses at months 189 to 200, and 1929 with 100 % equity
  at months 149 and 150 (3 % and 1.5 % interest). The article says 180 to 200, and 12 years.
- One case differs, September 1929 with 75 % equity and 3 % interest. It is in the
  [list of unexplained differences](../docs/UNEXPLAINED_DIFFERENCES.md).

## Risks
- Values read from an image or a chart are approximate. Mark them and do not treat them as exact.
- Published anchors must not change to match our results.

## Tests
- None: this card produces the list that the tests of 010 and 011 implement.

## Acceptance criteria
- [x] Every experiment of the eight articles has a row, or a written reason to leave it out
- [x] Every row names its run, its cutoff, and its test, or says that they are missing
- [x] Part 42 is compared with its published tables
- [x] The owner has decided when a run with debt fails, and D023 records it
- [x] Every difference without an explanation is in `docs/UNEXPLAINED_DIFFERENCES.md`

## Resolution
- The list is in [`docs/ERN_METHODOLOGY.md`](../docs/ERN_METHODOLOGY.md#4-article-experiments),
  read from the articles and their images, and the published tables are in
  `tests/fixtures/ern/article_published_tables.json`.
- `tools/ern/compare_published_tables.py` compares Parts 1, 2, 42, and 49 without the engine.
  Its results are in the methodology.
- The difference of Part 49 in September 1929 is explained. Those of Part 42 are new in
  `docs/UNEXPLAINED_DIFFERENCES.md`.
- The production errors found are in [026](026-one-more-year-returns.md) and
  [024](024-align-part49-debt-calculation.md). None is corrected here.
- The effect table above uses a portfolio that is not rebalanced and has no fee, unlike the
  article. Card 024 has the corrected one.
