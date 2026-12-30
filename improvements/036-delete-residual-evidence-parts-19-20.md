# 036 - Delete the Evidence of the Parts 19 and 20 Residuals

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-30
- **Related:** `docs/ERN_METHODOLOGY.md`

## Motivation
The study of the differences in Parts 19 and 20 is closed, but its generated results and the code that rebuilds
them stay: four `tests/fixtures/ern/part1920_residual_*.json` files, about 660 KB; three modules in
`tests/support/ern/`, 3,382 lines; three tools in `tools/ern/`; and four test files. They check the evidence,
not the engine.

## Proposal
Keep the conclusions in `docs/ERN_METHODOLOGY.md` and delete the rest.

## Risks
- Card 038 may want to look at this evidence. Git keeps it.
- Some of these tests may also check production code. Look at each one before deleting it.

## Tests
- Every test that checks production code stays, rewritten if it used the deleted code.

## Acceptance criteria
- [x] The generated results, their modules, tools, and tests are deleted
- [x] Automated test, if production code loses a check
- [x] The conclusions and their links in the documents are still correct

## Resolution
14 files deleted. The four test files executed no line of `src/` that the remaining tests do not execute, so no test had
to be rewritten. The counterfactual of the order of withdrawal and the CAPE of 2017 stay, because other code uses them.
