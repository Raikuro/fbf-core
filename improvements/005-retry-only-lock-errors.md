# 005 - Retry only SQLite lock errors

- **Status:** approved
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-28
- **Related:** `ARCHITECTURE.md` section 13; Semantic Equivalence for Soft-Delete Restoration

## Motivation
`SQLiteRepository._retry_on_lock` repeats the operation after any
`sqlite3.OperationalError`. Verified on 2026-12-28: a `no such table` error runs the
operation five times before it is raised.

## Proposal
Raise immediately when the error is not a lock.

## Risks
None known.

## Tests
One call for a non-lock error; retries for a lock error.

## Acceptance criteria
- [ ] A non-lock error is raised after one attempt
- [ ] Lock errors are still retried
- [ ] Automated test
- [ ] Decision recorded, if a non-obvious choice was made

## Notes
**Blocked on planning.** How studies are persisted and which technologies are used
(SQLite included) is still to be planned, together with an architecture review, in a
separate session. Do not fix this card before that plan exists: it may replace the
schema, the codecs, or the storage engine.
