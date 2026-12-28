# 001 - General Global Optimality

- **Status:** done
- **Version:** 0.1
- **Priority:** not set
- **Created:** 2026-12-27 (migrated from `TODO.md`)
- **Related:** D033, D042

## Motivation

The existing certificate establishes conditional
epsilon-optimality only for the recovered `B25=1..4`/`M36=0..1` models,
configured domain, and reported tolerance. Finite grids, local refinement,
the current interval certificate, GRG-style optimization, and bounded-domain
evidence do not establish general global optimality beyond that scope.

Source: [`docs/DECISIONS.md`](../docs/DECISIONS.md#part-52-certified-optimization);
[`docs/ERN_METHODOLOGY.md`](../docs/ERN_METHODOLOGY.md#part-52--timing-leverage-in-retirement).

## Proposal

Define the mathematical model, scope, and explicit
assumptions, then produce either a formal global-optimality proof or a
verified globally valid exhaustive method. Numerical sampling alone is
insufficient. Research may proceed independently of the Part 52 milestone
sequence, but production integration is not implied.

## Risks

Approve the research scope and acceptance criteria before making a
global-optimality claim. Do not promote bounded or scope-limited evidence to
a general claim.

## Tests

To be defined with the research scope. Numerical sampling alone is insufficient.

## Acceptance criteria

The formal argument or exhaustive method is verified
and independently reviewed for the defined scope, or a decision explicitly
records that the objective is not pursued. Mark this card `done` or
`discarded` after the accepted outcome.

## Resolution

Scope: the instance frozen in `research/part52_global_optimality/stage0/`. A formal
exact certificate proves its unique global maximum over the workbook's whole Solver
domain. Other branches, debt modes, and cohorts are out of scope (D042).
