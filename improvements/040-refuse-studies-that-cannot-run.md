# 040 - Refuse a Study That Cannot Run Before It Starts

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-30
- **Related:** `run_cohort_batch`, `open_study`

## Motivation
Some studies open without an error and fail in their first batch. `fbf-api` accepts them, and `fbf-ui` shows them as a
valid configuration with a preview. Verified on 2026-12-30:

- an `equity_allocation` of `1.5` fails with "must be a finite decimal within [0, 1]";
- a `FixedRealWithdrawalPolicy` with `frequency: annual` fails with `UnsupportedConfigurationError`.

## Proposal
`open_study` checks that the policies can be built and that an executor supports them, so the service refuses the
study with the same message and its clients need no change.

## Risks
- The check must not refuse a study that runs today, nor make opening a large study slow.
- `tests/integration/test_real_browser.py` of `fbf-ui` uses the annual withdrawal as the run that fails. It needs another
  way to make a run fail.

## Acceptance criteria
- [ ] Both studies are refused by `open_study`, and by `fbf-api` with 422
- [ ] The shipped studies still open and give the same figures
