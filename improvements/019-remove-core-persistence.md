# 019 - Remove SQLite Persistence from Core

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-28
- **Related:** improvements 003 to 005; fbf-cli improvement 008; fbf-ui improvement 007

## Motivation
Once the consumers use `fbf-api`, which stores the runs, the persistence layer of Core has no user. Its repository is
one file of 3,047 lines, with the duplicated code that `HANDOFF.md` lists.

## Proposal
Remove `fbf.core.persistence` once no consumer imports it, and update the API tiers,
`ARCHITECTURE.md`, and `docs/DESIGN.md`. Close 003 to 005 at the same time.

## Risks
- It breaks the public API and needs a minor version.
- People who use Core as a library lose storage. They keep the study definition of 014, which is plain text.

## Tests
- The contract tests of the public API.

## Acceptance criteria
- [x] No repository imports `fbf.core.persistence`
- [x] Cards 003 to 005 are closed with a reason

## Resolution
Removed `fbf.core.persistence`, its tests, `PersistenceError`, and `DuplicateStudyError`. The version
stays at `0.1.0.dev0` until the owner releases 0.1.0 (D040).
