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

Settle when a run with debt fails. Part 49 treats a portfolio worth less than its loan as
having run out of money. Our Part 49 study sets `ltv_enforcement: false`, and then debt above
the portfolio does not end a run. On 2026-12-28, 10,431 of its 10,434 runs succeeded, and 8 of
those ended owing more than the portfolio was worth. Only the final month was checked, so
more runs may cross that line earlier.

Recommendation: debt above the portfolio is always a failure, with or without the loan limit.
This changes results, so the owner decides it, and it is recorded in `docs/DECISIONS.md`
before any code changes.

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
