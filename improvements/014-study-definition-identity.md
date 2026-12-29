# 014 - Define a Study That Can Be Stored and Repeated

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 003, 004; D043; D001

## Motivation
Today persistence stores a planned study piece by piece and loses data (003, 004). Three
more gaps were verified on 2026-12-28:

- The experiment stores only the first policy of a grid, so grids that differ in the rest
  can be treated as equal, even with lossless codecs.
- `dataset_identifier` is always null: a stored result does not say which data produced it.
- After a failed run, saving again with the same name and revision raises
  `DuplicateStudyError`, so the run cannot be repeated.

## Proposal
Define a versioned study definition that serializes completely and rebuilds the same plan.
Store that instead of the plan. Separate three things:

- the study: the definition and its hash;
- the inputs: the hash of the datasets and the Core version;
- the run: a UUID. One study may have many runs.

Refuse to store what the definition cannot represent, such as a cohort filter function.

## Risks
- Plans built in code, such as Part 42, need a serializable form.
- The same definition may give other results in another Core version, so the version belongs to the run.

## Tests
- Every shipped study: definition to text, back, and to an identical plan.
- A change in any parameter or data file changes the corresponding hash.

## Acceptance criteria
- [x] Every article study round-trips and rebuilds the same plan
- [x] A result identifies its definition, data, and Core version
- [x] Automated test
- [x] Decision recorded; it replaces D001, which is tied to the SQLite storage

## Resolution
`StudyDefinition` and the `provenance` of each result, as D001 describes. The study configuration can
now declare Social Security and the length of the OMY period, so every Part 42 scenario has a stored
form. The run UUID and the storage belong to 017 and 018.
