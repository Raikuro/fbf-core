# Architectural Decisions

The decisions, accepted limitations, and scope exclusions in force today. Each
record states the choice, why it was made, and what a maintainer must respect.

This document does not grow with history:

- When a decision changes, rewrite its record in place. When it no longer applies,
  delete it. Git keeps the old text.
- Keep a record short. Methodology, results, and evidence belong in
  [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) or in the fixtures, and unfinished work
  in [`improvements/`](../improvements/README.md).

---

## Decision Index

Cite decisions by number. A new decision takes the next number, D044, with the heading
`## Dnnn. <Title>` and a row here. Numbers of deleted decisions are not reused.

| No. | Decision |
|---|---|
| D001 | [Semantic Equivalence for Soft-Delete Restoration](#semantic-equivalence-for-soft-delete-restoration) |
| D002 | [Optional Maximum Drawdown](#optional-maximum-drawdown) |
| D003 | [Explicit Metric Direction in Strategy Ranking](#explicit-metric-direction-in-strategy-ranking) |
| D004 | [Arrays-Only Configuration Model](#arrays-only-configuration-model) |
| D005 | [Multi-Horizon Execution](#multi-horizon-execution) |
| D006 | [Policy Instance Sharing](#policy-instance-sharing) |
| D007 | [Changes in Results Need Approval and Evidence](#changes-in-results-need-approval-and-evidence) |
| D008 | [ERN Oracle as Canonical Ground Truth](#ern-oracle-as-canonical-ground-truth) |
| D009 | [Evaluation Dimensions vs Simulation Dimensions](#evaluation-dimensions-vs-simulation-dimensions) |
| D011 | [Binary CAPE Classification for Part 20](#binary-cape-classification-for-part-20) |
| D015 | [Experiment E Excel Verification Is an On-Demand Shared-Source Calculation Cross-Check](#experiment-e-excel-verification-is-an-on-demand-shared-source-calculation-cross-check) |
| D016 | [Differences from Published Values Are Expected and Classified](#d016-differences-from-published-values-are-expected-and-classified) |
| D023 | [Maximum LTV and Debt Failure](#maximum-ltv-and-debt-failure) |
| D025 | [Part 52: Index-Level Drawdown and Repayment Triggers](#part-52-index-level-drawdown-and-repayment-triggers) |
| D028 | [Part 52: Borrow% Budget Base](#part-52-borrow-budget-base) |
| D030 | [Part 52 Solver Reproduction Scope and Boundaries](#part-52-solver-reproduction-scope-and-boundaries) |
| D031 | [Part 52 Workbook Evidence Recovery](#part-52-workbook-evidence-recovery) |
| D032 | [Part 52 GRG-Style Solver Fidelity](#part-52-grg-style-solver-fidelity) |
| D033 | [Part 52 Certified Optimization](#part-52-certified-optimization) |
| D035 | [Debt Known-Answer Cases Live with the Independent Recurrence Reference](#debt-known-answer-cases-live-with-the-independent-recurrence-reference) |
| D036 | [Execution Engine: Numba-only](#execution-engine-numba-only) |
| D037 | [Adopt the Shared Agent Workflow](#d037-adopt-the-shared-agent-workflow) |
| D038 | [LibreOffice Is Not a Dependency](#d038-libreoffice-is-not-a-dependency) |
| D040 | [Run CI Only for Releases and Use Development Versions](#d040-run-ci-only-for-releases-and-use-development-versions) |
| D042 | [Exact Global Optimum of the Recovered Part 52 Instance](#d042-exact-global-optimum-of-the-recovered-part-52-instance) |
| D043 | [One Public Builder for Every Study](#d043-one-public-builder-for-every-study) |
---

## Semantic Equivalence for Soft-Delete Restoration

**Decision:** Persistence IDs are storage-generated UUIDs, incidental to
identity. Restoring a soft-deleted entity requires semantic equivalence of its
content fields, not ID matching.

**Why:** Matching an ID alone could resurrect an unrelated row. Identity is
determined by configuration fields such as name, revision, description,
dataset configuration, and policy definitions. Timestamps, UUIDs, durations,
and simulation results are provenance or outputs, not identity.

**Consequence:** Every future persisted entity must define its explicit
equivalent-field set.

---

## Optional Maximum Drawdown

**Decision:** Maximum drawdown and per-month drawdown are optional values.
`None` denotes unavailable; `0.0` denotes a measured path with no decline.
Aggregation excludes unavailable observations and returns `None` when no
observation is usable. Consumers display `N/A`.

**Why:** Some simulation shapes, such as single-month or empty paths, cannot
establish a drawdown. Reporting them as zero would fabricate a measured value
and distort cross-strategy comparisons.

**Consequence:** Persistence and presentation code must preserve `None`.

---

## Explicit Metric Direction in Strategy Ranking

**Decision:** `StrategyComparator` ranks each metric according to an explicit
`MetricDirection` (`MAXIMIZE` or `MINIMIZE`) declared in its
`MetricDefinition`. The comparator never infers direction from metric names and
applies no implicit default. Metrics referenced by a `RankingRule` must be
declared exactly once; unavailable (`None`) values sort after every measured
value regardless of direction.

**Why:** Descending numeric ordering is correct for metrics such as success
rate or final wealth, but wrong for loss magnitudes such as maximum drawdown.
A single global ordering would silently invert the meaning of some metrics.
Explicit per-metric direction keeps the ranking contract auditable and avoids
metric-specific special cases.

**Consequence:** Callers must declare a direction for every metric they rank.
`max_drawdown` is declared `MINIMIZE` because it is a positive loss magnitude.
Each metric also declares its aggregation, mean or worst; worst takes the highest
value for `MINIMIZE` and the lowest for `MAXIMIZE`. `None` observations are
excluded and an all-unavailable aggregate remains `None`.

---

## Arrays-Only Configuration Model

**Decision:** Parameter arrays form a Cartesian product. Alternatively,
`allocation_policy.configurations` lists constrained policy tuples, each crossed
with the remaining study axes. Each tuple may declare its own policy type and
otherwise inherits `allocation_policy.type`. The two forms are mutually exclusive.
There is no base/fallback configuration or `parameters` section.

**Why:** Part 19/20 glidepaths require constrained `(start, end, slope, mode)`
tuples so each slope matches its spread.

**Consequence:** Single-value axes use one-element arrays; `optimize` requires
exactly one value per axis.

**Public API:** The parameter-configuration and sweep surface exposed at Tier 1
is `StudyConfiguration`, `ParameterConfiguration`, `ParameterAxis`, and
`ParameterSweepEngine` (all re-exported from `fbf.core.study`). Study YAML is
the sole source of study-definition parameters; no command parses study YAML
directly — `build_study_plan` normalizes it into a `ResearchPlan` of
`PlannedSimulationUnit` values.

---

## Multi-Horizon Execution

**Decision:** Execute the longest horizon per family and derive shorter
horizons by truncation. Derived results reuse identical objects. Work is split
into cohort-aligned slices and merged in plan order.

**Why:** Shorter horizons are prefixes of the longest one, so derivation cuts
month-work by about 3× without changing semantics. Whole-plan materialization
would hold about 0.37 MiB per unit, roughly 110 GiB for a full ERN grid; sliced
dispatch bounds peak memory.

**Consequence:** Each Core call executes sequentially in one process. A consumer
may run multiple calls in separate processes.

---

## Policy Instance Sharing

**Decision:** Reuse one policy instance per distinct parameter value rather
than creating a fresh object per simulation unit.

**Why:** Parameterized studies repeat policy values across units. Sharing
replaces about 626k objects with roughly 14 instances and cuts plan-build RSS by
about 46%.

**Consequence:** Policies must remain stateless for sharing to be safe.

---

## Changes in Results Need Approval and Evidence

**Decision:** Code may be cleaned up and corrected freely while simulation
results stay equal. A change that alters results needs the owner's approval and
evidence from an oracle, a source, or a test showing why the new result is right.

---

## ERN Oracle as Canonical Ground Truth

**Decision:** The independent ERN and workbook oracles are canonical ground
truth for their respective methodologies. Production conformance is validated
against independent `Decimal` or hand-calculated oracles, not by routing
production through a second engine.

**Why:** SWR research requires exact expected values. A discrepancy between
production and an independent oracle is a defect. A difference from a published
article value is classified under [D016](#d016-differences-from-published-values-are-expected-and-classified).

**Consequence:** ERN E2E gates are opt-in. Float boundary divergences are
documented and pinned. A comparison based on T+1 terms and a multiplicative fee
is not a validation target and must not determine production expected values.

---

## Evaluation Dimensions vs Simulation Dimensions

**Decision:** `final_value_target` is an evaluation dimension, not a simulation
dimension. It must not participate in trajectory identity and must not cause
additional trajectory execution.

**Why:** A trajectory is defined by start cohort/date, allocation and
withdrawal parameters, initial wealth, initial portfolio, and other
state-affecting inputs. `final_value_target` is a post-simulation
classification check; it does not affect monthly state.

The executor deduplicates contexts that share trajectory parameters but differ
only in target. The final-value check runs per target after path evaluation.
Compute time is therefore nearly constant in the number of targets.

**Alternatives rejected:** Separating `TrajectoryPlan` from `EvaluationPlan`
was rejected because the measured overhead did not justify the API complexity
and correctness risk.

**Consequence:** Future evaluation-only dimensions must follow the same
pattern. The generic Numba fixed-real path uses the workbook recurrence for
every context regardless of target.

---

## D016. Differences from Published Values Are Expected and Classified

**Decision:** Different data, cutoffs, and unstated conventions give different
results in every article, so a difference is expected. Classify each difference
with its evidence; `unattributed` is a valid class. Never change an anchor, a
threshold, or data to remove a difference. A controlled comparison does not
prove cause. A closed difference may be investigated again at any time. Values
from a small analytical reconstruction or diagnostic run are not acceptance.
See [ERN methodology](ERN_METHODOLOGY.md#part-1920-residual-differences).

## Binary CAPE Classification for Part 20

**Decision:** Part 20 uses a binary CAPE classification (HIGH/LOW) that differs
from the four-level model at the `CAPE=20` boundary.

**Why:** Part 20 splits cohorts into `HIGH: CAPE > 20` and `LOW: CAPE <= 20`.
The four-level model classifies `CAPE=20` as HIGH, while the binary model
classifies it as LOW. The difference is intentional.

**Consequence:** `CapeBinary`/`classify_cape_binary()` and
`CapeRegime`/`classify_cape_regime()` coexist independently. Missing CAPE
values fail fast rather than defaulting to a regime.

---

## Experiment E Excel Verification Is an On-Demand Shared-Source Calculation Cross-Check

**Decision:** `tools/ern/build_part20_experiment_e_workbook.py` generates the
formula-driven Experiment E workbook and its manifest on demand, and
`tools/ern/validate_part20_experiment_e_workbook.py` validates them. They are
transient files under the ignored `build/ern/part20_experiment_e/`, never
repository deliverables. Published anchors appear only on the `Source` sheet;
every calculated output is a live formula.

**Why:** A second calculation engine makes the arithmetic auditable in spreadsheet
formulas. The workbook shares the article-derived inputs with Python, so it is a
calculation cross-check, not independent evidence of the article tables.

**Consequence:** The article remains the authority for published values. See
[`EXPERIMENT_E_WORKBOOK.md`](EXPERIMENT_E_WORKBOOK.md) for structure and
validation, and [D038](#d038-libreoffice-is-not-a-dependency) for recalculation.

---

## Maximum LTV and Debt Failure

**Decision:** The maximum LTV (loan divided by portfolio) is configurable and defaults to
100%. A path that exceeds it in any month is a failure, dated at the first such month, even
if the portfolio recovers later. With the default, that means debt above the portfolio.
Without enforcement, the path is still calculated to the end but stays a failure. The
canonical Part 49 uses the default and does not enforce a 75% limit.

**Why:** Part 49 says of a loan that passes the portfolio that "you would have wiped out your
portfolio" and that the later recovery "is irrelevant". It simulates no forced sale: its
charts continue for 30 years, and 75% is only the example of one broker. A lower limit is a
legitimate, stricter study.

**Consequence:** Such a path ends with the state `ltv_exceeded`, and its failure month can be
earlier than its last calculated month. With enforcement, a limit of 100% sells everything and
the path ends as `depleted`. In the shipped studies, 39 of the 10,434 runs of Part 49 fail, and
none of Part 52. The 50% bound of the Part 52 optimizer is a separate setting.

---

## Part 52: Index-Level Drawdown and Repayment Triggers

**Decision:** Both the drawdown trigger and the fresh-ATH repayment trigger use
the S&P 500 TR index, not the simulated portfolio.

**Why:** ERN defines the triggers against the real S&P 500 TR ATH.

**Consequence:** No portfolio-peak state is needed. The kernel compounds the drawdown
from the equity index levels, starting at zero in the first month of each trajectory, and
repays when it returns to zero. It does not read `MarketSnapshot.running_ath` or `is_ath`,
so a peak before retirement does not count.

---

## Part 52: Borrow% Budget Base

**Decision:** Borrow% is the share of the monthly budget funded by the loan,
where `budget = initial_wealth × withdrawal_rate / 12`.

**Why:** ERN calibrates the withdrawal rate against the initial portfolio, and
the solver maximizes WR subject to constraints, which requires a fixed budget
base.

**Consequence:** Budget is computed from initial wealth, not current portfolio
value, so it stays constant across periods.

---

## Part 52 Solver Reproduction Scope and Boundaries

**Decision:** The Part 52 Solver reproduction is test-only evidence for the
recovered workbook model, not production ERN methodology. It reproduces the recorded
active optimum and the formulas behind the cached scenario summaries.

**Why:** The workbook evidences exactly one Solver target. Its named scenario blocks,
loan alternatives, and unnamed Store Results blocks are cached results without
independent Solver configuration, so treating them as targets would add unvalidated
scope.

**Consequence:** Canonical acceptance is only the A2/A3/A10 feasibility surface described in
[ERN methodology](ERN_METHODOLOGY.md#part-52--timing-leverage-in-retirement). A
public API for the solvers, or their integration into production, needs its own
scope and design decision. The model and results are in
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#part-52-workbook-solver-model).

---

## Part 52 Workbook Evidence Recovery

**Decision:** `Timing-Leverage-Calc.xlsx`, identified by the SHA-256 in
[`DATASETS.md`](../DATASETS.md#3-canonical-source-policy), is the authority for the
Part 52 Solver evidence. `tools/ern/extract_part52_solver_spec.py` extracts it
deterministically into the committed `tests/fixtures/ern/part52_solver_*` fixtures.

**Why:** Committed fixtures let the reproduction run from a clean checkout, and
byte-for-byte validation ties them to the workbook.

**Consequence:** Never edit those fixtures by hand. The four unnamed Store Results
blocks stay classified as non-authoritative cached summaries: only two of their 26
columns reproduce fully under the current model.

---

## Part 52 GRG-Style Solver Fidelity

**Decision:** The test-only solver in
`tests/support/ern/part52_workbook_grg_solver.py` reproduces the recorded optimum
with the recovered Solver settings. It does not replay Frontline's GRG iterations.

**Why:** Replay is impossible from the available evidence: the workbook stores no
iteration trail or starting point, and the GRG internals are proprietary.

**Consequence:** Only the status `kkt_certified` means convergence, and it proves a
local optimum, never a global one. Tolerances, finite-difference steps, and
restoration rules are implementation choices, not Frontline semantics. With the
default configuration, `B25=4` ends in `restoration_failed`; this is an accepted
limitation.

---

## Part 52 Certified Optimization

**Decision:** A separate test-only branch-and-bound layer certifies bounds on the
maximum withdrawal rate for the recovered `B25=1..4` and `M36=0..1` models. Its
primary cohort is `1965-10..1995-10`; `1929-08..1959-08` serves only as containment
and branching evidence. Widening the domain to WR `0.10` or tightening the tolerance
to `1e-4` requires explicit configuration.

**Why:** Outward-rounded interval arithmetic gives sound bounds for every branch,
including those that [D042](#d042-exact-global-optimum-of-the-recovered-part-52-instance)
does not cover.

**Consequence:** Read the statuses literally. `CERTIFIED_GAP` is epsilon-optimality
only for the configured domain, model, and tolerance. `UNRESOLVED`,
`CERTIFIED_UPPER_ONLY`, `CONTAINMENT_FAILURE`, and `UNSUPPORTED` certify neither
optimality nor infeasibility. The configured domain is an implementation assumption,
not a workbook limit. The full contract is in the docstrings of
`tests/support/ern/part52_workbook_certified_optimizer.py` and
`tests/support/ern/part52_workbook_interval_evaluator.py`.

**Accepted limitations:**

- An annual rate of exactly `-1` can be rejected when outward rounding puts the
  interval below `-1`. Validation and branch evaluation both fail closed.
- At Decimal precision 2 the certification status can vary, because candidate
  discovery uses the scalar evaluator. Containment is unaffected.
- The input-digit limit applies to the supplied representation, so `0.0150` can be
  rejected although an equal, shorter `0.015` is accepted.

---

## Debt Known-Answer Cases Live with the Independent Recurrence Reference

**Decision:** Known-answer debt transitions and sequences live with the
independent Decimal recurrence reference in
`tests/unit/execution/debt_recurrence_reference.py`, and executor tests compare
production kernels against it or against a hand calculation.

**Why:** A test that never calls production proves nothing about it. The reference uses the
kernel's monthly order, so it checks the arithmetic, not whether the order is right.

**Consequence:** Add debt known-answer cases to that reference and its comparison
tests. The reference is maintained independently and is never derived from
production code.

---

## Execution Engine: Numba-only

**Decision:** Numba is the sole production execution engine. There is no `Decimal`
engine, backend or strategy selector, worker-count option, or parallel executor
inside Core. Consumers may run separate processes over cohort batches.

**Why:** Two engines mean divergent recurrences, different fee and timing semantics,
and ambiguous fallbacks. Numba plus independent oracles avoids that and makes
unsupported configurations fail explicitly.

**Alternatives rejected:** Deprecated selector aliases, an automatic fallback that
hides capability gaps, and silent approximation of unsupported workloads.

**Consequence:** One fail-closed dispatcher selects a Numba executor for the complete
plan. Unsupported configurations raise `UnsupportedConfigurationError`; missing Numba
raises a `ModuleNotFoundError` with installation guidance.

---

## D037. Adopt the Shared Agent Workflow

**Decision:** The general way of working lives only in the private repository
`Raikuro/superagente-web`, cloned next to this one. [`AGENTS.md`](../AGENTS.md)
references it, holds the rules specific to this repository, and wins where they
differ. Claude Code coordinates: it reviews diffs, runs the gate, and commits.
External agent CLIs implement assignments on their free tiers; Claude subagents are
the last resort.

**Why:** One copy serves every project and computer. The owner wants external CLIs to
implement.

**Alternatives rejected:** A copy in each repository, because every change must then be
repeated. A Git submodule, because it needs a pinned commit in every repository and
breaks public clones. Moving `.claude/agents/` and `tools/` out, because Claude Code
reads agents from the project and the gate must work in a public clone. Paid tiers.

**Consequence:** Never buy credits, enable paid overage, add a payment method, or
switch to a paid API key. Public contributors cannot see the general guides, so
`AGENTS.md` must be enough on its own. The reference is not pinned: a change there
applies to every project at once. Rewriting history, tagging, and publishing need the
owner's explicit authorization.

---

## D038. LibreOffice Is Not a Dependency

**Decision:** No tool or test may require LibreOffice. The Experiment E builder writes
formulas only. The validator checks the manifest and formulas, and checks calculated
values only when given a copy saved by a spreadsheet application (`--recalculated`).

**Why:** The suite must run on any machine, including CI.
`tests/unit/research/test_part20_experiment_e.py` verifies the same 18 anchors with an
independent recurrence.

**Alternatives rejected:** Installing LibreOffice in CI, or skipping the tests when it
is missing. Both keep the dependency.

**Consequence:** Anyone who changes the workbook's formulas must check a recalculated
copy by hand, including anchor mutation, input sensitivity, and ordering.

---

## D040. Run CI Only for Releases and Use Development Versions

**Decision:** Tests run locally during development and on GitHub only for releases:
`.github/workflows/ci.yml` runs on `v*` tags and by manual start, not on pushes or
pull requests. The three FBF packages stay at `0.1.0.dev0` until the owner releases
0.1.0.

**Why:** Running CI on every push repeats the local gate and costs agent tokens. A
development version does not claim to be released.

**Alternatives rejected:** `0.1.0-SNAPSHOT`, because it is not a valid Python version.

**Consequence:** Between releases nothing checks Python 3.13 or a clean environment
automatically. Start the workflow by hand after a risky dependency or packaging change.

---

## D042. Exact Global Optimum of the Recovered Part 52 Instance

**Decision:** The global optimum is proved for one instance, frozen in
`research/part52_global_optimality/stage0/`: cohort `1965-10..1995-10`, `B25=3`,
`M36=0`, in exact rational arithmetic over the recovered decimal strings. Floats only
propose witnesses; a checker that never calls the solver proves them with exact
fractions. The result and proof are in
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#part-52-exact-global-optimum).

**Why:** The interval search of [D033](#part-52-certified-optimization) certifies only
epsilon-optimality inside a bounded domain.

**Alternatives rejected:** Tightening the interval search, because it never reaches a
zero gap. Numerical sampling, because it proves nothing between points. Minimizing
every cell exactly, because it takes about two minutes and only the best cell needs its
exact minimum.

**Consequence:** The proof does not cover other `B25` or `M36` values, other cohorts, or
Excel's binary doubles, and extending it is not planned: for `B25=4` the branches depend
on the decision variables, and for `M36=1` the monthly debt rate is irrational. The
certificate is test-only.

---

## D043. One Public Builder for Every Study

**Decision:** A study declares its kind through its sections, including `omy`;
there is no kind field. Consumers build all shipped studies through
`build_study_plan` and never detect the study kind. The Part 3 CAPE manifest is
used only to aggregate results by regime. It labels a cohort with its retirement
month, one month after the start date that the builder gives to the same cohort.
Without explicit bounds, both cover the same retirements.

**Why:** Simulation inputs can be derived from the study configuration and
market data; CAPE regime metadata does not change windows, portfolios, or results.

**Consequence:** An `omy` study uses its own original wealth, also as the withdrawal
base, instead of the `initial_wealth` argument. A setting that an `omy` study does not
support, such as debt, raises `ValueError`.
