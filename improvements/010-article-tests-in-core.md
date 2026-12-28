# 010 - Test Every Article in Core

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 008, 009, 011, 012

## Motivation
The consumers are only ways in and out of Core. The end-to-end proof that an article is
reproduced belongs here once, and the other repositories need only unit and integration
tests.

`tests/functional/cli_harness.py` still drives the CLI binary, although no study test uses
it, and `AGENTS.md` and `docs/DEVELOPMENT.md` describe that use.

## Proposal
Implement the tests that the matrix of 008 lists, through the public Core API. Classify
each comparison as reproduced, explained difference, or unexplained difference. Add the
unexplained ones to the [temporary list](../docs/UNEXPLAINED_DIFFERENCES.md).

Remove the CLI harness and the rules that allow it. Run each study once and let every test
that needs its result read it.

## Risks
- The runs are heavy: keep the `RUN_ERN_E2E` gate and a memory limit, and run them alone.
- A shared result hides a failure if the tests change it. It must be read-only.

## Tests
- The study tests themselves.
- A contract test: no test in Core uses a consumer.

## Acceptance criteria
- [ ] Every row of the matrix has a test, or a written reason not to
- [ ] Core tests need no other repository
- [ ] The full run has a recorded result, time, and peak memory
