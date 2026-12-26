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

1. Validate the GRG-style solver numerical limits.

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

**B5 — Part 52 expanded certification and AF35 correction:** Completed.
Independent review records for the AF35 correction and 1929-08 containment
evidence are recorded in
[`docs/DECISIONS.md`](docs/DECISIONS.md#af35-correction-independent-review-record)
and
[`docs/DECISIONS.md`](docs/DECISIONS.md#1929-08-containment-independent-review-record);
the completed expanded-certification item is removed from pending work below.
Residual AF35 edge-case coverage/follow-ups remain tracked below. B5 approval
does not approve GRG-style solver numerical limits or general global
optimality.

Current canonical acceptance is the published-anchor A2/A3/A10 fixed-parameter
feasibility surface. The deterministic formula/optimizer reproduction and the
`B25=1..4`/`M36=0..1` certified-optimization layer are complete test-only
evidence for the approved scope and do not satisfy the remaining work below.

### Characterize AF35 residual edge behavior and precision-2 discovery variability

- Status: Pending independent follow-up; out of scope for AF35 closure.
- Source: [`docs/DECISIONS.md`](docs/DECISIONS.md#af35-correction-independent-review-record).
- Current limitation: The accepted AF35 closure leaves four non-blocking
  edge/coverage items: (1) an exact AF35 `-1` can be conservatively rejected when
  the outward-rounded product interval lower endpoint falls below `-1`, with
  validation and branch both failing closed via
  `UnsupportedIntervalInputError`; (2) `lru_cache` numeric-equality keys can
  bypass reduced input-digit resource checks for equivalent Decimal
  representations such as `0.015` and `0.0150`, affecting resource reporting but
  not containment; (3) optimizer certification status can vary at Decimal
  precision 2 because scalar candidate discovery uses the formula evaluator,
  also for `B25=3`, separately from interval-evaluator containment; (4) direct
  tests are missing for negative AF35 weights, evaluator-level exact `-1` or
  below-`-1` rates, nonzero-width AF35 intervals through the evaluator, and the
  reduced-digit cache resource edge.
- Scope: Add focused characterization tests for the uncovered AF35 edges,
  distinguish accepted conservative rejection/resource-reporting behavior from
  any separately approved correctness change, and document precision-2 scalar
  discovery variability without conflating it with interval containment.
- Condition: Do not change AF35 interval semantics or accepted B5 behavior
  without separate approved scope; correctness-critical changes require
  independent review.
- Acceptance and closure: Each residual edge has dedicated coverage or an
  explicitly recorded accepted limitation, the precision-2 optimizer distinction
  is documented, and the outcome is independently reviewed and accepted. Remove
  this item after that accepted outcome.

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
  for the recovered `B25=1..4`/`M36=0..1` models, configured domain, and
  tolerance. Finite grids, local refinement, and the current interval certificate
  do not prove general global optimality beyond that scope.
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
