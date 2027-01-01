# 065 - Studies That Show What Parts 20, 42, 49, and 52 Conclude

- **Status:** in progress
- **Version:** 0.1
- **Priority:** medium
- **Created:** 2027-01-01
- **Related:** 064

## Motivation

The tests reproduce the eight articles, but whoever runs the shipped studies of these four parts does not see their
conclusion. All six cells of `ern_part52.yaml` succeed in every cohort. `ern_part49.yaml` has only the prudent case,
`ern_part20.yaml` has no fixed shares, and `ern_part42.yaml` has no retirement without delay.

## Proposal

Add studies, one for each question, and leave the existing ones as they are.

## Risks

More files. The pension makes four studies of Part 42 slow: see [066](066-slow-studies-with-a-pension.md).

## Acceptance criteria

- [ ] Each conclusion can be seen by running shipped studies
- [ ] `test_article_behaviour_studies.py` compares them with the published values
- [ ] The methodology says which study shows each experiment
