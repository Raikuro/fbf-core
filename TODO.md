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

- Status: Pending. First pending Part 19/20 investigation.
- Source: Historical audit at commit `0442fd7`;
  [`docs/DECISIONS.md`](docs/DECISIONS.md#part-1920-difference-attribution-variants-are-internal-audit-hypotheses).
- Current limitation: The historical audit defines a 46-anchor Experiments A–D
  population (a subset of the current 87-anchor fixture: 69 A–D plus 18
  Experiment E). Primary-source reconciliation corrected ten published anchor
  transcriptions (A04/A06/A07 and C01/C02/C03/C04/C05/C11/C18); the corrected
  baseline records `23` REPRODUCED, `3` EXPLAINED, and `20` UNEXPLAINED anchors.
  The A/B/C attribution hypotheses are resolved: A is rejected, B is superseded,
  and C remains withdrawn and was not independently validated. The completed
  P1–P6 research-attribution phase partially explained C16 and left other
  anchors unresolved. The market-first V1 evidence and datasets remain in
  committed history, and the durable counterfactual artifact retains per-anchor
  results and raw per-cohort outcomes with pinned hashes; its current summary
  is baseline `23/3/20` versus market-first `12/11/23`. Recovered 2017
  publication-time Shiller CAPE vintages select 415 HIGH-CAPE cohorts versus
  416 canonical and shift Experiment C failure rates by at most `0.28` pp. The
  article's `2017-07-01` historical cutoff with recovered 2017 CAPE changes
  Experiment C from `8/0/17` to `12/0/13`
  (REPRODUCED/EXPLAINED/UNEXPLAINED), moving corrected C02 from `21.15%` to
  `26.51%` (published `26.5%`), but 13 Experiment C anchors and the A/B/D
  residual anchors remain unresolved. The residual anchors remain individually
  unattributed, and no canonical classification or acceptance rule has changed
  beyond correcting the published table transcriptions.
- Scope: Investigate root causes of the residual differences between current
  implementation and published ERN Part 19/20 anchors. Test known methodological
  factors (cohort population, return/CPI coverage, CAPE conditioning/vintage,
  withdrawal-return-rebalance ordering, expense convention, ATH definition)
  through controlled comparisons. Fix genuine implementation defects. Document
  per-anchor attribution using categories: DATA_VINTAGE_DIFFERENCE,
  METHODOLOGY_DIFFERENCE, IMPLEMENTATION_DEFECT, EXPLAINED_COMBINED_EFFECT,
  UNATTRIBUTED. Do not reopen Variants A/B/C absent new primary-source evidence.
- Acceptance and closure: Residual anchors are individually attributed with
  documented evidence, or a decision records accepted unresolved limitations with
  justification. Remove this item only after the accepted outcome is recorded.

## Part 52

Current canonical acceptance is the published-anchor A2/A3/A10 fixed-parameter
feasibility surface. The deterministic formula/optimizer reproduction and the
active-`B25=3` certified-optimization layer are complete test-only evidence and
do not satisfy the deferred work below. Additional cohorts, scenarios, and
Solver targets are conditional on authoritative evidence.

### Expand Part 52 certification and resolve active limitations

- Status: Pending. Follows Part 19/20 and is the next Part 52 milestone.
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


### Prove general global optimality beyond the current certificate

- Status: Pending separate research track; not part of the certification or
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
