# 003 - Persist policies without losing parameters

- **Status:** discarded
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** `ARCHITECTURE.md` section 13

## Motivation
`AllocationPolicyCodec` and `WithdrawalPolicyCodec` store one scalar. Every glidepath is
stored as `equity_allocation = "1.0"`, and a Part 52 policy keeps only its
`withdrawal_rate`, losing `borrow_pct` and `drawdown_threshold`.

Soft-delete restoration compares those stored values, so it can treat different studies
as equal. Verified on 2026-12-28: save a glidepath study (0.6 to 1.0, slope 0.004), delete
it logically, then save one with the same name and revision (0.3 to 0.5, slope 0.001). The
old experiment is restored instead of raising `DuplicateStudyError`.

## Proposal
Store the concrete policy type and all of its parameters, and compare them all on restoration.

## Risks
Stored policies change shape, so existing databases must be regenerated.

## Tests
Round trip of every production policy type, and the restoration case above.

## Acceptance criteria
- [ ] Every production policy round-trips field for field
- [ ] Restoring over a study with any different policy parameter is refused
- [ ] Automated test
- [ ] Decision recorded, if a non-obvious choice was made

## Notes
**Do not fix on its own.** `fbf-api` stores the study definition instead of each policy. Close this
card with that work. If the owner rejects that plan, this defect still needs a fix.

## Resolution
Improvement 019 removed the code with this defect. `docs/DESIGN.md`, "Storage Belongs to the Consumer", says why Core stores nothing.
