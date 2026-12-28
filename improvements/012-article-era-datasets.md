# 012 - Run Each Article with the Data of Its Time

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvement 010; `DATASETS.md`

## Motivation
The articles used the data available when they were written. With current data, some of our
results differ for that reason alone. The loader already accepts a historical cutoff and
forward assumptions, but only Part 3 has a configuration that uses them.

A cutoff does not restore the original data, because later revisions also changed past
values. In Parts 19 and 20, cutting at 2017-07 reduces the unexplained differences from 20
to 16 of 46 values.

## Proposal
Give each article a configuration with its cutoff and forward assumptions, next to the
current-data one. Where the article states no cutoff, choose one, give the reason, and test
how much the result depends on it.

Report the difference caused by the cutoff separately from the remaining one.

What each article states is in the
[list of experiments](../docs/ERN_METHODOLOGY.md#data-cutoff-and-future-returns). Parts 19 and
20 do not give their future returns: in the 60-year failure rates checked, the published values lie
between those with the returns of Part 1 and those of Part 42, and neither fits.

## Risks
- Do not tune the cutoff to match the published values.
- Do not present truncated data as the original data.

## Tests
- Each article configuration loads no historical observation after its cutoff.
- Published values are compared with the article-era run.

## Acceptance criteria
- [ ] Each article has a configuration, or a note that the cutoff does not affect it
- [ ] Each assumed cutoff is recorded as an assumption
- [ ] Automated test
