# 010 - Test Every Article in Core

- **Status:** approved
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvement 011

## Motivation
The consumers are only ways in and out of Core. The end-to-end proof that an article is
reproduced belongs here once, and the other repositories need only unit and integration
tests.

`tests/functional/cli_harness.py` still drives the CLI binary, although no study test uses
it, and `AGENTS.md` and `docs/DEVELOPMENT.md` describe that use.

## Proposal
Implement the tests that the [list of experiments](../docs/ERN_METHODOLOGY.md#4-article-experiments)
marks as missing, through the public Core API, with the published values of
`tests/fixtures/ern/article_published_tables.json`. Classify each comparison as reproduced,
explained difference, or unexplained difference. The author rounds, so a difference of up to
0.01 points or $0.01 before rounding counts as reproduced. A table that shows fewer digits needs half
of its last digit instead. Add the unexplained ones to the
[temporary list](../docs/UNEXPLAINED_DIFFERENCES.md).

Correct the published values and cohorts that the tests of Parts 19 and 52 have wrong; that
list identifies them.

`ern_part20_e2e_audit.yaml` has 69 published values for experiments A to D, all equal to the
article, but the study of residual differences covers 46. Find out why, and classify all of them.

Part 52 has three cases that the engine cannot run: a trigger without repayment (3.84 % for
1965-11 and 4.53 % for 1929-09), the test of whether the portfolio is on track, and a loan at
a real 1.5 %. The Part 52 executor ignores `debt_interest_rate_is_real` without an error.

Remove the CLI harness and the rules that allow it. Run each study once and let every test
that needs its result read it.

## Risks
- The runs are heavy: keep the `RUN_ERN_E2E` gate and a memory limit, and run them alone.
- A shared result hides a failure if the tests change it. It must be read-only.

## Tests
- The study tests themselves.
- A contract test: no test in Core uses a consumer.

## Acceptance criteria
- [ ] Every experiment in the list has a test, or a written reason not to
- [ ] Core tests need no other repository
- [ ] The full run has a recorded result, time, and peak memory
