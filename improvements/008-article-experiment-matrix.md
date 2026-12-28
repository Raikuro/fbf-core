# 008 - List Every Experiment of the Eight Articles

- **Status:** approved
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

The owner decides this, because it changes results. The decision goes into
`docs/DECISIONS.md` (D023) before any code changes.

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
  that continues; they "would have likely triggered a margin call". D023 calls them terminal,
  which the article does not support.
- The limit is a constraint on the plan: 75 % is an example from one broker in Part 49, and
  50 % is a bound for the solver in Part 52.

**Recommendation:**

1. Debt above the portfolio in any month is a failure, with or without the loan limit. The
   failure month is the first one in which it happens.
2. Without enforcement, the path is still calculated to the end, but it stays a failure. The
   published charts and the month 238 anchor of the 1929 cohort need the later months.
3. The canonical Part 49 does not enforce the 75 % limit, as in `ern_part49.yaml`. D023 is
   rewritten to say so. Enforcement remains available as a stricter study.

**Effect**, measured on 2026-12-28 by running the current kernels with a limit of 99.9999 %:

| Runs | Total | Failures now | With the recommendation | With the 75 % limit enforced |
|---|---|---|---|---|
| Shipped Part 49 study | 10,434 | 3 | 32 | 142 |
| 3 % + 1 % loan, buy and hold, 1925 to 1990 | 4,752 | 3 | 12 | 30 |
| 4 % loan only, buy and hold, 1925 to 1990 | 4,752 | 0 | 272 | 973 |
| Shipped Part 52 study | 10,434 | 0 | 0 | Not measured |

- The article says that 3 % + 1 % "would have never failed". With 75 % equity, 1925 to 1990, the
  recommendation gives no failures; enforcing 75 % gives 2. The 12 failures have 100 % equity,
  a case the article does not show, and retire between April and September 1929.
- With the loan alone, the 1965 cohort crosses at months 189 to 200, and 1929 with 100 % equity
  at months 149 and 150 (3 % and 1.5 % interest). The article says 180 to 200, and 12 years.
- One case differs. For September 1929 with 75 % equity and 3 % interest, the article keeps
  $100,000 above the loan at its lowest point, month 238. Ours falls $10,730 below it at months
  236 and 237. Compounding the interest (card 024) leaves it $6,001 below, so that does not
  explain it: our portfolio is smaller. The article calls this case a margin call blowup too.

## Risks
- Values read from an image or a chart are approximate. Mark them and do not treat them as exact.
- Published anchors must not change to match our results.

## Tests
- None: this card produces the list that the tests of 010 and 011 implement.

## Acceptance criteria
- [ ] Every experiment of the eight articles has a row, or a written reason to leave it out
- [ ] Every row names its run, its cutoff, and its test, or says that they are missing
- [ ] Part 42 is compared with its published tables
- [ ] D023 and `examples/studies/ern_part49.yaml` agree on whether the canonical Part 49
      enforces the loan limit
- [ ] The owner has decided whether debt above the portfolio is always a failure, and the
      decision is recorded
- [ ] If it is, `test_experiment_f_historical_4pct_universe` expects the new failures, with the
      owner's approval, and the September 1929 difference is classified
