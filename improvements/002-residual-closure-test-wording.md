# 002 - Reconcile the Part 19/20 Closure Test with the Decisions

- **Status:** done
- **Version:** 0.1
- **Priority:** high (suggested)
- **Created:** 2026-12-27 (found while adopting the workflow)
- **Related:** D017, D037

## Motivation

`main` (7de3afc) has one failing test:
`tests/unit/research/test_part1920_residual_validation_batch.py::test_accepted_closure_state_matches_ledger_docs_and_todo`.
It looks for the exact text `downgraded historical evidence` in
`docs/DECISIONS.md`. Commit dc7c099 changed that document, and the phrase is no
longer present on a single line.

The same test checks that a closed item is absent from `TODO.md`. Open work now
lives in `improvements/`, so that check no longer looks in the right place.

## Resolution

The decision's meaning had not changed; the phrase was only wrapped across two
lines. The test now normalizes whitespace before looking for it. The open-work
check covers both `TODO.md` and every card in `improvements/`.

## Acceptance criteria

- [x] The test passes and still checks the accepted closure state.
- [x] The open-work check covers `improvements/`.
