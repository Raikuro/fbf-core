# 049 - Refuse the Settings That a Study Would Ignore

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-31
- **Related:** 048, D052

## Motivation

`StudyConfiguration` accepts settings that the engine then ignores, so a study can give the results of another one. The
definition and its hash still show what the user wrote. Reproduced on 2026-12-31:

- **Debt lists with `configurations` or `experiments`.** `parameter_grid.py` never reads the lists `debt.borrow_pct`,
  `debt.drawdown_threshold`, and `debt.interest_rate` in those two modes, and the policy uses 0. Part 52 with
  `borrow_pct: [0.4108]` and the cohorts of 1965 to 1968 has a mean final wealth of 1,045,709; written with
  `configurations`, 572,128, which is the result without borrowing.
- **Misspelled names.** The root, `debt`, `cohorts`, `withdrawal_policy`, and `dataset.projection` accept unknown names:
  `expense_ratios`, `loan`, `debt.repay`, or `cohorts.start`. The study runs without the fee or the loan.
- **Settings of another kind of study, or contradictory ones.** Part 49 with a variable rate and
  `interest_rate_is_real: true` applies the nominal rate as real, which D052 forbids. With a variable rate, a list of
  fixed rates gives configurations with other names and equal results. Part 49 ignores `borrow_pct`,
  `drawdown_threshold`, `repays`, and `on_track`; Part 52 ignores `loan_draw_rate`.

No shipped study is affected.

## Proposal

In `StudyConfiguration`, refuse the lists in the first case, unknown names in every section, and the settings that the
withdrawal policy of the study does not use. Say which setting it is and why.

## Risks

Definitions already stored in `fbf-api` that have such a setting can no longer be opened. The service must say so clearly.

## Acceptance criteria

- [x] Each case above is refused, with a message that names the setting
- [x] Part 49 with only a variable rate is accepted
- [x] The outcomes of every shipped study are equal before and after
- [x] Automated test

## Resolution

Done on 2026-12-31, only with validation. The 19 studies of Core and the CLI keep their hash, so their results do not change.
A study with a fixed real or constant policy and any debt setting is refused too. `fbf-api` says which setting Core refuses when the
study of a stored run cannot be opened.
