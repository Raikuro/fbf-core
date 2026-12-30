# 004 - Persist every planned-unit field

- **Status:** discarded
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** `ARCHITECTURE.md` section 13

## Motivation
`planned_units` has no columns for `interest_rate`, `interest_rate_schedule`, `ltv_limit`,
`ltv_enforcement`, `loan_draw_rate`, `expense_ratio`, or `debt_interest_rate_is_real`, so a
loaded plan silently returns their defaults. `load_execution_result` also rebuilds each
simulation context from the experiment's horizon and complete dataset, not the unit's.

Verified on 2026-12-28 with a Part 49 study with 1- and 2-year horizons: the first unit is
loaded without interest rate, loan draw, or LTV limit, and its context has horizon 25
instead of 13 and 40 snapshots instead of 13.

## Proposal
Store every field of `PlannedSimulationUnit`, or refuse to save the ones the schema does not
represent, as already happens with external cash-flow schedules. Rebuild contexts through the
same unit-to-context translation that execution uses.

## Risks
The schema changes, so existing databases must be regenerated.

## Tests
Round trip of a debt plan with fees, a rate schedule, and several horizons.

## Acceptance criteria
- [ ] Loaded plans and contexts equal the saved ones field for field
- [ ] Unsupported fields raise instead of being dropped
- [ ] Automated test
- [ ] Decision recorded, if a non-obvious choice was made

## Notes
**Do not fix on its own.** `fbf-api` stores the study definition instead of each unit. Close this
card with that work. If the owner rejects that plan, this defect still needs a fix.

## Resolution
Improvement 019 removed the code with this defect. `docs/DESIGN.md`, "Storage Belongs to the Consumer", says why Core stores nothing.
