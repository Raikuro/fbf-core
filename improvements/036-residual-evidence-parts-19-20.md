# 036 - Decide whether the Evidence of the Parts 19 and 20 Residuals Stays

- **Status:** proposed
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-30
- **Related:** `docs/ERN_METHODOLOGY.md`, step 31 of the roadmap

## Motivation
The study of the differences in Parts 19 and 20 is closed, but its generated results and the code that rebuilds
them stay: four `tests/fixtures/ern/part1920_residual_*.json` files, about 660 KB; three modules in
`tests/support/ern/`, 3,382 lines; three tools in `tools/ern/`; and four test files. They check the evidence,
not the engine.

## Proposal
After step 31, keep the conclusions in `docs/ERN_METHODOLOGY.md` and delete the rest, or keep it with a reason.

## Risks
- Step 31 may need this evidence, so do not start before.
- Some of these tests may also check production code. Look at each one before deleting it.

## Tests
- Every test that checks production code stays, rewritten if it used the deleted code.

## Acceptance criteria
- [ ] The owner has decided
- [ ] Automated test, if production code loses a check
- [ ] The conclusions and their links in the documents are still correct
