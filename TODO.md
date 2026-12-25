# TODO

This is the canonical register of unfinished technical work that is still
intended. Completed work is removed. Every remaining item is active pending
work in the project-closure queue; nothing is deferred, postponed, parked, or
conditionally blocked.

Each item records its source, current limitation, prerequisites, and closure
criteria. An item is closed only when its stated deliverables and acceptance
criteria are met, validated, and reviewed or accepted. Cancellation is not
completion: record the decision and rationale in
[`docs/DECISIONS.md`](docs/DECISIONS.md), then remove the item. Permanent
non-goals and accepted limitations belong in `docs/DECISIONS.md`,
`docs/DESIGN.md`, or `DATASETS.md`, not here.

The agreed sequence for pending technical work is:

1. Execute the expanded Part 52 certification work and validate the GRG-style
   solver numerical limits.

General global-optimality research is a separate track outside that milestone
sequence. The recovered workbook evidences no additional Solver target; its 19
scenario summaries are cached scenario results, not independently configured
Solver runs.

## Part 52

**B4 — Part 52 workbook evidence recovery:** Completed. The independent review
is recorded in
[`docs/DECISIONS.md`](docs/DECISIONS.md#b4-independent-review-record); the
completed item is removed from the pending work below. B4 approval does not
approve Part 52 certification, GRG numerical limits, or general global
optimality.

Current canonical acceptance is the published-anchor A2/A3/A10 fixed-parameter
feasibility surface. The deterministic formula/optimizer reproduction and the
active-`B25=3` certified-optimization layer are complete test-only evidence and
do not satisfy the remaining work below.

### Expand Part 52 certification and resolve active limitations

- Status: Pending. Next Part 52 milestone.
- Source: [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-certified-optimization);
  [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-52-timing-leverage-in-retirement).
- Current limitation: The certified optimization layer applies only to the
  active `B25=3` model and its configured WR/Borrow domain and tolerance. It
  rejects non-active `B25` branches, depends on an exact-root limitation for
  `M36=1` at extreme `M34` values, and leaves maximum-LTV constraints unresolved
  when the denominator interval contains zero. Its result is conditional on the
  interval guarantee and scalar verification.
- Scope: Resolve or explicitly bound the documented interval and coverage
  limitations for an expanded certification scope, including non-active `B25`
  branches, broader domains and tighter tolerances, the `M36`/`M34` root
  limitation, zero-containing LTV denominator intervals, and any already
  evidenced scenarios or cohorts approved within the expanded scope.
- Condition: Approve the expanded scope and acceptance criteria before
  implementation.
- Acceptance and closure: Each approved branch, domain, and scenario has a sound
  containment/branching treatment, deterministic status and budget behavior,
  adversarial validation, and documented scope limits; it is independently
  reviewed and accepted without claiming general global optimality. Remove this
  item when the approved expanded scope is complete and accepted.

### Validate GRG-style solver numerical limits

- Status: Pending. Independent of the certified-optimization expansion.
- Source:
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-grg-style-solver-fidelity);
  [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-52-grg-style-solver-reproduction).
- Current limitation: The deterministic GRG-style solver uses finite-difference
  gradients, a normalized relative active-set tolerance with per-constraint
  floors, an active-residual cap of `min(active_tolerance, 1e-9)`, separate
  fixed stationarity (`1e-9`), dual-feasibility (`1e-12`), and scale-aware
  complementary-slackness (`1e-12`) tolerances over explicit variable bounds,
  an objective improvement floor of `max(1e-12, precision * min_step)`, and
  WR-only feasibility restoration. These numerical choices are validated on the
  active workbook model and synthetic edge cases across the general
  `active_tolerance` sweep in `[1e-12, 1e-6]`, with an explicit test at the
  supported maximum endpoint `1e-3`; the code supports
  `0 < active_tolerance <= 1e-3`. Gradient-step sensitivity, restoration across
  nonlinear or discrete-switch boundary behavior beyond the tested cases, and
  behavior at tighter tolerances or other recovered branches are not
  characterized.
  Exact Frontline GRG iteration replay is an accepted limitation, not part of
  this task.
- Scope: Document and test finite-difference gradient-step sensitivity,
  objective/active/restoration/KKT tolerance interactions, explicit bounds and
  complementary slackness, and restoration and non-KKT failure classifications
  on additional committed-fixture or synthetic curved/discrete-branch cases.
  Keep the solver test-only, retain the distinct failure statuses, and record
  any accepted numerical limits in [`docs/DECISIONS.md`](docs/DECISIONS.md) and
  [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md).
- Condition: Use committed fixtures without changing canonical anchors,
  acceptance criteria, or production behavior; extending to newly evidenced
  workbook branches requires approved scope.
- Acceptance and closure: Sensitive parameters and remaining limits are
  documented with adversarial tests showing strict feasibility, certified KKT
  only when justified, and distinct non-KKT failure outcomes; the result is
  independently reviewed and accepted. Remove this item after that accepted
  outcome.

### Prove general global optimality beyond the current certificate

- Status: Pending separate research track; not part of the Part 52
  certification sequence.
- Source: [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-certified-optimization);
   [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-52-timing-leverage-in-retirement).
- Current limitation: The existing certificate is conditional epsilon-optimality
  for the active `B25=3` model, configured domain, and tolerance. Finite grids,
  local refinement, and the current interval certificate do not prove general
  global optimality beyond that scope.
- Scope: Define the mathematical model and scope, then produce either a formal
  global-optimality argument or a verified globally valid exhaustive method with
  explicit assumptions. Numerical sampling alone is insufficient. Research may
  proceed independently of the milestone sequence, but production integration is
  not implied.
- Condition: Approve the research scope and acceptance criteria before making a
  global-optimality claim.
- Acceptance and closure: The formal argument or exhaustive method is verified
  and independently reviewed for the defined scope, or a decision explicitly
  records that the objective is not pursued. Remove this item after the accepted
  outcome, and never promote bounded or scope-limited evidence to a general
  claim.
