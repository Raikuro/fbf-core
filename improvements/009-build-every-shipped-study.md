# 009 - Build Every Shipped Study

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvement 008; fbf-cli improvement 005

## Motivation
Verified on 2026-12-28 with the studies in `examples/studies/`:

- `ern_part19.yaml` fails in `build_study_plan` with `KeyError: 'start_equity'`. Its
  `configurations` mix constant allocations and glidepaths. `_representative_policies`
  assumes that the first one is a glidepath, and `_make_policy_resolver` assumes
  that all of them are.
- Part 3 needs a cohort manifest that is not distributed, so a consumer cannot build it
  from the data directory.

`ern_grid.yaml` and `ern_part2.yaml` build in Core and fail only in the CLI. No test loads
`ern_part19.yaml`.

## Proposal
Support mixed configurations in the builder. Offer one public way to build any study from
its configuration, which builds the Part 3 manifest when needed. The study declares its
kind; no consumer guesses it from the withdrawal rates.

## Risks
- A new field in the study file is a public API change and needs a decision.

## Tests
- Every file in `examples/studies/` builds, with its expected number of units.
- A mixed configuration resolves each unit to the right policy.

## Acceptance criteria
- [x] The eight shipped studies build through one public Core function
- [x] No consumer needs to detect the kind of study
- [x] Automated test

## Notes
The representative policy exists only for persistence. Improvement 014 may remove it.

Resolution: no new field was needed. The Part 3 plan does not depend on the manifest, which
only groups results by CAPE regime (D043).
