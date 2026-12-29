# 032 - Apply the Withdrawal Frequency That a Study Declares

- **Status:** done
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-29
- **Related:** D001, D007

## Motivation
`_parse_withdrawal_section` in `src/fbf/core/study/builder.py` validates
`withdrawal_policy.frequency` and then discards it. `build_study_plan` uses its own
`withdrawal_frequency` argument, monthly by default, which no consumer passes. A study that
declares `annual` runs as monthly without any warning, and its definition says monthly.

No shipped study declares a frequency, so no published result is affected.

## Proposal
Store the frequency in `StudyConfiguration` and use it when building. Remove the separate argument,
so that a study has only one frequency. An executor that does not support annual withdrawals already
refuses them.

## Risks
- It changes the results of studies that declare `annual`, or makes them fail (D007).
- The stored definition changes, so it needs a new format version, unless 018 has stored nothing yet.

## Tests
- A study that declares `annual` builds annual policies, and the hash differs from the monthly one.

## Acceptance criteria
- [x] The declared frequency reaches every unit, or the study is refused
- [x] Automated test

## Resolution
`StudyConfiguration.withdrawal_frequency` is the only frequency of a study and reaches every unit, also
in the planners of Parts 3 and 42. No executor supports annual withdrawals with the policies that a
study can declare, so such a study is built as annual and refused when it runs. The format version
stays 1, because no definition has been stored yet.
