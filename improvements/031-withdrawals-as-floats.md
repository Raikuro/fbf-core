# 031 - Do Not Convert Withdrawals Month by Month

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-29
- **Related:** D005, D045

## Motivation
`path_drawdown` converts the `Decimal` withdrawal of every month to `float`, although most paths
withdraw the same amount every month and the kernels already work with floats. It takes about 121
microseconds for a path of 721 months, while the whole drawdown takes 23. From the number of
paths, that is about 30 % of the time of a rate search and 20 % of a constant study.

## Proposal
Give the drawdown its flows as a float array, and create the `Decimal` amounts only for a
requested timeline. Measure first which families gain.

## Risks
A float calculated in another way than `float(Decimal)` could change the last digits. Escalating
and nominal withdrawals calculate their amounts in `Decimal`, so they may have to stay as they are.

## Tests
- Equal results, without tolerance, with and without timelines, for every family.

## Acceptance criteria
- [ ] The results do not change
- [ ] Time before and after is recorded in D005, and D045 is checked again
- [ ] Automated test
