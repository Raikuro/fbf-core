# 031 - Do Not Convert Withdrawals Month by Month

- **Status:** done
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
- [x] The results do not change
- [x] Time before and after is recorded in D005, and D045 is checked again
- [x] Automated test

## Resolution
Each path holds its flows as floats, next to the `Decimal` amounts of the timeline. Those amounts are
still created without a timeline, because repeating one object costs 2 microseconds; the cost was the
conversion. A rate search takes half the time, a constant or glidepath study 28 % less, and the debt
studies 12 to 21 % less. D045 does not change. Nominal withdrawals and external cash flows keep
the conversion.
