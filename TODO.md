# TODO

This is the canonical register of unfinished technical work that is still
intended. It may include deferred, conditional, or partially completed
obligations that remain intended future work. Completed tasks, cancelled or
superseded work, accepted limitations that require no further action, and
historical progress reports are not retained here.

Each item records its source, current limitation, prerequisites, and closure
criteria. An item is closed only when its stated deliverables and acceptance
criteria are met, validated, and reviewed or accepted. Cancellation is not
completion: record the decision and rationale in
[`docs/DECISIONS.md`](docs/DECISIONS.md), then remove the item. Permanent
non-goals and accepted limitations belong in `docs/DECISIONS.md`,
`docs/DESIGN.md`, or `DATASETS.md`, not here.

## General global optimality

- Status: Unresolved separate research track; not part of the Part 52
  certification sequence.
- Source: [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-certified-optimization);
  [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-52--timing-leverage-in-retirement).
- Current limitation: The existing certificate establishes conditional
  epsilon-optimality only for the recovered `B25=1..4`/`M36=0..1` models,
  configured domain, and reported tolerance. Finite grids, local refinement,
  the current interval certificate, GRG-style optimization, and bounded-domain
  evidence do not establish general global optimality beyond that scope.
- Remaining deliverable: Define the mathematical model, scope, and explicit
  assumptions, then produce either a formal global-optimality proof or a
  verified globally valid exhaustive method. Numerical sampling alone is
  insufficient. Research may proceed independently of the Part 52 milestone
  sequence, but production integration is not implied.
- Condition: Approve the research scope and acceptance criteria before making a
  global-optimality claim. Do not promote bounded or scope-limited evidence to
  a general claim.
- Acceptance and closure: The formal argument or exhaustive method is verified
  and independently reviewed for the defined scope, or a decision explicitly
  records that the objective is not pursued. Remove this item after the
  accepted outcome.
