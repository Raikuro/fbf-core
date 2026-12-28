# 021 - Review the Decisions of the Three Repositories

- **Status:** done
- **Version:** unassigned
- **Priority:** high
- **Created:** 2026-12-28
- **Related:** improvements 013, 014, 017, 018, 022

## Motivation
Some decisions no longer make sense. They describe code that does not exist, forbid work
that the project needs, or record the history of an investigation. Agents obey them, so an
obsolete decision stops useful work. D021 was one of them, and the owner deleted it.

## Proposal
The owner approved these proposals on 2026-12-28, with one general rule: no decision may refer
to something that no longer exists. Decisions that are not listed stay as they are.

### fbf-core

| Decision | Finding | Proposal |
|---|---|---|
| D001 | Tied to the current SQLite storage | Replace with 014 |
| D004, D010 | D004 says that the Cartesian product is the only way; D010 adds another | Join them |
| D005, D036 | They reject parallel execution, but `fbf-api` will have several workers | Limit them to one Core call |
| D007 | "Frozen" semantics discourage cleaning and correction | Delete. State only that a change in results needs approval and evidence |
| D008 | "A discrepancy is a defect" is true for our oracles, not for published values | Say so |
| D012 to D014, D020, D022 | Article methodology, not decisions | Move to `docs/ERN_METHODOLOGY.md` |
| D015, D038 | They are about the spreadsheets | Resolve with 013 |
| D016 to D019, D024, D029 | Each explains why some results differ from the published ones, or forbids looking again | Replace with one rule: differences are expected, and each is classified with its evidence |
| D023 | It says that the canonical Part 49 enforces the loan limit, but `examples/studies/ern_part49.yaml` does not enforce it and calls that canonical | Decide with 008 |
| D022, D023, D026, D027 | They describe pipeline steps, such as `LoanRepaymentStep`, that no longer exist | Keep the monthly order and delete the steps |
| D030 to D033, D042 | Five records for optimizers that only tests use | Delete with 023 |
| D034 | It protects `SimulationState`, which no production code uses | Delete with 022 |

### fbf-cli

| Decision | Finding | Proposal |
|---|---|---|
| D002 | It describes storage in the CLI | Delete when the CLI uses `fbf-api` |

### fbf-ui

| Decision | Finding | Proposal |
|---|---|---|
| ADR 002 | The UI depends directly on Core | Rewrite: it depends on `fbf-api` |
| ADR 003, ADR 005 | They include a local SQLite database | Rewrite |
| ADR 006 | It says that data have no identity, against 014 | Rewrite |
| D011 | It keeps results in the memory of the server | Rewrite with improvement 007 of `fbf-ui` |

Decisions that depend on new code change together with that code, not before.

Check the prohibitions outside the decisions too: `AGENTS.md`, the rejected approaches of
`docs/DESIGN.md`, and the frozen files of `DATASETS.md`.

## Risks
- A prohibition may hide a real reason. Read its evidence before deleting it.
- Methodology that moves must not lose its sources.

## Tests
- Links between documents still work.

## Acceptance criteria
- [x] Every row is applied, or waits for the improvement that it names
- [x] No decision names code that does not exist
- [x] No two decisions contradict each other, or contradict an example study, except D023,
      which waits for 008

## Resolution
The rows that need new code are now acceptance criteria of the cards that bring it: 008
(D023), 013 (D015, D038), 014 (D001), 022 (D034), 023 (D030 to D033, D042), `fbf-cli` 008, and
`fbf-ui` 007.
