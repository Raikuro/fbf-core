# 034 - Check the Horizons of Every Study

- **Status:** done
- **Version:** unassigned
- **Priority:** low
- **Created:** 2026-12-29
- **Related:** improvement 020

## Motivation
`horizon_years` and `cohort_horizon_years` are checked only when a study is read from YAML
(`_parse_horizon_years` in `src/fbf/core/study/builder.py`). A study that comes from
`StudyDefinition.from_text`, as every one that `fbf-api` receives, skips the check: `open_study` accepts
`horizon_years: [-1]`, and `run_cohort_batch` fails later with "horizon_months must be a positive integer".
`[0]` is accepted and simulates one month.

## Proposal
Make the check in `StudyConfiguration.__post_init__`, which every path uses, and remove it from the YAML reader.

## Risks
A test may build a configuration with a horizon that is not valid.

## Tests
Zero, negative, and empty horizons are rejected by `StudyDefinition.from_text` and by the YAML reader.

## Acceptance criteria
- [x] `fbf-api` answers 400 to such a study, instead of accepting a run that fails
- [x] Automated test

## Resolution
Approved by the owner on 2026-12-29. `StudyConfiguration.__post_init__` checks both horizons. `fbf-api` answers
400 `invalid_definition` and not 422, as with every definition that Core refuses while it reads it; 422 is for
a valid definition that cannot run.
