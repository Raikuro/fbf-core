# 006 - Move the Research Data and Fixtures out of the Repository

- **Status:** approved
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-28
- **Related:** `DATASETS.md`

## Motivation
The CSV series in `data/inputs/ern/` and the data fixtures in `tests/fixtures/ern/` are
third-party research data, not framework code. They stay in the repository for now
because studies and tests need them, but the owner wants them kept apart eventually.

## Proposal
Keep the data in a separate, versioned location, and let Core read it through the
existing `data_dir` parameter. Tests obtain a pinned version and check its hash.

Decide first where the data lives, who can access it, and which small synthetic
fixtures stay here so that unit tests need no download.

## Risks
- Tests must not depend on private data or on one developer's machine
  (`WORKFLOW.md`, section 3), so a new contributor needs a documented way to get the data.
- Files already committed stay in the Git history. Rewriting it needs the owner's
  explicit authorization.

## Tests
- Unit and contract tests pass in a checkout without the data.
- Study tests fail with a clear message, not a silent skip, when the data is missing or
  its hash differs.

## Acceptance criteria
- [ ] No third-party research series is tracked in this repository
- [ ] The data has a version and a hash, checked before use
- [ ] `DATASETS.md` explains how to obtain it
- [ ] Automated test
- [ ] Decision recorded, if a non-obvious choice was made
