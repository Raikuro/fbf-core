# 059 - One Place for Each Rule of a Study

- **Status:** approved
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-31
- **Related:** 054

## Motivation

Rules written twice, where changing one place alone gives a wrong result without an error:

- The defaults of the projection are in `datasets/ern.py:69-73` and in `study/configuration.py:174,256,262,268,274`. A study with a
  `dataset` section uses one, and a study without it the other.
- The list of the 13 debt settings is in `configuration.py:563-596` and `builder.py:204-232`. A new one that is added only to the
  first would be ignored in studies with one more year.
- The 101 rates of a search are in `optimize_command.py:16` of the CLI and `optimization_service.py:135-137` of the UI.
- The value of a portfolio and its share of equity are calculated in `trajectories.py:180-194` of `fbf-api`, whose rule 3 forbids
  financial calculation, and also in Core.
- `study_yaml.py:41-188` of the UI is the inverse of `StudyConfiguration.from_mapping`, so each new setting needs both.
- `configuration.py` repeats each field in five classes that exist only to be unpacked, and many checks in the parser and in
  `__post_init__`.

## Proposal

One place for each, in Core: the defaults of `ProjectionConfig`, one list of debt settings, one constant with the rates, two
values of `MonthlyResult`, and `StudyConfiguration.to_mapping()`. Delete the copies of the checks in the parser; those of
`__post_init__` stay, because `from_text` does not use the parser.

## Risks

- The text of some errors changes.
- The sum of a portfolio must keep its order, or digits can change (D007).
- If the clients stop using Core (`fbf-api` 014), the rates of a search belong to the service instead.

## Acceptance criteria

- [ ] Each rule of the list has one place
- [ ] The definitions and hashes of every shipped study are equal before and after
