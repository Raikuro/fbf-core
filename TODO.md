# TODO

This is the canonical register of unfinished technical work that is still
intended. It includes deferred work and conditional maintenance obligations.
Completed work is removed.

Each item records its source, current limitation, prerequisites, and closure
criteria. An item is closed only when its stated deliverables and acceptance
criteria are met, validated, and reviewed or accepted. Cancellation is not
completion: record the decision and rationale in
[`docs/DECISIONS.md`](docs/DECISIONS.md), then remove the item. Permanent
non-goals and accepted limitations belong in `docs/DECISIONS.md`,
`docs/DESIGN.md`, or `DATASETS.md`, not here.

The agreed sequence for pending technical work is:

1. Complete the Part 19/20 investigations, together with the Part 49.1 recheck
   when its trigger occurs.
2. Execute the expanded Part 52 certification work.
3. Execute full Part 52 Solver replication, including exact GRG replay, as a
   separate milestone.

General global-optimality research is a separate track outside that milestone
sequence. Additional workbook targets are conditional inputs to expanded Part 52
certification, not a prerequisite for unrelated work.

## Part 19/20 investigations

### Attribute residual historical Part 19/20 anchors

- Status: Deferred. First pending Part 19/20 investigation.
- Source: Historical audit at commit `0442fd7`;
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-1920-difference-attribution-variants-are-internal-audit-hypotheses).
- Current limitation: The historical audit defines a 46-anchor Experiments A–D
  population (a subset of the current 87-anchor fixture: 69 A–D plus 18
  Experiment E). The A/B/C attribution hypotheses are resolved: A is rejected,
  B is superseded, and C remains withdrawn and was not independently validated.
  The baseline for the historical population records `19` REPRODUCED, `2`
  EXPLAINED, and `25` UNEXPLAINED anchors. The completed P1–P6
  research-attribution phase partially explained C16 and left the other 24
  anchors unresolved. The market-first V1 evidence and datasets remain in
  committed history, and the durable counterfactual artifact retains per-anchor
  results and raw per-cohort outcomes with pinned hashes. The residual anchors
  are not individually attributed, and no canonical classification has changed.
- Scope: Use the original ERN article and supporting references together with
  the durable artifact
  (`tests/fixtures/ern/part20_market_first_counterfactual.json` and
  `tests/fixtures/ern/part20_market_first_counterfactual_cohorts.csv.gz`) to
  attribute the residual anchors at source level. Do not reopen Variants A/B/C
  absent new primary-source evidence or a newly specified independent
  hypothesis, and do not make an attribution claim before the analysis scope is
  approved.
- Acceptance and closure: Residual anchors are independently attributed and
  reviewed, or a decision records an accepted unresolved limitation of the
  current baseline. Remove this item only after the accepted outcome is
  recorded.

### Test the Experiment E deterministic allocation-anchor ordering hypothesis

- Status: Deferred. First pending Part 19/20 investigation.
- Source: Historical audit at commit `0442fd7`;
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-1920-difference-attribution-variants-are-internal-audit-hypotheses).
- Current limitation: The deterministic Experiment E allocation-anchor ordering
  hypothesis is a separate source/reference ambiguity. It was not covered by the
  46-anchor Experiments A–D V1 isolation and is not part of the A/B/C closure.
- Scope: Approve a separate empirical scope defining the dataset, comparison
  cells, expected evidence, and classification impact before proceeding.
- Acceptance and closure: The approved investigation is implemented and
  reviewed, or a decision records that the ordering ambiguity is accepted.
  Remove this item only after the accepted outcome is recorded.

## Part 49 maintenance

### Recheck the Part 49.1 analytical reproduction after canonical data regeneration

- Status: Conditional maintenance obligation; not immediately executable.
- Source: [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-49-using-leverage-in-retirement);
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-491-analytical-reproduction-is-not-canonical-validation).
- Current limitation: Part 49.1 is an analytical reconstruction within the
  published table's `0.01` percentage-point display precision. It is not
  canonical market-data validation.
- Trigger: Perform the recheck only as part of an approved canonical data
  regeneration that changes inputs relevant to Part 49.1.
- Acceptance and closure: The regeneration includes and records the recheck, or
  a decision records that no relevant canonical inputs changed. Remove this item
  once that outcome is recorded.

## Part 52

Current canonical acceptance is the published-anchor A2/A3/A10 fixed-parameter
feasibility surface. The deterministic formula/optimizer reproduction and the
active-`B25=3` certified-optimization layer are complete test-only evidence and
do not satisfy the deferred work below. Additional cohorts, scenarios, and
Solver targets are conditional on authoritative evidence.

### Recover additional Part 52 workbook cohorts, scenarios, and Solver targets

- Status: Conditional input to expanded Part 52 certification.
- Source: [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-52-timing-leverage-in-retirement);
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-solver-reproduction-scope-and-boundaries).
- Current limitation: The recovered workbook specification records one active
  Solver result and one secondary `BE:BL` summary at the active
  `1965-10..1995-10`, `B25=3` point. No additional recorded cohort, scenario, or
  Solver target is recovered or evidenced.
- Condition: Authoritative workbook evidence or another approved source must
  supply the target definition, inputs, and expected result. Do not invent or
  extrapolate targets.
- Scope: Recover and document the evidence, then extend the test-only
  reproduction and verification for the supported targets. This work feeds
  expanded certification.
- Acceptance and closure: Evidence-backed targets are recovered, reproduced, and
  independently reviewed, or a decision records that no additional target can be
  supported by available evidence. Remove this item after the accepted outcome.

### Expand Part 52 certification and resolve active limitations

- Status: Deferred. Follows Part 19/20 and is the next Part 52 milestone.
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
  limitation, zero-containing LTV denominator intervals, and additional
  scenarios or cohorts supported by authoritative evidence from the conditional
  target-recovery task above.
- Condition: Approve the expanded scope and acceptance criteria before
  implementation. Evidence-dependent branches or targets wait for the
  corresponding authoritative evidence.
- Acceptance and closure: Each approved branch, domain, and target has a sound
  containment/branching treatment, deterministic status and budget behavior,
  adversarial validation, and documented scope limits; it is independently
  reviewed and accepted without claiming general global optimality. Remove this
  item when the approved expanded scope is complete and accepted.

### Replicate the full Part 52 Solver, including exact GRG replay

- Status: Deferred separate milestone. Follows expanded certification.
- Source: [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-full-universe-eligibility-is-diagnostic-only);
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-52-solver-reproduction-scope-and-boundaries);
  [`docs/ERN_METHODOLOGY.md`](docs/ERN_METHODOLOGY.md#part-52-timing-leverage-in-retirement).
- Current limitation: Existing test-only evidence recovers the workbook model
  and reproduces the recorded optimum within defined tolerances. It does not
  replay Excel Solver/GRG iterations or reproduce the complete Solver behavior
  and iteration path.
- Condition: Approve a separate Solver-replication milestone with defined
  authoritative workbook evidence, Solver settings, expected trajectory or
  iteration artifacts, acceptance tolerances, and any target set supplied by
  the conditional target-recovery task. Current canonical A2/A3/A10 acceptance
  does not require this milestone.
- Acceptance and closure: The approved Solver behavior is documented and
  deterministically reproduced within its acceptance criteria, including exact
  GRG iteration replay where defined, with tests and independent review. Do not
  change canonical anchors or classifications without separate approval. Remove
  this item when the milestone is complete and accepted, or when a decision
  explicitly cancels it.

### Prove general global optimality beyond the current certificate

- Status: Deferred separate research track; not part of the certification or
  Solver-replication milestone sequence.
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
