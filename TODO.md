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

## GRG-style solver numerical limits

- Status: Partially completed. Independent of the certified-optimization
  expansion.
- Source:
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-grg-style-solver-fidelity);
  [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-52-grg-style-solver-reproduction).
- Current limitation and completed hardening: The deterministic GRG-style
  solver uses finite-difference gradients, a normalized relative active-set
  tolerance with per-constraint floors, an active-residual cap of
  `min(active_tolerance, 1e-9)`, separate fixed stationarity (`1e-9`),
  dual-feasibility (`1e-12`), and scale-aware complementary-slackness (`1e-12`)
  tolerances over explicit variable bounds, an objective improvement floor of
  `max(1e-12, precision * min_step)`, and WR-only feasibility restoration. The
  solver is already exercised on the active workbook model and synthetic edge
  cases across the general `active_tolerance` sweep in `[1e-12, 1e-6]`, with an
  explicit test at the supported maximum endpoint `1e-3`; the code supports
  `0 < active_tolerance <= 1e-3`. This hardening does not constitute universal
  solver validation.
- Remaining deliverables:
  - Characterize finite-difference gradient-step sensitivity and the
    interactions among objective, active-set, restoration, and KKT tolerances.
  - Add adversarial tests for feasibility restoration across nonlinear or
    discrete-switch boundary behavior where justified beyond the currently
    tested cases, and characterize tighter-tolerance or other recovered-branch
    behavior where justified.
  - Document the resulting numerical limits and accepted implementation choices
    in [`docs/DECISIONS.md`](docs/DECISIONS.md) and
    [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md).
  - Obtain independent review and acceptance of the characterized scope and
    claims.
- Condition: Keep the solver test-only, retain explicit bounds,
  complementary slackness, strict-feasibility checks, and distinct non-KKT
  failure statuses. Use committed fixtures without changing canonical anchors,
  acceptance criteria, or production behavior; extending to newly evidenced
  workbook branches requires approved scope. Exact Frontline GRG
  iteration-by-iteration replay is an accepted limitation and is not part of
  this task.
- Acceptance and closure: Sensitive parameters and remaining limits are
  documented with adversarial tests showing strict feasibility, certified KKT
  only when justified, and distinct non-KKT failure outcomes; the result is
  independently reviewed and accepted. Remove this item after that accepted
  outcome.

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
