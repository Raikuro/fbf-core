# TODO

Unresolved technical work. Each item records its source, the expected
behaviour, and the evidence needed to close it. Items may record deferred work,
conditional maintenance obligations, decisions requiring approval, or
limitations that may only be revisited if new evidence becomes available.
Completed work is removed.

## Part 52 scope

### Full Part 52 Solver replication remains deferred

- Source: `docs/DECISIONS.md:729-761`.
- Current limitation: canonical acceptance is the A2/A3/A10 published-anchor
  feasibility surface. The test-only deterministic reproduction (formula
  evaluator and scan-and-refine optimizer) recovers the recorded workbook
  optimum but does not prove global optimality or replay GRG's iteration path.
  Full Solver replication remains a separate deferred milestone.
- Condition before work proceeds: approve a separate Solver-replication
  milestone. Do not treat it as required canonical acceptance.
- Phased plan:
  - **Phase A — Evidence capture and goal contract: COMPLETE.** Objective:
    identify the authoritative workbook, recover the mathematical model and
    Solver metadata, and classify recovered, inferred, and unknown details.
    Acceptance: pinned workbook hash and provenance; recovered objective,
    variables, constraints, cohort, and Solver settings; active `Calc` point and
    secondary `BE:BL` summary documented.
  - **Phase B1 — Formula-level single-cohort reproduction: COMPLETE.**
    Implementation, validation, and independent review are complete. Objective:
    persist the recovered specification and implement a test-only evaluator for
    the workbook formulas over `1965-10..1995-10`, independent of the production
    Part 52 trajectory kernel. Acceptance: all 361 input rows match the
    authoritative cached values; the active cached point and full trajectory
    match within established tolerances; draw/repayment months are exactly
    `125`/`47`; workbook constraints remain separate from implementation
    domain/search assumptions; tests are deterministic.
  - **Phase B2 — Deterministic optimizer: COMPLETE.** Objective: implement a
    deterministic two-variable optimizer against the validated formula
    evaluator. Implementation:
    `tests/support/ern/part52_workbook_optimizer.py` with tests in
    `tests/integration/ern/test_part52_workbook_optimizer.py`. The corrected
    implementation scans Borrow% into growth/LTV regions instead of assuming
    fixed-WR growth monotonicity; it preserves disconnected regions and does not
    use the falsified maximum-WR/LTV monotonicity assumption. Acceptance:
    explicit convergence, feasibility, and repeatability criteria; recorded
    optimum matched within established tolerances.
  - **Phase C — Reproduction contract consolidation and consistency:
    AUTHORIZED (limited).** Phase C is a limited reproduction-consolidation
    effort. It does not authorize full Solver replication, global-optimality
    proof, or GRG iteration replay. Objective: harden the completed B1/B2
    reproduction's traceability, documentation, and test consistency without
    expanding scenarios, exposing a public API, or changing production
    behaviour. The scope is recorded in `docs/DECISIONS.md` "Part 52 Phase C
    Reproduction Scope". Acceptance: a documented reproduction procedure,
    reconciled test assumptions, and a consistent status record; no
    canonical-anchor or production-methodology change.
    - **C0 — Scope definition and traceability: COMPLETE.** Scope: define and
      record the Phase C scope, subphase plan, and deferred candidates;
      consolidate the Part 52 TODO structure; correct the stale B2 status
      sentence; incorporate the independent C0 review findings. Exclusions: no
      C1 or C2 implementation, additional scenarios, or API. Acceptance: the
      plan is recorded; the decision record agrees; the review findings are
      incorporated; the documentation is internally consistent. Completion:
      this C0 change is committed with explicit approval.
    - **C1 — Reproduction procedure documentation: COMPLETE.**
      Scope: document the completed reproduction procedure in
      `docs/DEVELOPMENT.md`, covering both the independent formula
      evaluator/optimizer and the production-kernel comparison in
      `tests/integration/ern/test_part52_workbook_solver_reproduction.py`, with
      exact commands and expected results; cross-link from
      `docs/ERN_METHODOLOGY.md`. Distinguish fixture-based commands, which run
      from a clean checkout, from `extract_part52_solver_spec.py
      --validate-only`, which still requires the original workbook. Exclusions:
      no code, test, anchor, or production changes and no new tooling.
      Dependencies: C0. Acceptance: the procedure is complete; fixture-based
      commands and expected results are documented; workbook-dependent
      extraction validation is clearly distinguished; both reproduction paths
      are covered; the documentation is reviewed and validated. Completion: the
      C1 documentation change is committed with explicit approval.
    - **C2 — Production-kernel reproduction test consistency: COMPLETE.**
      Scope: align the monotonicity claims and search assumptions in
      `tests/integration/ern/test_part52_workbook_solver_reproduction.py` with
      the Phase B2 non-monotonicity finding. This is not merely a rename.
      Acceptance:
      - Retain the existing coarse-grid monotonicity regression, or replace it
        with equivalent or stronger bounded regression coverage.
      - Add regression coverage for the known non-monotone Borrow% region at
        `0.975`, `0.98`, `0.99`, and `1.0`, cross-referencing
        `tests/integration/ern/test_part52_workbook_optimizer.py`
        (`test_observed_nonmonotonicity_near_high_borrow`,
        `test_growth_feasibility_is_not_monotonic_at_known_counterexample`) and
        `docs/ERN_METHODOLOGY.md:758-766`.
      - Name and document the sampled domain accurately in the test and its
        docstring.
      - Review the monotonicity assumptions in `_max_feasible_wr` and
        `_solve_workbook_optimum`, correcting or explicitly bounding them.
      - Never delete passing regression coverage without an equivalent or
        stronger replacement.
      - Preserve deterministic reproduction and the existing workbook
        acceptance criteria.
      - Make no global-monotonicity or global-optimality claim unsupported by
        the implementation.
      Exclusions: no change to the production Part 52 kernel, canonical
      anchors, or classifications; no global-optimality proof or GRG replay.
      Dependencies: C0; C1 is recommended first. Validation: focused Part 52
      reproduction integration tests plus `ruff` and `mypy`. Implementation:
      the production-kernel reproduction test uses cached bounded
      scan-and-refine helpers over the documented WR/Borrow% grids, retains
      coarse-grid non-decrease assertions, and includes the
      high-Borrow% counterexample regression at `0.975`, `0.98`, `0.99`, and
      `1.0`. Focused Part 52 reproduction/optimizer/formula tests, `ruff check
      .`, and `mypy --strict .` pass. Completion: the C2 test change is
      committed with explicit approval and independent review is completed.
  - **Phase D — B2 follow-ups and corrections: IN PROGRESS (D1 only).**
    Scope: deferred work from the Part 52 reproduction brought under the Part 52
    parent task. D1 is independently authorized and in progress using committed
    specification and fixture evidence; D2 remains separate and unauthorized.
    The items are subsequent to completion of Phase C and are not prerequisites
    for C1 or C2. Neither D1 nor D2 requires global-optimality proof or
    certified scan resolution unless separately authorized.
    Dependencies: Phase C complete. D1 workbook-independent coverage uses the
    committed specification and fixtures; its remaining workbook-dependent
    requirements need the original workbook or an authoritative equivalent.
    D1 and D2 are independent and neither is required for project acceptance.
    Exclusions: no D2 implementation is authorized; no workbook-dependent
    inference or fixture regeneration; no production, public API, canonical
    anchor, or acceptance-criterion changes.
    - **D1 — Deferred formula and optimizer coverage: IN PROGRESS.**
      Source: Phase B1 independent review; Phase B2 implementation and
      correction. Current limitation: the evaluator supports the active
      `B25=3` single-cohort path; the optimizer uses finite Borrow% region scans
      plus a finite WR scan. D1 is not complete because several requirements
      need unavailable workbook evidence.
      Implemented and validated using committed evidence (workbook-independent):
      - Exhaustive deterministic 121 x 41 WR/Borrow grid over the documented
        domain in
        `tests/integration/ern/test_part52_workbook_formula_evaluator.py`,
        checking exact cash, debt, LTV, trigger, and recurrence identities plus
        supported response invariants. The test is marked slow and does not
        assert global LTV monotonicity.
      - `AB40` zero/negative-portfolio LTV fallback and boundary tests.
      - Invalid and missing evaluator input tests, plus synthetic specification
        cases for general behavior outside the active workbook path.
      - Generalized initial-row trigger flags using the documented `B23`/`B24`
        formulas on the active `B25=3` path.
      - Optimizer regression checking the complete documented Borrow% grid
        above the returned WR, preserving C2 search behavior and recorded
        optimum without a global-optimality claim.
      Validation: focused Part 52 formula/optimizer/reproduction tests pass
      (`77 passed`); full default suite passes (`3064 passed, 132 skipped`);
      contract tests pass (`22 passed`); `ruff check .` and `mypy --strict .`
      pass. E2E tests remain skipped; no workbook extraction write or
      workbook-dependent validation was run.
      Workbook-dependent and outstanding (blocked, not completed):
      - `M36=1` and recovery of `M35`/`M36` values and roles.
      - `B25` values other than `3` and the non-active OFFSET-selected
        draw/repay columns.
      - Nominal drawdown/repayment formulas and outputs.
      - Alternate solvency formulas and outputs.
      - Any initial-row behavior whose semantics depend on those unrecovered
        branches.
      - Fixture regeneration or extraction validation requiring the workbook.
      Condition before remaining work proceeds: supply the original workbook or
      an authoritative equivalent containing the missing formulas and cached
      values. Do not infer formulas or fabricate fixture values.
      Close when: every remaining workbook-dependent item is implemented with
      tests or explicitly accepted as out of scope, and all D1 validation and
      review are complete.
    - **D2 — Global optimality and scan-resolution guarantees remain open:
      PLANNED, NOT STARTED.**
      Source: Phase B2 independent reviews and correction.
      Current limitation: the corrected scan-and-refine optimizer returns a
      feasible point and matches the recorded workbook optimum within the
      established tolerances, but it does not prove global optimality. Fixed-WR
      growth feasibility is not monotonic in Borrow%; at WR `0.0463` it is
      feasible at Borrow% `0.975`/`0.98` and infeasible at `0.99`/`1.0`. The
      Borrow% search samples regions and refines only locally observed
      transitions. Growth or LTV regions narrower than the configured Borrow%
      scan interval can be missed, and a transition hidden inside one scan
      interval can be missed. LTV upper-bound refinement assumes a locally
      observed true-to-false bracket contains no additional transition. The WR
      scan also has a finite resolution, and its local refinement assumes no
      isolated feasible WR pocket between the highest feasible sample and the
      next higher sample. Numerical convergence does not establish scan
      coverage or global optimality.
      Condition before work proceeds: approve a separate proof, interval
      branch-and-bound, or certified-resolution scope.
      Close when: a global optimality proof or certified bound is implemented
      and reviewed, or the limitation is explicitly accepted.
- Authorization: Phases A, B1, B2, and C are complete. D1 workbook-independent
  coverage is authorized and in progress; D2 remains unauthorized.
- Project acceptance does not require replaying GRG iterations or proving global
  optimality.
- Phase C completion: C0, C1, and C2 are complete, their acceptance criteria are
  satisfied, documentation/TODO/implementation agree, no known in-scope
  correction remains deferred, and final validation and independent review are
  complete.
- Close when: the approved Phase C scope is complete and reviewed, or a decision
  removes the deferred scope.

### Deferred Part 52 capabilities (out of Phase C scope)

- Source: `docs/DECISIONS.md` "Part 52 Phase C Reproduction Scope".
- These are genuinely independent capabilities excluded from the authorized
  Phase C consolidation scope. They are not unfinished requirements of Phase C.
- Condition before work proceeds: approve a separate scope with explicit
  evidence, acceptance criteria, and classification impact.
- Deferred candidates:
  - Additional workbook cohorts or scenarios: the recovered specification
    records one active Solver result and one secondary summary at the active
    `1965-10..1995-10`, `B25=3` point; no additional recorded Solver target is
    recovered or evidenced.
  - Expanded formula/evaluator coverage: workbook-independent D1 coverage is
    implemented; workbook-dependent D1 requirements remain blocked on missing
    workbook evidence, and D1 remains in progress.
  - Public or research-facing API: no consumer or concrete use case is
    established, and a public API would blur the workbook-reproduction versus
    production-ERN distinction.
  - Integration with production Part 52 execution: Phase B1 requires an
    independent evaluator; integrating it into production would remove the
    independent-oracle property.
  - Global optimality, certified scan resolution, and GRG iteration replay:
    tracked in Phase D (D2) and remain accepted non-goals for project
    acceptance.
- Close when: each candidate is approved with explicit evidence and criteria, or
  a decision records it as permanently out of scope.

## Part 49 maintenance

### Part 49.1 analytical reproduction requires recheck after canonical data regeneration

- Source: `docs/ERN_METHODOLOGY.md:696-702`.
- Current limitation: Part 49.1 is an analytical reconstruction within the
  table's `0.01` percentage-point display precision, not canonical market-data
  validation. It must be rechecked after canonical data regeneration.
- Condition before work proceeds: perform the recheck only as part of an
  approved canonical data regeneration that changes relevant inputs. This is a
  conditional maintenance obligation, not an immediately executable task.
- Close when: the next approved canonical data regeneration includes the
  recheck, or a decision records that no relevant canonical inputs have changed.

## Part 20 Experiment E ordering ambiguity

### Deterministic Experiment E allocation-anchor ordering hypothesis remains untested

- Source: Historical audit §10 at commit `0442fd7`;
  `docs/DECISIONS.md` "Part 19/20 Difference-Attribution Variants Are Internal
  Audit Hypotheses".
- Current limitation: the Experiment E deterministic allocation-anchor ordering
  hypothesis is a separate source/reference ambiguity. It was not covered by the
  46-anchor Experiments A–D V1 isolation and is not part of the A/B/C closure.
- Condition before work proceeds: approve a separate empirical scope defining
  the dataset, comparison cells, and classification impact.
- Close when: the approved investigation is implemented and reviewed, or a
  decision records that the ambiguity is accepted.

## Part 20 residual anchor attribution

### Historical 46-anchor residual differences remain unattributed

- Source: Historical audit §10 at commit `0442fd7`;
  `docs/DECISIONS.md` "Part 19/20 Difference-Attribution Variants Are Internal
  Audit Hypotheses".
- Completed investigation phase: the P1–P6 research-attribution phase is complete
  and its temporary report has been independently reviewed and accepted. It found
  C16 partially explained at the research-attribution level by a non-unique
  projection-related contribution, while the other 24 anchors remain unresolved.
  No canonical classification changed, and the report is not a complete
  reproduction of the historical results.
- Current limitation: A/C status is resolved as attribution hypotheses (A
  rejected, B superseded, C remains withdrawn and not independently validated),
  but the 25 UNEXPLAINED anchors recorded in the market-first counterfactual
  baseline for the historical 46-anchor population are not individually
  attributed. The historical 46-anchor list is a subset of the current
  87-anchor fixture (69 A–D plus 18 Experiment E), and the V1 report and datasets
  are present in the committed history. A durable counterfactual artifact now
  retains the per-anchor results and raw per-cohort arrays with pinned dataset,
  manifest, canonical-audit, and selector hashes, but the residual has not been
  attributed per anchor.
- Future work: revisit the original ERN article and its supporting references,
  and continue source-level investigation of the unattributed anchors alongside
  any further analysis of the durable artifact.
- Condition before work proceeds: use the durable artifact
  (`tests/fixtures/ern/part20_market_first_counterfactual.json` and
  `tests/fixtures/ern/part20_market_first_counterfactual_cohorts.csv.gz`) and
  obtain approval for the attribution analysis before making any numerical
  attribution claim.
- Close when: the residual anchors are independently attributed and reviewed, or
  a decision accepts them as an unresolved limitation of the current baseline.
