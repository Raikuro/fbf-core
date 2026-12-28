# 028 - Charge the Fee in the Current-Data Studies of Parts 19 and 20

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** `docs/ERN_METHODOLOGY.md`

## Motivation
`ern_part19.yaml` and `ern_part20.yaml` set no `expense_ratio`, so they charge nothing. The
articles charge 0.05 % a year, and so do the other studies and the research path of both parts.

## Proposal
Add `expense_ratio: 0.0005` to both files, and correct the evidence text in
`part20_aggregation.py` that calls the omission canonical.

## Risks
- It changes the results of both studies.

## Tests
- `test_article_data_studies.py` no longer needs the fee as an exception.

## Acceptance criteria
- [ ] Both studies charge the fee
- [ ] Automated test
