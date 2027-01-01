# 061 - Part 49, Table 01, with the Monthly Rule

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2027-01-01

## Motivation

`tests/support/ern/part49_preliminary.py` calculates the loan of table 01 with continuous interest. It gives 16 of the 18 published
cells; the other two, $1,750,000 and $1,000,000 at 3 %, are 0.01 points away, and the test accepts that distance. With the rule that
reproduces the charts of the article, the draw first and then a monthly interest of `r / 12`, all 18 cells are equal.

Three smaller gaps of the review of the articles: `tests/support/ern/part20_market_first_counterfactual.py` and the evidence file that it writes
name a section of `docs/DECISIONS.md` that does not exist; no test compares the rates of Part 52 without a loan, 3.58 and 3.61 % (the independent
calculation gives 3.583 and 3.614 %); and two comments of `tests/fixtures/ern_part20_e2e_audit.yaml` speak of "non-dash cells", but the
table of the article has no dashes: the audit leaves out 40.0 and 37.6 (75 and 80 % fixed, 4 %, 60 years).

## Proposal

Use the monthly rule, and ask for the two published decimals without tolerance. Add a test for the two rates of Part 52. Correct the comments and the name of the source.

## Risks

- It changes a fixture's comments and how published values are checked, which needs the owner's approval. No published value changes.

## Acceptance criteria

- [x] The 18 cells are equal after rounding, and the document says so
- [x] A test compares both rates of Part 52

## Resolution

The owner approved it on 2027-01-01. The audit leaves out a third cell of 60 years, 27.2 (60 to 100 %, 0.3 %, passive, 4 %), and its comment says so.
