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
  - **Phase D — B2 follow-ups and corrections: IN PROGRESS (D1 and
    D2.1–D2.3 complete and committed; D2.4 documentation closure complete,
    pending independent review and acceptance).**
    Scope: deferred work from the Part 52 reproduction brought under the Part 52
    parent task. D1 is complete and committed. D2.1 is complete and committed
    at `45e870d`. D2.2 is complete and committed at `c79b60d`. D2.3 is complete
    and committed at `5d21855`. D2.4 documentation and closure work is complete
    pending independent review and acceptance; commit is not authorized.
    The items are subsequent to completion of Phase C and are not prerequisites
    for C1 or C2. Neither D1 nor D2 requires global-optimality proof or
    certified scan resolution unless separately authorized.
    Dependencies: Phase C complete. D1 workbook-independent coverage uses the
    committed specification and fixtures; workbook-dependent coverage uses the
    original workbook with authorized SHA-256
    `e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38` and the
    recorded extraction evidence. D1 and D2 are independent and neither is
    required for project acceptance.
    Exclusions: D2.4 commit is not authorized pending independent review and
    acceptance; no D2.5 or unrelated future work; no production, public API,
    canonical anchor, fixture/classification, acceptance-criterion, or
    validation changes; no additional workbook cohorts or scenarios.
    - **D1 — Deferred formula and optimizer coverage: COMPLETE.**
      Source: Phase B1 independent review; Phase B2 implementation and
      correction. Current limitation: the evaluator supports the recovered
      active `B25=3` path and recovered workbook-dependent branches, while the
      D1 scan-and-refine optimizer uses finite Borrow% region scans plus a
      finite WR scan. D2 adds a separate active-scope certified bound without
      changing that optimizer.
      Implemented and validated using committed evidence and the verified
      workbook:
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
        formulas on the active `B25=3` path and recovered branch initial-row
        semantics.
      - Recovered `M34`/`M35`/`M36` model semantics, including the cached `M35`
        monthly real-rate value and `M36=1` debt-rate branch.
      - Recovered `B25` values `1` through `4`, OFFSET-selected draw/repay
        columns, nominal SPX input and drawdown/repayment formulas, SPX-TR and
        real drawdown branches, portfolio draw/repay behavior, and alternate
        solvency/on-track formulas including terminal-row handling.
      - Regenerated committed specification, trajectory, and input fixtures
        from the verified workbook, including the appended `spx` input column
        and branch/solvency trajectory columns; updated provenance metadata.
        Extraction validation replays the workbook artifacts byte-for-byte.
      - Optimizer integration checks for recovered `B25` branches and
        `M36=1`, while preserving the active trajectory, recorded optimum, C2
        search behavior, and bounded grid evidence without a global-optimality
        claim.
      Validation: focused Part 52 formula/optimizer/reproduction tests pass
      (`106 passed, 2 skipped`; extractor tests skip without
      `ERN_TIMING_WORKBOOK`); focused extractor tests with the read-only
      workbook pass (`2 passed`); full default suite passes (`3093 passed, 132
      skipped`); contract tests pass (`22 passed`); `ruff check .`,
      `mypy --strict .`, and `git diff --check` pass. E2E tests remain skipped;
      the authoritative workbook was read-only throughout.
      Review and close: D1 implementation, validation, independent review, and
      commit are complete. Do not infer unrecovered workbook behavior or alter
      canonical values.
    - **D2 — Global optimality and certified bounds: IN PROGRESS (D2.1, D2.2,
      and D2.3 complete and committed; D2.4 documentation closure complete,
      pending independent review and acceptance).**
      Source: Phase B2 independent reviews and correction; Phase D2
      authorization.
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
      coverage or global optimality. D2.1–D2.3 add a separate certified
      branch-and-bound certificate for the active `B25=3` model and configured
      search domain, without changing the scan-and-refine optimizer; the
      certificate is conditional on the D2.1 interval guarantee and scalar
      verification and does not supply a general global-optimality proof.
      Resolution: D2.1 provides the interval arithmetic and active-model
      evaluator, D2.2 implements the deterministic branch-and-bound
      certificate, D2.3 validates adversarial and regression behavior, and
      D2.4 completes the documentation, commands, decisions, and phase record.
      Global optimality outside the reported certificate and exact GRG replay
      remain accepted non-goals, not production functionality.
      Close when: D2.4 independent review and acceptance are complete and the
      approved change is committed.
      - **D2.1 — Certified interval model and containment tests: COMPLETE;
        COMMITTED AT `45e870d`.**
        Authorized test-only scope: outward-rounded Decimal interval
        arithmetic; rigorous monthly-rate/twelfth-root enclosures; active
        `B25=3` interval evaluator; conservative uncertain-branch handling;
        explicit rejection of unsupported `B25` branches; focused arithmetic
        and containment tests; no production or optimizer changes.
        - D2.1a Interval arithmetic and monthly-rate enclosures: COMPLETE.
        - D2.1b Active `B25=3` interval evaluator and branch over-approximation:
          COMPLETE.
        - D2.1c Focused arithmetic/containment validation: COMPLETE.
        Validation: focused D2.1 tests pass (`55 passed`); D2.1 plus existing
        Part 52 formula/optimizer tests pass (`146 passed`); contract tests pass
        (`22 passed`); the full default suite passes (`3150 passed, 132
        skipped`); `ruff check .`, `mypy --strict .`, and `git diff --check`
        pass. The authoritative workbook and production code were unchanged.
      - **D2.2 — Certified branch-and-bound bound: COMPLETE; COMMITTED AT
        `c79b60d`.**
        Authorized test-only scope: deterministic certified branch-and-bound
        over the WR/Borrow domain using the D2.1 interval evaluator; verified
        scalar incumbents; sound strict feasibility and non-improving pruning;
        retained unresolved/uncertain/failed upper bounds; explicit unsupported
        statuses; focused unit/integration tests; no production, canonical, or
        existing optimizer changes.
        Implementation:
        `tests/support/ern/part52_workbook_certified_optimizer.py` applies a
        deterministic initial scalar grid or verified supplied candidates,
        exact-rational midpoint subdivision, best-first box processing, and
        deterministic node/interval/scalar budgets without a wall-clock
        timeout. Statuses are `CERTIFIED_GAP`, `CERTIFIED_UPPER_ONLY`,
        `UNRESOLVED`, and `UNSUPPORTED`; no global-correctness label is emitted.
        Focused unit and integration tests use synthetic callbacks and the
        actual D2.1 active evaluator, including LTV crossing zero and retained
        evaluation failures.
        Validation: focused D2.2 tests pass (`23 passed`); the full default
        suite passes (`3173 passed, 132 skipped`); contract tests pass (`22
        passed`); `ruff check .`, `mypy --strict .`, and `git diff --check`
        pass. A default active run returned `CERTIFIED_GAP` at tolerance `1e-3`
        in 4.181 seconds with 126 processed boxes, 126 interval evaluations,
        119 scalar evaluations, 9 unresolved boxes, lower bound `0.0384375`,
        upper bound `0.039375`, and gap `0.0009375`; a `1e-4` tolerance run
        returned `UNRESOLVED` after exhausting the 256-node/256-interval budget
        in 8.400 seconds with gap `0.0001171875`. Independent review and
        acceptance are complete; the approved change was committed at
        `c79b60d`.
      - **D2.3 — Adversarial and regression validation: COMPLETE; COMMITTED AT
        `5d21855`.**
        Authorized test-only scope: adversarial/regression validation of the
        committed D2.2 optimizer; no production, canonical-fixture, acceptance,
        or D2.2 implementation changes.
        Implementation:
        `tests/unit/ern/test_part52_workbook_certified_adversarial.py`
        deterministically covers narrow/disconnected feasible regions missed by
        the initial grid, retained unresolved high pockets, high-Borrow%
        non-monotonic feasibility, equality and strict-violation boundaries for
        min net worth, terminal net worth, maximum LTV, and Borrow%, unresolved
        LTV denominator intervals, scalar-budget exhaustion, early gap
        termination with an unprocessed root, failed-child upper-bound
        retention, malformed specifications, and unsupported interval branches.
        `tests/integration/ern/test_part52_workbook_certified_adversarial.py`
        uses the actual active evaluator on copied specifications: one relaxes
        maximum LTV to `1.01` to exercise non-monotonic high-Borrow% growth near
        WR `0.0463`, and one uses a near-zero `B5` with zero net-worth limits to
        exercise an unresolved LTV denominator without false infeasibility
        pruning.
        `tests/functional/ern/test_part52_workbook_certified_adversarial_research.py`
        contains two expensive manual runs marked `research_validation`; they
        check certificate properties against the known strictly feasible point
        WR `0.0390831346512` and Borrow% `0.4107749409173`. They are skipped by
        default. Implementation validation did not execute them with
        `RUN_ERN_E2E=1`; the reproducible manual command is in
        `docs/DEVELOPMENT.md`. Independent D2.3 review executed both functions
        directly without setting `RUN_ERN_E2E=1`: default returned
        `CERTIFIED_GAP` with gap `0.0009375`, and extended returned
        `CERTIFIED_GAP` with gap `0.000087890625`.
        Validation: focused D2.3 tests pass (`27 passed`); implementation
        validation reports the full default suite as `3200 passed, 134 skipped`
        in `413.99` seconds; independent review reports combined D2.3, D2.1, and
        D2.2 tests (`105 passed, 2 skipped`), contract tests (`22 passed`), and
        `ruff check --no-cache .`, `mypy --strict .`, and `git diff --check`
        passing. The full default suite remains implementation-reported and was
        not independently rerun during D2.3 review. Independent review and
        acceptance are complete; the approved change was committed at
        `5d21855`.
      - **D2.4 — Documentation, status, and review closure: IMPLEMENTATION AND
        CLOSURE WORK COMPLETE; PENDING INDEPENDENT REVIEW AND ACCEPTANCE.**
        Authorized documentation-only scope: update TODO status, document the
        certified optimization objective, decision variables, search domain,
        feasibility constraints, interval branch-and-bound, bound/gap/status
        semantics, active-model scope, and certificate limitations in
        `docs/ERN_METHODOLOGY.md`; record D2 design decisions, rationale,
        assumptions, and non-goals in `docs/DECISIONS.md`; document focused
        D2.1/D2.2/D2.3, contract, and manual research-validation commands and
        exclusions in `docs/DEVELOPMENT.md`; reconcile cross-document status
        and distinguish implementation-reported full-suite results from
        independently reviewed focused validation. No production, optimizer,
        canonical, fixture, classification, acceptance-matrix, or test changes
        are required. D2.4 was recorded in progress while the documentation and
        validation closure work was performed and is now complete for
        independent review.
        Validation: focused D2.1 tests pass (`55 passed`), focused D2.2 tests
        pass (`23 passed`), focused D2.3 tests pass (`27 passed`), contract
        tests pass (`22 passed`), and the research-validation module collects
        exactly the two documented manual tests while skipping them by default
        without `RUN_ERN_E2E=1`; the manual workload was not executed during
        D2.4 validation. `ruff check --no-cache .`, `mypy --strict .`, and
        `git diff --check` pass. D2.4 commit is not authorized pending
        independent review and acceptance.
- Authorization: Phases A, B1, B2, and C are complete. D1 and D2.1–D2.3 are
  complete and committed. D2.4 implementation and closure work is complete
  pending independent review and acceptance; commit is not authorized.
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
  - Expanded formula/evaluator coverage: workbook-independent and recovered
    workbook-dependent D1 coverage is complete and committed.
  - Public or research-facing API: no consumer or concrete use case is
    established, and a public API would blur the workbook-reproduction versus
    production-ERN distinction.
  - Integration with production Part 52 execution: Phase B1 requires an
    independent evaluator; integrating it into production would remove the
    independent-oracle property.
  - Global optimality proof, certified scan resolution outside the D2 active
    `B25=3` model and configured search domain, and exact GRG iteration replay:
    D2.1–D2.3 provide an active-scope certified bound and regression evidence,
    but a general global-optimality proof and GRG replay remain accepted
    non-goals for project acceptance.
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
