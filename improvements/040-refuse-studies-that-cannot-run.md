# 040 - Refuse a Study That the Engine Does Not Support Before It Starts

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** 041, 042, `open_study`, `run_cohort_batch`

## Motivation
Some studies open without an error and fail in their first batch. `fbf-api` accepts them, and `fbf-ui` shows them as a
valid configuration with a preview. Verified on 2026-12-30 with an `equity_allocation` of `1.5` and with a
`FixedRealWithdrawalPolicy` with `frequency: annual`.

Both make financial sense, and cards 041 and 042 add them. Until then, and for any other combination without an executor,
the user must know it before the run.

## Proposal
`open_study` checks that the policies can be built and that an executor supports them. The message says that the engine
does not support the combination yet, not that the study is wrong. The service refuses the study with that message, and
its clients need no change.

## Risks
- The check must not refuse a study that runs today, nor make opening a large study slow.
- `tests/integration/test_real_browser.py` of `fbf-ui` uses the annual withdrawal as the run that fails. It needs another
  way to make a run fail.

## Acceptance criteria
- [x] `open_study` refuses every combination without an executor, and `fbf-api` answers 422 with its message
- [x] The shipped studies still open and give the same figures

## Resolution
`open_study` resolves the policies of every configuration and selects the executor with the plan of the first cohort. It
takes about 0.2 s with 10,000 configurations. The run that fails in `fbf-ui` now loses a data file.
