# 003 - Persist policies without losing parameters

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** `ARCHITECTURE.md` section 13; Semantic Equivalence for Soft-Delete Restoration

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
**Blocked on planning.** How studies are persisted and which technologies are used
(SQLite included) is still to be planned, together with an architecture review, in a
separate session. Do not fix this card before that plan exists: it may replace the
schema, the codecs, or the storage engine.
