# 028 - Charge the Fee in the Current-Data Studies of Parts 19 and 20

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** improvements 010, 027

## Motivation
`ern_part19.yaml` and `ern_part20.yaml` set no `expense_ratio`, so they charge nothing. The author
charges 0.05 % a year:

- Part 1: "We assume that the portfolio is subject to a 0.05% drag from fees".
- Part 20, author comment of 2019-05-22: "I use 0.05% p.a. as a weighted expense ratio for the
  stock/bond portfolio in all of my calculations here".
- Part 19, author comment of 2023-10-07: "I use index returns minus a 0.05% annual expense ratio".

The tables confirm it. Of the 1,138 withdrawal rates of fixed and passive strategies, with data to
2017-07, 939 (83 %) differ by at most 0.01 points with the fee, and 39 (3 %) without it.

The other studies and the research path of both parts already charge it.

## Proposal
Add `expense_ratio: 0.0005` to both files, and correct the evidence text in
`part20_aggregation.py` that calls the omission canonical.

## Risks
- It changes the results of both studies: withdrawal rates fall by about 0.03 points.

## Tests
- `test_article_data_studies.py` no longer needs the fee as an exception.

## Acceptance criteria
- [x] Both studies charge the fee
- [x] Automated test

## Resolution
Both studies charge the fee. `test_article_data_studies.py` checks it in every current and article
study, and compares Parts 19 and 20 without exceptions. The evidence text says that both sides charge it.
