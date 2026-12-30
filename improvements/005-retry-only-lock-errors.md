# 005 - Retry only SQLite lock errors

- **Status:** discarded
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-28
- **Related:** `ARCHITECTURE.md` section 13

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
**Do not fix on its own.** Improvement 019 removes this code. Close this
card with that work. If the owner rejects that plan, this defect still needs a fix.

## Resolution
Improvement 019 removed the code with this defect. `docs/DESIGN.md`, "Storage Belongs to the Consumer", says why Core stores nothing.
