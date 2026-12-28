# Architectural Decisions

Durable decisions, accepted limitations, and scope exclusions whose rationale
should survive implementation churn. Each record states the choice, why it was
made, and the consequence a future maintainer must respect. Historical context
is retained only where needed to explain a durable decision or limitation;
completed phase logs, test-validation reports, and implementation narratives
are not maintained here. Unfinished intended actionable work belongs in
`improvements/`; accepted limitations and scope exclusions belong in this document.

---

## Decision Index

Cite decisions by number. New decisions are appended with the heading
`## Dnnn. <Title>` and a row here. Earlier headings keep their original text so
existing links still work.

| No. | Decision |
|---|---|
| D001 | [Semantic Equivalence for Soft-Delete Restoration](#semantic-equivalence-for-soft-delete-restoration) |
| D002 | [Optional Maximum Drawdown](#optional-maximum-drawdown) |
| D003 | [Explicit Metric Direction in Strategy Ranking](#explicit-metric-direction-in-strategy-ranking) |
| D004 | [Arrays-Only Configuration Model](#arrays-only-configuration-model) |
| D005 | [Multi-Horizon Execution](#multi-horizon-execution) |
| D006 | [Policy Instance Sharing](#policy-instance-sharing) |
| D007 | [Frozen Layers](#frozen-layers) |
| D008 | [ERN Oracle as Canonical Ground Truth](#ern-oracle-as-canonical-ground-truth) |
| D009 | [Evaluation Dimensions vs Simulation Dimensions](#evaluation-dimensions-vs-simulation-dimensions) |
| D010 | [Explicit Configuration Mode for Constrained Parameter Tuples](#explicit-configuration-mode-for-constrained-parameter-tuples) |
| D011 | [Binary CAPE Classification for Part 20](#binary-cape-classification-for-part-20) |
| D012 | [Experiment E Presets Remain Research-Adapter Only](#experiment-e-presets-remain-research-adapter-only) |
| D013 | [Experiment E Case Study Uses the Fee-Free Table Convention](#experiment-e-case-study-uses-the-fee-free-table-convention) |
| D014 | [Experiment E Withdrawal-Source Anchors Are Net Asset-Funding Shares](#experiment-e-withdrawal-source-anchors-are-net-asset-funding-shares) |
| D015 | [Experiment E Excel Verification Is an On-Demand Shared-Source Calculation Cross-Check](#experiment-e-excel-verification-is-an-on-demand-shared-source-calculation-cross-check) |
| D016 | [Part 19/20 Difference-Attribution Variants Are Internal Audit Hypotheses](#part-1920-difference-attribution-variants-are-internal-audit-hypotheses) |
| D017 | [Part 19/20 Residual Anchor Attribution Closure](#part-1920-residual-anchor-attribution-closure) |
| D018 | [Part 3 Historical Provenance Limitations](#part-3-historical-provenance-limitations) |
| D019 | [Historical FFR Provenance Limitation](#historical-ffr-provenance-limitation) |
| D020 | [Part 42 Accumulation Temporal Semantics](#part-42-accumulation-temporal-semantics) |
| D021 | [Part 42 Published-Table Audit Retirement](#part-42-published-table-audit-retirement) |
| D022 | [Part 49 Debt Temporal Semantics](#part-49-debt-temporal-semantics) |
| D023 | [Part 49 LTV Enforcement](#part-49-ltv-enforcement) |
| D024 | [Part 49.1 Analytical Reproduction Is Not Canonical Validation](#part-491-analytical-reproduction-is-not-canonical-validation) |
| D025 | [Part 52: Index-Level Drawdown and Repayment Triggers](#part-52-index-level-drawdown-and-repayment-triggers) |
| D026 | [Part 52: Loan Repayment as Explicit Pipeline Step](#part-52-loan-repayment-as-explicit-pipeline-step) |
| D027 | [Part 52: Periodic LTV Evaluation](#part-52-periodic-ltv-evaluation) |
| D028 | [Part 52: Borrow% Budget Base](#part-52-borrow-budget-base) |
| D029 | [Part 52: Full-Universe Eligibility Is Diagnostic-Only](#part-52-full-universe-eligibility-is-diagnostic-only) |
| D030 | [Part 52 Solver Reproduction Scope and Boundaries](#part-52-solver-reproduction-scope-and-boundaries) |
| D031 | [Part 52 Workbook Evidence Recovery](#part-52-workbook-evidence-recovery) |
| D032 | [Part 52 GRG-Style Solver Fidelity](#part-52-grg-style-solver-fidelity) |
| D033 | [Part 52 Certified Optimization](#part-52-certified-optimization) |
| D034 | [Simulation Contract Ownership](#simulation-contract-ownership) |
| D035 | [Legacy Debt Fixture Retirement](#legacy-debt-fixture-retirement) |
| D036 | [Execution Engine: Numba-only](#execution-engine-numba-only) |
| D037 | [D037. Adopt the Shared Agent Workflow](#d037-adopt-the-shared-agent-workflow) |
| D038 | [D038. LibreOffice Is Not a Dependency](#d038-libreoffice-is-not-a-dependency) |
| D039 | [D039. Delegate Implementation to Free-Tier Agent CLIs](#d039-delegate-implementation-to-free-tier-agent-clis) |
| D040 | [D040. Run CI Only for Releases and Use Development Versions](#d040-run-ci-only-for-releases-and-use-development-versions) |
| D041 | [D041. Reference the General Instructions from a Separate Repository](#d041-reference-the-general-instructions-from-a-separate-repository) |
| D042 | [D042. Exact Global Optimum of the Recovered Part 52 Instance](#d042-exact-global-optimum-of-the-recovered-part-52-instance) |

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
Historical records that stored zero before this distinction existed remain
unchanged; they cannot be distinguished retroactively.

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
Aggregation remains direction-independent: `None` observations are excluded
from averages and an all-unavailable aggregate remains `None`.

---

## Arrays-Only Configuration Model

**Decision:** Study configurations use arrays of values for parameterized
studies. There is no base/fallback/override duality and no `parameters`
section. The sole materialization path is the Cartesian product of
`nominal_rates`, `real_rates`, and `inflation_rates`. `StudyConfiguration` has
a singular `dataset:` field and a mandatory `policy.type`.

**Why:** Base scalars with array overrides make precedence ambiguous. Arrays
are simpler: `equity_allocation: [0.60, 0.75, 0.90]` crosses every value.

**Consequence:** Single-value studies use one-element arrays. `optimize`
requires exactly one value per array. There is no compatibility with earlier
configuration formats.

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

**Why:** Derivation cuts month-work by about 3× without changing semantics
(historical measurement: for example 169M → 56M months). Whole-plan
materialization would hold about 0.37 MiB per unit (historical measurement),
extrapolating to roughly 110 GiB for a full ERN grid; sliced dispatch bounds
peak memory.

**Consequence:** Numba execution uses slice-based dispatch. Cohorts are never
split. Process-parallel execution is not a production strategy.

---

## Policy Instance Sharing

**Decision:** Reuse one policy instance per distinct parameter value rather
than creating a fresh object per simulation unit.

**Why:** Parameterized studies repeat policy values across units. Sharing
reduced about 626k objects to roughly 14 instances and plan-build RSS by 46%
(historical measurement).

**Consequence:** Policies must remain stateless for sharing to be safe.

---

## Frozen Layers

**Decision:** Core simulation semantics are frozen. New behaviour is added
through policy interfaces, strategy protocols, persistence codecs, and
consumer layers, not by ad hoc changes to the simulation pipeline.

**Why:** This prevents accidental coupling between simulation semantics and
presentation or I/O concerns.

**Consequence:** A new capability must fit a defined seam or require an
explicit architectural decision.

---

## ERN Oracle as Canonical Ground Truth

**Decision:** The independent ERN and workbook oracles are canonical ground
truth for their respective methodologies. Production conformance is validated
against independent `Decimal` or hand-calculated oracles, not by routing
production through a second engine. The historical published-ERN comparison
used T+1 terms and a multiplicative fee; that comparison is retired and is not
an active validation target. It remains historical methodology context only and
must not determine production expected values.

**Why:** SWR research requires exact expected values. Oracle comparison uses
exact `Decimal` equality; a discrepancy is a defect, not a tolerance issue.
Independent oracles make correctness verifiable without a parallel production
engine.

**Consequence:** ERN E2E gates are opt-in. The float64 Numba engine is the sole
production path. Float boundary divergences are documented and pinned. The
retired T+1/multiplicative-fee comparison is not reinstated as an oracle or
production baseline.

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
Measured compute time was nearly constant across 0, 1, 2, and 5 targets; the
small total increase came from iterating expanded context lists, not from
re-simulating trajectories.

**Alternatives rejected:** Separating `TrajectoryPlan` from `EvaluationPlan`
was rejected because the measured overhead did not justify the API complexity
and correctness risk.

**Consequence:** Future evaluation-only dimensions must follow the same
pattern. The generic Numba fixed-real path uses the workbook recurrence for
every context regardless of target; earlier target-dependent recurrence
selection was a defect.

---

## Explicit Configuration Mode for Constrained Parameter Tuples

**Decision:** The study builder supports `allocation_policy.configurations` for
declaring constrained parameter tuples as an alternative to the Cartesian
product of independent axes.

**Why:** Part 19/20 glidepath studies require specific `(start, end, slope,
mode)` combinations. A Cartesian product would generate invalid combinations,
such as slope 0.5 for a 20pp spread that should use slope 0.2.

**Consequence:** `configurations` and axis-based policy parameters are mutually
exclusive. Each explicit configuration is crossed with the remaining study
axes. The implementation is confined to the builder layer.

---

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

## Experiment E Presets Remain Research-Adapter Only

**Decision:** The four Experiment E Bear→Bull/Bull→Bear cases remain Tier 3
research-adapter trajectories. No canonical CSV selector, CLI option, or
`StudyConfiguration` preset is added for them. Consumer-facing Experiment E
presets and arbitrary synthetic input sequences are outside Core product scope
and are not pending technical work.

**Article source:** ERN Part 20, section “More on the glidepath mechanics”;
Table 01 (Bear→Bull case study); Table 05 (Bull→Bear case study).

**Project source:** `tests/fixtures/ern_part20_e2e_audit.yaml:6-9` documents that
the canonical CLI study is not extended to Experiments A–E.

**Why:** The original article presents Experiment E as a deterministic 10-year
illustrative case study with fixed inputs and two return orderings; it does not
define a canonical dataset selector, CLI workflow, or study-configuration
preset. The canonical Part 20 CLI study is the 320-cell glidepath grid and is
intentionally not extended to Experiments A–E. Core must not contain CLI or
presentation logic, and the presets are not part of the stable
`fbf.core.research` facade. Programmatic construction remains available through
the public prescribed-dataset APIs.

**Consequence:** Experiment E is exercised by the research adapter and audit
matrix only. A consumer-facing preset workflow or synthetic-sequence generator
requires a separately approved product scope and design decision; it is not
tracked as unfinished work in `improvements/`.

---

## Experiment E Case Study Uses the Fee-Free Table Convention

**Decision:** Experiment E continues to use a zero expense ratio for the
published Table 01/05 deterministic case study. The general `0.05% p.a.`
expense-ratio reference remains the historical-simulation convention and is
modeled by the Part 20 historical planner. It is not applied to the case-study
table reproduction. No separate Experiment E fee variant is introduced.

**Article source:** ERN Part 20, section “More on the glidepath mechanics”;
Table 01 (Bear→Bull case study); Table 05 (Bull→Bear case study); author comment
dated 2019-05-22 recording a general `0.05% p.a.` weighted expense-ratio
reference for the article's calculations. The deterministic Table 01/05
fee-free convention is established by independently reproducing the published
values, not by reading the comment as an explicit case-study exclusion.

**Project source:** `src/fbf/core/research/part20_experiment_e.py:163-165` uses
zero for Experiment E; `src/fbf/core/research/part20_planner.py:66-67` uses
`0.0005` for the Part 20 historical plans.

**Why:** The published Table 01/05 Year 0 post-withdrawal balances and Year 1
beginning values reconcile exactly without a fee deduction (for example,
`675,500 × 0.70 + 289,500 × 1.08 = 785,510` in Table 01). Applying the general
`0.05%` fee would not reproduce those published values. The year-end
realization convention reproduces the annual table but does not establish a
historical monthly return path.

**Consequence:** Accepted Experiment E anchors and results remain unchanged.
The zero-expense convention is source-supported for the deterministic case
study, while the general `0.05%` reference remains the historical-simulation
convention. No monthly-path model or additional fee variant is added.

---

## Experiment E Withdrawal-Source Anchors Are Net Asset-Funding Shares

**Decision:** The 18 Experiment E published anchors remain classified
`REPRODUCED` under the existing net withdrawal-source interpretation. The eight
published withdrawal-source percentages are cumulative net pre-withdrawal minus
post-withdrawal stock/bond funding shares, including rebalancing trades. They
are not portfolio allocation weights and not gross-withdrawal sale shares.
Because the article rebalances to the target at the same time as the withdrawal,
the post-withdrawal holdings are fixed by the target; the net stock/bond funding
split is therefore invariant to the order in which gross sales and purchases
are executed.

**Article source:** ERN Part 20, “The Ultimate Guide to Safe Withdrawal Rates –
Part 20: More Thoughts on Equity Glidepaths” (published 2017-09-20), Tables 01
and 05. The table columns explicitly read `Withdrawals at the beginning of the
Year — Stocks / Bonds` and `Total (%)`. The article states that “the rebalancing
to the target weights occurs every year at the same time as the withdrawals. In
other words, post-withdrawal the portfolio displays exactly the target weights.”
It also describes glidepath withdrawals as more than 60% from bonds, fixed-weight
withdrawals as more than 85% from equities, and “two years of negative
withdrawals.”

**Project source:** `tests/fixtures/ern/part20_experiment_e_primary_source.json`
records the primary-source table URLs, image SHA256 hashes and captions, exact
source cells for all 18 anchors, source subtotals, supporting quotes, and a
Table 01 Year 1 reconciliation row. The evidence is exercised by
`tests/unit/research/test_part20_experiment_e.py` and summarized in
`docs/ERN_METHODOLOGY.md`.

**Workbook check:** Direct inspection of the authorized
`SWR_Toolbox_v2.0.xlsx` (SHA-256
`d393e898a918e179d381768b187c8d5b54f58050500190b9e69403321acdf2c6`) and
`Timing-Leverage-Calc.xlsx` (SHA-256
`e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38`) found no
Experiment E or Table 01/05 labels, cells, or anchor values in either workbook.
The SWR workbook's `Case Study` sheet contains a distinct 600-month monthly
glidepath (60→80% equity over 120 months, `0.05%` fee), not the article's
10-year annual no-fee Table 01/05 case. The primary-source fixture and its
conclusions therefore cannot be independently validated from workbook cells;
the original workbooks do not conflict with them and provide no alternate
Experiment E anchor values.

**Why:** Primary-source evidence directly supports this interpretation:

- Table 01 Year 1 glidepath starts at `$472,850` stocks / `$312,660` bonds
  (`$785,510` total), withdraws `$35,700`, and rebalances to `72%` stocks. The
  resulting `$539,863` stocks / `$209,947` bonds imply net stock funding of
  `-$67,013.20` (displayed `-67,013`) and bond funding of `$102,713.20`
  (displayed `102,713`). This reconciles the negative withdrawal column and
  demonstrates that equity purchases for rebalancing are included.
- The four source subtotals (`152217 + 231023`, `327640 + 55600`,
  `215825 + 167415`, `440970 - 57730`) all equal the published total
  withdrawals of `$383,240` and quantize to the published shares at `0.1 pp`.
- Allocation-weight candidates (`initial target`, `final target`, average
  target, average actual, and dollar-weighted actual equity weights) fail all
  eight share anchors. The bull→bear static shares `115.1%` and `-15.1%` are
  outside the allocation-weight range `[0%, 100%]`.
- Gross-sale orderings (`pro-rata` stock funding `77.5–81.0%` across the four
  cases, stock-first `100%`, bond-first `0%`) fail all eight share anchors. With
  the post-withdrawal target, all orderings produce the same net funding
  attribution.
- The independent test-only annual recurrence (independent of the production
  adapter) matches all 18 anchors at declared display precision: maximum raw
  absolute residual is `$0.4227` for USD anchors and `0.0364 pp` for share
  anchors, within the respective half-quanta of `$0.50` and `0.05 pp`.

**Consequence:** No canonical anchor value, classification, production behavior,
acceptance threshold, or tolerance changes. This decision resolves the former
Experiment E ordering ambiguity; no ordering ambiguity remains.

---

## Experiment E Excel Verification Is an On-Demand Shared-Source Calculation Cross-Check

**Decision:** Generate the formula-driven Experiment E verification workbook
and provenance manifest on demand with
`tools/ern/build_part20_experiment_e_workbook.py`, and validate them with
`tools/ern/validate_part20_experiment_e_workbook.py`. The builder and validator
default to the ignored transient location
`build/ern/part20_experiment_e/`; explicit output paths remain supported. The
workbook and manifest are not repository deliverables, are not committed or
published, and are not required for normal project operation. The workbook
adapts the SWR Toolbox conceptual foundation (annual withdrawal-before-return
recurrence and asset-level rebalancing) without modifying or embedding the
original workbooks. Published anchors appear only on `Source`; all simulation,
withdrawal, comparison-calculation, and alternative-candidate outputs are live
formulas and cannot depend on published anchor values except for matching.

**Why:** A second calculation engine makes the Experiment E arithmetic and
withdrawal-ordering interpretation auditable directly in spreadsheet formulas,
and mutation tests demonstrate that calculated outputs do not use published
anchors as inputs. The workbook shares article-derived return assumptions and
anchors with Python, so it is a calculation-engine cross-check, not independent
evidence of the article tables. The article remains the published-value
authority.

**Consequence:** Generate the transient workbook with the development tool
when verification is needed or its structure or inputs change; tests generate
their own temporary workbook and manifest with `tmp_path_factory`. Keep
original workbooks untouched. Validation requires headless LibreOffice
recalculation and checks all 18 anchors, reconciliations, alternatives, input
sensitivity, and ordering invariance. The workbook is accepted as a
shared-source calculation-engine cross-check, not independent evidence of the
article tables. It does not introduce a nonzero-fee Experiment E variant and
changes no canonical anchor, classification, acceptance threshold, or
tolerance.

---

## Part 19/20 Difference-Attribution Variants Are Internal Audit Hypotheses

**Decision:** ERN's published Part 19 and Part 20 glidepath configurations are
distinct from the internal audit difference-attribution hypotheses A/B/C. ERN
publishes 24 Part 19 glidepaths (2 endpoints × 3 starting points × 2 slopes ×
2 passive/active modes) and 32 Part 20 glidepaths (the 24 plus 8 additional
paths). The internal audit hypotheses are:

- **A — execution ordering:** `return → withdrawal → rebalance`. Primary
  sources establish withdrawal-before-return, so A is rejected as ERN's method.
- **B — nominal ATH:** change the underwater/all-time-high basis to the nominal
  S&P 500 total-return index. Superseded by the author's explicit clarification
  that the ATH basis is the CPI-adjusted real total-return index using the last
  monthly close.
- **C — A plus B.** Remains withdrawn and superseded; not independently
  executed and not a candidate explanation.

**Why:** Historical V1's reorder was a structural no-op:
`MarketEvolutionStep` only revalued the portfolio at the current snapshot,
while `SimulationStateUpdateStep` advanced the snapshot later. Moving the
revaluation therefore did not apply a return before withdrawal, and V1 provided
no causal evidence about execution ordering.

A separate market-first counterfactual on the same 46 historical Experiments
A–D anchors is sensitivity evidence only. Baseline versus counterfactual
classifications are `23/3/20` versus `12/11/23`
(REPRODUCED/EXPLAINED/UNEXPLAINED). In total 33/46 anchors changed;
classifications transitioned 18 times, with 3 improvements and 15 worsenings.
Aggregate absolute error rose from `36.55` to `42.45` (Experiment C: `36.4` to
`42.2`), so the counterfactual does not explain residual differences. The
durable artifact under `tests/fixtures/ern/` retains per-anchor results and raw
per-cohort arrays with pinned dataset, manifest, canonical-audit, and selector
hashes; it is regenerated by
`tools/ern/build_part20_market_first_counterfactual.py`. It does not attribute
residual anchors or change production or canonical acceptance.

C is withdrawn and superseded. Do not reopen Variants A, B, or C without new
primary-source evidence or a newly specified independent hypothesis.

The remaining drift is not an A/C effect: it coincides with demonstrated data
and methodology changes, including cohort population growth, return coverage
through `2026-06`, prior-month CAPE conditioning, exact workbook CAPE precision,
the `0.05%` expense convention, and correction of the ATH basis. The fee
forensic at commit `0442fd7` found zero anchor changes at `0.05%` and `0.10%`
on the then-current 46 anchors, so the fee path is not a demonstrated
anchor-level cause; the exact contribution of the other factors is not
decomposed per anchor. The residual UNEXPLAINED anchors remain `UNATTRIBUTED`
accepted unresolved limitations under the
[residual-anchor closure decision](#part-1920-residual-anchor-attribution-closure).
The former Experiment E ordering question is resolved by
[`Experiment E Withdrawal-Source Anchors Are Net Asset-Funding Shares`](#experiment-e-withdrawal-source-anchors-are-net-asset-funding-shares):
the published percentages are cumulative net asset-funding shares, not
allocation weights or gross-sale ordering shares.

Primary sources establish the actual monthly ordering as withdrawal-first:

- Part 1: initial withdrawal at previous month's close; portfolio grows through
  current month; next installment and rebalancing at month end.
- Part 8: final month's withdrawal earns the final month's return because it is
  taken at the beginning of the month.
- Part 39: first withdrawal at the prior month-end; monthly rebalancing
  throughout the series, including Part 19 and Part 20.

The market-first alternative pairs withdrawal with the preceding return and is
contrary to those sources. No production recurrence, classification rule, or
acceptance criterion is changed by this ordering decision.

**Article source:** ERN Part 19, section "Simulation assumptions"; Part 19
author comment #35147 (2025-01-10); ERN Part 20, sections "More on the
glidepath mechanics" and "Back to the historical simulations: more glidepaths";
Part 20 author comment #15225 (2019-05-22).

**Project source:** Historical audit §10 at commit `0442fd7`
(`docs/research/ern_part20_e2e_audit.md`, deleted from the current tree);
`tests/functional/ern/test_part20_e2e_audit.py:791-800`;
`src/fbf/core/research/part20_aggregation.py:145-160`;
`docs/ERN_METHODOLOGY.md` §1 "Ordering and fees" and "Active-glidepath ATH".

---

## Part 19/20 Residual Anchor Attribution Closure

**Decision:** The residual-anchor investigation is closed. All 20 residual
anchors are classified `UNATTRIBUTED` and accepted as unresolved limitations.
The six former full-attribution proposals (C02, C08, C11, C12, C15, C23) are
downgraded; no complete causal attribution is established. The accepted closure
is recorded in
`tests/fixtures/ern/part1920_residual_closure_ledger.json`, generated and
checked by `tools/ern/build_part1920_residual_closure_ledger.py` and verified by
`tests/unit/research/test_part1920_residual_closure_ledger.py`.

**Why:** Numerical reproduction is necessary but not sufficient for attribution.
Independent recomputation matches all 60 baseline/cutoff/recovered displayed,
raw-value, and residual states at `1e-6`, but the matches require
conventions the articles do not establish: canonical forward projection and
prior-month CAPE for C11/C23, and additionally recovered CAPE membership for
C02/C08/C12/C15. The author states that Part 19/20 glidepath simulations were
run in Matlab and the code is not shared, leaving the publication-era
implementation and cohort rows unavailable. Matching arithmetic therefore does
not establish the author's CAPE-lag or projection methodology.

**Consequence:** Canonical anchors, data, thresholds, classification rules, and
production behaviour are unchanged. The corrected canonical baseline still
classifies these anchors `UNEXPLAINED DIFFERENCE`; the accepted limitation is the
research-attribution outcome, not a change to canonical acceptance. Do not
promote the frozen controlled comparisons or diagnostics to causal attributions
without new primary-source evidence. Variants A/B/C remain rejected, superseded,
or withdrawn, and no further work on this item is intended.

The first controlled comparison batch is retained as investigation evidence in
`tests/fixtures/ern/part1920_residual_attribution_batch.json`, generated and
checked by `tools/ern/build_part1920_residual_batch.py` and verified by
`tests/unit/research/test_part1920_residual_batch.py`. Its initial proposal
treated six residual anchors as fully explained, nine as partially explained,
and five as having no meaningful source-supported change; closure downgraded the
six proposals and accepted all 20 anchors as unresolved limitations. The
corrected 46-anchor baseline and controlled comparison matrix are frozen in
`tests/fixtures/ern/part1920_residual_attribution_matrix.json` and verified by
`tests/unit/research/test_part1920_residual_attribution_matrix.py`.

**Attribution standard:** The default conclusion for each residual anchor is
`UNATTRIBUTED` until evidence establishes a specific causal relationship. A
factor may be listed as a possible area of investigation, but that is not an
attribution. No secondary or inferred attribution may be promoted to
primary-source status. Variants A/B/C are not reopened absent new primary-source
evidence.

**Primary-source transcription correction (completed):** The published article
tables show that ten historical anchor values had been transcribed incorrectly:
Experiment A Table 02 `A04=3.44`, `A06=3.42`, `A07=3.47` (not `3.29`, `3.28`,
`3.34`), and Experiment C Table 04 `C01=8.4`, `C02=26.5`, `C03=0.2`, `C04=7.2`,
`C05=26.5`, `C11=1.0`, `C18=0.2` (not `0.0`, `5.8`, `0.0`, `0.0`, `5.5`,
`0.0`, `0.0`). The corrections are applied to the canonical Part 20 audit
fixture, the Part 19 cross-validation anchors that duplicate Part 20
Experiment A, the historical selector fixture, and the regenerated
counterfactual artifact. This corrects external reference values from primary
sources; it does not re-baseline anchors, alter classification rules, or change
production code.

The corrected baseline classification across the 46 historical selectors is
`23 REPRODUCED / 3 EXPLAINED / 20 UNEXPLAINED / 0 CAPABILITY GAP`. The
transcription correction resolves `A04` to EXPLAINED DIFFERENCE and `A06`,
`A07`, `C03`, and `C18` to REPRODUCED. C13 is not residual: published `3.1`,
raw `3.125%` (`13/416`), displayed `3.1`. C22 remains residual: published
`1.7`, raw `1.923%` (`8/416`), displayed `1.9`.

**Residual anchors (20) — corrected baseline state and accepted closure:**

| ID | Experiment | Strategy | Metric | Horizon | Published | Baseline observed | Abs error (display units) | Relative error | Final closure attribution |
|----|-----------|----------|--------|---------|-----------|-------------------|--------------------------|----------------|---------------------------|
| A03 | A | static_080 | p05 | 60Y | 3.47 | 3.50 | 0.03 | 0.9% | UNATTRIBUTED (partial cutoff) |
| B03 | B | gp_060_100_0.004_active | failsafe | 30Y | 3.94 | 3.89 | 0.05 | 1.3% | UNATTRIBUTED |
| C01 | C | static_075 | failure_rate | 60Y | 8.4 | 6.5 | 1.9 | 22.6% | UNATTRIBUTED (partial cutoff) |
| C02 | C | static_075 | failure_rate | 60Y | 26.5 | 21.2 | 5.3 | 20.0% | UNATTRIBUTED (former combined proposal downgraded) |
| C04 | C | static_080 | failure_rate | 60Y | 7.2 | 4.8 | 2.4 | 33.3% | UNATTRIBUTED (partial cutoff) |
| C05 | C | static_080 | failure_rate | 60Y | 26.5 | 21.4 | 5.1 | 19.2% | UNATTRIBUTED (partial cutoff) |
| C07 | C | static_100 | failure_rate | 60Y | 4.1 | 2.6 | 1.5 | 36.6% | UNATTRIBUTED (partial cutoff) |
| C08 | C | static_100 | failure_rate | 60Y | 11.6 | 6.7 | 4.9 | 42.2% | UNATTRIBUTED (former combined proposal downgraded) |
| C09 | C | static_100 | failure_rate | 60Y | 23.4 | 20.2 | 3.2 | 13.7% | UNATTRIBUTED (partial cutoff) |
| C10 | C | static_100 | failure_rate | 60Y | 33.5 | 30.5 | 3.0 | 9.0% | UNATTRIBUTED (partial cutoff) |
| C11 | C | gp_060_100_0.003_passive | failure_rate | 60Y | 1.0 | 0.7 | 0.3 | 30.0% | UNATTRIBUTED (former cutoff proposal downgraded) |
| C12 | C | gp_060_100_0.003_passive | failure_rate | 60Y | 14.0 | 13.0 | 1.0 | 7.1% | UNATTRIBUTED (former combined proposal downgraded) |
| C15 | C | gp_030_070_0.00111_passive | failure_rate | 60Y | 27.0 | 26.7 | 0.3 | 1.1% | UNATTRIBUTED (former combined proposal downgraded) |
| C16 | C | gp_030_070_0.00111_passive | failure_rate | 60Y | 32.5 | 35.1 | 2.6 | 8.0% | UNATTRIBUTED (partial cutoff) |
| C17 | C | static_075 | failure_rate | 30Y | 5.8 | 5.5 | 0.3 | 5.2% | UNATTRIBUTED |
| C19 | C | static_080 | failure_rate | 30Y | 5.5 | 5.3 | 0.2 | 3.6% | UNATTRIBUTED |
| C22 | C | static_100 | failure_rate | 30Y | 1.7 | 1.9 | 0.2 | 11.8% | UNATTRIBUTED |
| C23 | C | static_100 | failure_rate | 30Y | 4.6 | 3.8 | 0.8 | 17.4% | UNATTRIBUTED (former cutoff proposal downgraded) |
| C24 | C | static_100 | failure_rate | 30Y | 13.7 | 10.3 | 3.4 | 24.8% | UNATTRIBUTED (partial cutoff) |
| D04 | D | gp_060_100_0.004_active | failsafe | 60Y | 3.34 | 3.38 | 0.04 | 1.2% | UNATTRIBUTED |

The frozen fixture pins the canonical audit and selector fixtures, the durable
market-first counterfactual artifact and raw cohort arrays, the generated
runtime manifest hash, and canonical dataset file hashes. It records the
dataset vintage and a comparison matrix covering return/CPI coverage and
construction/vintage, projection construction, cohort population definitions,
CAPE conditioning/threshold/vintage, withdrawal/return/rebalancing ordering,
expense-ratio convention, ATH definition, aggregation conventions, and
historical cutoff effects. Each factor is classified by status and prior
evidence, with outstanding evidence and controlled comparisons identified.
This ledger is a frozen baseline and investigation control, not a per-anchor
attribution.

**Controlled comparison batch 1 (research-only):** The batch tests the frozen
46-anchor baseline against source-supported 2017 historical-cutoff variants,
recovered 2017 CAPE vintages, diagnostic historical-population and aggregation
rules, Part 3 projection construction, and canonical return/CPI coverage. The
assessment treats a source-supported variant as a full explanation only on an
exact `REPRODUCED` result; a supported reduction of at least one display unit
without exact reproduction is only a partial explanation. An unsupported closer
result never establishes attribution.

| Variant | All 46 R/E/U/G | Changed | Residual 20 changed | Other 26 changed |
|---|---|---|---|---|
| `frozen_baseline` | 23/3/20/0 | 0 | 0 | 0 |
| `cutoff_2017_07_canonical_cape` | 24/6/16/0 | 19 | 16 | 3 |
| `cutoff_2017_07_cape_20170821` | 26/4/16/0 | 21 | 16 | 5 |
| `cutoff_2017_07_cape_20171013` | 26/4/16/0 | 21 | 16 | 5 |
| `cutoff_2016_09_canonical_cape` | 18/4/24/0 | 23 | 16 | 7 |
| `projection_part3_2016_at_2026_cutoff` | 23/3/20/0 | 6 | 6 | 0 |
| `projection_part3_2016_at_2017_cutoff` | 23/3/20/0 | 15 | 12 | 3 |
| `population_historical_complete` | 15/3/28/0 | 26 | 18 | 8 |
| `population_cape_observable_1881_plus` | 23/3/20/0 | 0 | 0 | 0 |
| `aggregation_percentile_linear_inc` | 23/3/20/0 | 1 | 1 | 0 |
| `aggregation_percentile_nearest_rank` | 23/3/20/0 | 0 | 0 | 0 |
| `aggregation_display_half_up` | 23/3/20/0 | 0 | 0 | 0 |
| `aggregation_drop_missing_outcomes` | 23/3/20/0 | 0 | 0 | 0 |
| `aggregation_reverse_cohort_order` | 23/3/20/0 | 0 | 0 | 0 |

The 2017-07 cutoff with recovered 2017 CAPE reproduces the displays for C02,
C08, C12, and C15, and C11 and C23 match under the canonical 2017-07 cutoff.
The batch initially treated these as `DATA_VINTAGE_DIFFERENCE` for C11/C23 and
`EXPLAINED_COMBINED_EFFECT` for C02/C08/C12/C15, but accepted closure downgraded
all six to `UNATTRIBUTED` because exact reproduction depends on unestablished
projection and CAPE-lag conventions. Nine anchors show a source-supported
partial residual reduction (A03, C01, C04, C05, C07, C09, C10, C16, C24) but
remain `UNATTRIBUTED`. B03, C17, C19, C22, and D04 have no meaningful
source-supported change and remain `UNATTRIBUTED`. The projection variant at the
2017 cutoff reproduces D04 only under an unsupported construction and worsens
other anchors, so it is not an attribution. No alternate return/CPI vintage
artifact exists beyond the canonical coverage; the historical-complete
population is diagnostic and degrades the baseline, and the 1881+ CAPE-observable
population and identity aggregation controls change no displayed baseline value.

**Evidence validation batch (research-only):** The evidence ledger is frozen in
`tests/fixtures/ern/part1920_residual_validation_batch.json`, generated and
checked by `tools/ern/build_part1920_residual_validation_batch.py` and verified by
`tests/unit/research/test_part1920_residual_validation_batch.py`. It confirms
the primary-source statements: Part 19 (published 2017-09-13) states monthly
data from January 1871 to July 2017 and retirement dates from January 1871 to
December 2015 with extrapolation beyond July 2017; Part 20 (published
2017-09-20) states HIGH `CAPE > 20` and LOW `CAPE <= 20`. The article prose does
not explicitly state a one-month CAPE lag; prior-month selection is the project
workbook convention. Raw Wayback snapshots and extraction were independently
verified: `2017-08-21` was archived before publication, `2017-10-13` after
publication, and four additional archived snapshots were checked; all six have
the same 415-cohort HIGH set despite historical CAPE revisions. Neither
bracketing snapshot is proven identical to the author's file.

The documented prior-month convention gives 1,739 executable cohorts, canonical
416 HIGH / 1,323 non-HIGH with zero missing prior-month CAPE, and recovered 415
HIGH / 1,204 observable CAPE<=20 / 120 missing prior-month CAPE (1871-02 through
1881-01), or 1,324 non-HIGH if missing cohorts are included. Canonical versus
recovered membership has 406 shared cohorts, 10 canonical-only removals, 9
vintage-only additions, and 19 symmetric differences; exact IDs are pinned in
the validation fixture. Same-month CAPE selection yields 417 canonical and 416
recovered, explaining the earlier 417-versus-416 reporting ambiguity as a
convention sensitivity rather than the batch convention.

Cohort-level validation preserves the six initial proposals only as downgraded
historical evidence: C11 and C23 as historical `DATA_VINTAGE_DIFFERENCE`
proposals and C02, C08, C12, and C15 as historical `EXPLAINED_COMBINED_EFFECT`
proposals. Each is explicitly marked `DOWNGRADED_TO_UNATTRIBUTED`, records its
current disposition as `UNATTRIBUTED` with `ACCEPTED_UNRESOLVED_LIMITATION`,
and states that historical numerical support is not a current full attribution.
The generic variants worsen `A07` and `D03`; the recovered-vintage variant also
worsens `C14` and `C25`. Nine partial anchors (A03, C01, C04, C05, C07, C09,
C10, C16, C24) remain `UNATTRIBUTED`, and five non-responsive anchors (B03,
C17, C19, C22, D04) remain `UNATTRIBUTED`; the latter show zero cutoff effect
or fail to reach display tolerance, with denominator/population, threshold,
worst-outcome, display-rounding, and untestable source limits recorded in the
fixture. Aggregate comparison controls are unchanged and no canonical anchor,
threshold, dataset, or production behaviour was modified.

**Accepted closure record (research-only):** The closure ledger and regressions
are frozen in
`tests/fixtures/ern/part1920_residual_closure_ledger.json`, generated and
checked by `tools/ern/build_part1920_residual_closure_ledger.py` and verified by
`tests/unit/research/test_part1920_residual_closure_ledger.py`. It records all
20 residual anchors as `UNATTRIBUTED` accepted unresolved limitations and
downgrades the six former full-attribution proposals. The accepted
primary-source and diagnostic evidence is:

- Part 1 states 1,739 start dates between February 1, 1871 and December 1,
  2016, an internally inconsistent endpoint; Part 8 and Part 19 say 1,700+
  retirement cohorts from 1871–2015. The workbook/FBF window starts at
  `1871-02`, reconciling to 1,739 executable cohorts, whereas January 1871
  through December 2015 contains 1,740 calendar months. Article prose does not
  state an exact HIGH-CAPE count or explain the January 1871 exclusion.
- Part 1 uses S&P 500 and 10-year Treasury total returns with monthly CPI through
  September 2016; Part 19 states monthly data through July 2017 and
  extrapolations beyond. Neither publication identifies a return/CPI source-file
  vintage.
- Part 19 explicitly defines failsafe as the minimum historical SWR and describes
  percentiles by empirical failure frequency. It does not specify the
  finite-sample order-statistic index, interpolation, or tie rule; Part 20's
  midpoint guidance is table-reporting guidance, not a quantile algorithm. The
  articles do not specify display rounding tie-breaking; baseline half-up
  rounding changes no anchor and linear percentile interpolation changes only
  A03 without resolving its residual.
- Part 19 states only conservative return forecasts beyond July 2017; numerical
  forward assumptions are unpublished for Part 19/20. Part 1's earlier 6.6%
  equity and 0%/then 2.6% bond projection is tied to September 2016 and cannot
  be assumed as Part 19/20 methodology.
- Article CAPE conditioning uses CAPE > 20 as HIGH and does not establish a
  prior-month or same-month lag; prior-month CAPE is the project convention.
  The Part 19 author comment dated 2024-10-13 states: “The Glidepath simulations
  in Part 19 and 20 were done with Matlab. I will not share the code at this
  point.” The publication-era simulation/table code and cohort rows are
  unavailable.
- Independent standalone recomputation matched all 60 baseline/cutoff/recovered
  displayed, raw-value, and residual states at `1e-6`, establishing arithmetic
  reproducibility only. Same-month CAPE selection yields 417 canonical / 416
  recovered HIGH cohorts versus 416 / 415 under the documented prior-month
  convention. Under the cutoff/recovered diagnostic context, same-month displays
  include A03 `3.47`, C02 `26.2`, C08 `11.5`, C11 `0.7`, C12 `13.9`, and C15
  `27.4`. These are diagnostics, not author-used replacement anchors or proof
  of the author's lag convention.

C11 and C23 reproduce their published displays under the 2017-07 cutoff with
canonical forward projection and prior-month CAPE, with recovered CAPE changing
no failed-cohort membership. The Part 3 2016 projection at the 2017 cutoff
restores the baseline displays C11 `0.7` and C23 `3.8`; same-month CAPE also
gives C11 `0.7`. The cutoff/coverage mechanism remains distinct from CAPE
revision and is not established as causal. C02, C08, C12, and C15 reproduce
their displays only with the cutoff, recovered CAPE membership/denominator, and
the same unstated projection and prior-month lag; same-month CAPE gives `26.2`,
`11.5`, `13.9`, and `27.4`, and the Part 3 projection gives `23.1`, `7.5`,
`13.7`, and `27.2`. All six proposals are therefore downgraded to
`UNATTRIBUTED`.

The nine partial anchors (A03, C01, C04, C05, C07, C09, C10, C16, C24) and five
non-responsive anchors (B03, C17, C19, C22, D04) remain accepted unresolved
limitations under `UNATTRIBUTED`, justified by the unavailable Matlab code and
cohort rows, unavailable publication-era return/CPI vintages, unpublished
forward projection, unproven exact author CAPE file and lag, and absence of a
source-supported complete explanation. The accepted closure changes no canonical
anchor, data, threshold, classification rule, or production behaviour; the
accepted limitation is recorded in the closure ledger and this decision.
Historical investigation fixtures retain their original proposals only as
explicitly downgraded evidence, record the accepted `UNATTRIBUTED`
unresolved-limitation disposition, and are not current full-attribution claims.

**Known methodological differences (not per-anchor causal explanations):**
The residual drift coincides with demonstrated data and methodology changes,
including cohort population growth (article 1,740 vs FBF 1,739 executable
cohorts), return coverage through `2026-06`, prior-month CAPE conditioning,
exact workbook CAPE precision, and correction of the ATH basis to the CPI-adjusted
real total-return index. The fee forensic at commit `0442fd7` found zero anchor
changes at `0.05%` and `0.10%` on the then-current 46 anchors, so the expense
path is not a demonstrated anchor-level cause. The historical data cutoff
accounts for much of the Experiment C drift, but not all of it; the exact
contribution of each remaining factor has not been decomposed per anchor.

**Market-first counterfactual does not resolve residuals:**
The durable artifact under `tests/fixtures/ern/` retains per-anchor and per-cohort
results from the market-first counterfactual experiment. Aggregate absolute error
rose from `36.55` to `42.45` (Experiment C: `36.4` to `42.2`); 33/46 anchors
changed, with 3 improvements and 15 worsenings. The counterfactual does not
explain the residual differences and must not be used as a basis for per-anchor
causal attribution.

**Variants A/B/C are resolved and not reopened:**
Variant A (execution ordering) is rejected; primary sources establish
withdrawal-before-return. Variant B (nominal ATH) is superseded; the author
clarified the ATH basis is CPI-adjusted real total-return index. Variant C (A+B)
remains withdrawn and superseded. None is an attribution for current residual
anchors. Do not reopen without new primary-source evidence or a newly specified
independent hypothesis.

**Investigation findings:**

**Publication-time CAPE vintage does not close the residual anchors.**
Wayback Machine snapshots of Shiller's `ie_data.xls` bracket the Part 19
(`2017-09-13`) and Part 20 (`2017-09-20`) publication dates and contain the
stated July 2017 data cutoff. Two provenance-backed research fixtures are
retained under `tests/fixtures/ern/cape_vintages/`
(`part1920_20170821` and `part1920_20171013`). Their
[`provenance.json`](../tests/fixtures/ern/cape_vintages/provenance.json)
records the Wayback URLs and timestamps, raw-file and extracted-CSV SHA-256
hashes, extraction rules, observation ranges, cross-check snapshots, and the
full cohort-level classification difference table. Four additional cross-check
snapshots (`2016-12-02`, `2017-07-13`, `2017-12-08`, `2022-03-07`) are also
recorded there.

Replacing only the CAPE series (prior-month `CAPE > 20` classification, all
other inputs and methodology fixed) produces a 415-cohort HIGH population
versus 416 canonical. Both recovered fixtures and all four cross-check
snapshots select the identical HIGH-cohort set. Canonical and recovered
membership differs on 19 cohorts (10 canonical-only, 9 recovered-only) because
of small historical CAPE revisions. The exact file downloaded by the article
author is not proven identical, but the bracketing snapshots and cross-checks
bound the remaining provenance uncertainty. The table below reports raw failure
percentages rounded to two decimals for comparison; canonical acceptance rounds
each anchor to its declared display unit (one decimal for these Experiment C
anchors).

| Anchor | Strategy | Horizon | SWR | Published | Canonical | 2017-08-21 | 2017-10-13 | Δ vs canonical |
|---|---|---|---|---:|---:|---:|---:|---:|
| C01 | static_075 | 60Y | 3.50% | 8.4 | 6.49% (27/416) | 6.51% (27/415) | 6.51% (27/415) | +0.02 |
| C02 | static_075 | 60Y | 3.75% | 26.5 | 21.15% (88/416) | 21.20% (88/415) | 21.20% (88/415) | +0.05 |
| C03 | static_080 | 60Y | 3.25% | 0.2 | 0.24% (1/416) | 0.24% (1/415) | 0.24% (1/415) | 0.00 |
| C04 | static_080 | 60Y | 3.50% | 7.2 | 4.81% (20/416) | 4.82% (20/415) | 4.82% (20/415) | +0.01 |
| C05 | static_080 | 60Y | 3.75% | 26.5 | 21.39% (89/416) | 21.45% (89/415) | 21.45% (89/415) | +0.05 |
| C11 | gp_060_100_0.003_passive | 60Y | 3.50% | 1.0 | 0.72% (3/416) | 0.72% (3/415) | 0.72% (3/415) | 0.00 |
| C12 | gp_060_100_0.003_passive | 60Y | 3.75% | 14.0 | 12.98% (54/416) | 13.01% (54/415) | 13.01% (54/415) | +0.03 |
| C13 | gp_030_070_0.00111_passive | 60Y | 3.00% | 3.1 | 3.12% (13/416) | 3.13% (13/415) | 3.13% (13/415) | +0.01 |
| C22 | static_100 | 30Y | 3.50% | 1.7 | 1.92% (8/416) | 1.93% (8/415) | 1.93% (8/415) | +0.00 |

Across all 25 Experiment C anchors the largest vintage shift is `+0.28` pp
(C25: `18.27%` → `18.55%`), followed by C14 at `+0.26` pp. The vintage shift
does not materially close multi-point residual gaps. Changing the threshold from
`> 20` to `>= 20` produces no classification difference in the canonical data;
a materially different threshold would contradict the article's stated rule and
is not adopted as an attribution.

Reproduce the vintage comparison with:

```bash
python tools/ern/compare_part1920_cape_vintages.py
```

Optional Experiment C anchor IDs (for example `C02 C05`) restrict the rate
table; membership comparison is always shown.

**Historical data cutoff is a major factor for Experiment C.**
The comparison tool accepts `--cutoff YYYY-MM-01` to change only the prepared
historical cutoff. With canonical CAPE held fixed at the article's
`2017-07-01` cutoff, C02 is `26.68%` (`111/416`) versus corrected published
`26.5`; with the recovered 2017 CAPE fixture it is `26.51%` (`110/415`). Across
the 25 Experiment C anchors, the historical cutoff with the current projection
changes classifications from `8/0/17` to `10/2/13`
(REPRODUCED/EXPLAINED/UNEXPLAINED); with recovered 2017 CAPE the cutoff gives
`12/0/13`. This identifies historical data coverage as a diagnostic factor in
the current Experiment C drift, while leaving 13 Experiment C anchors and the
A/B/D residuals unresolved. Selected remaining differences at the cutoff
with recovered CAPE include C01 `8.92%` vs `8.4`, C04 `8.19%` vs `7.2`, C07
`4.82%` vs `4.1`, C16 `33.73%` vs `32.5`, and C24 `13.01%` vs `13.7`. The
cutoff experiment is a diagnostic and is not applied to the canonical 2026
baseline.

**Forward projection and remaining methodology differences are not attributed.**
Substituting the Part 3 2016 projection assumptions at the `2017-07-01` cutoff
(`6.6%` equity throughout, `0%` then `2.6%` bonds, `120`-month phase) produces
lower Experiment C failure rates than the current `4.0%/5.5%` equity and
`2.5%/2.25%` bond projection (for example C02 `23.08%` with canonical CAPE),
moving away from the corrected published `26.5`. The Part 19/20 articles do not
state their numerical forward-return assumptions, so this does not establish a
methodology attribution; the remaining differences lie in an unverified
projection, data-construction, population, or aggregation difference.

**CAPE conditioning is a major, real effect.**
For `static_075`, 60Y, SWR `3.75%`, the canonical C02 failure rate is `21.15%`
(`88/416`) for HIGH CAPE, `2.72%` (`36/1323`) for LOW CAPE, and `7.13%`
(`124/1739`) for ALL CAPE. The corrected published HIGH-CAPE value is `26.5%`.
The vintage experiment excludes recovered CAPE alone as the cause of the gap;
the historical cutoff brings the estimate close once corrected anchors are used.
No primary-source basis exists for changing the stated `CAPE > 20` threshold.

**Closure:** The 20 residual anchors remain `UNATTRIBUTED` accepted unresolved
limitations because the available primary materials do not establish the
author's projection, CAPE-lag, return/CPI vintage, population, or aggregation
implementation. The investigation is complete; no further attribution work is
intended without new primary-source evidence. Acceptance rules, production
recurrence, and canonical classification remain unchanged, and anchors were
altered only for proven primary-source transcription corrections.

**Consequence:** The corrected canonical acceptance still classifies these
anchors `UNEXPLAINED DIFFERENCE`; the closure ledger's `UNATTRIBUTED` outcome is
the accepted research-attribution limitation, not a canonical reclassification.
The recovered CAPE fixture is research-only and does not replace canonical CAPE.

---

## Part 3 Historical Provenance Limitations

**Decision:** The exact 2016 Shiller CAPE vintage cannot be established, the
workbook's 1871-1880 CAPE values cannot be independently derived, and the
original GNU Octave source-code identity cannot be proven. All three are
accepted historical provenance constraints, not implementation defects. No
reconstruction, substitute series, replacement fixture, or source-code
equivalence claim is introduced.

**Project source:** `docs/ERN_METHODOLOGY.md` "Historical CAPE provenance and
2016 vintage" and "Historical uncertainty assessment"; `DATASETS.md`
"Non-canonical and research-only artifacts".

**Why:** Part 3 gives no download date, file version, or historical data
vintage. The Wayback snapshot is contemporaneous but not proven identical to the
author's file; the current workbook differs from it across every overlapping
month; both archived and current Shiller files omit pre-1881 CAPE. The
workbook's 120 early values have no documented source, formula, or derivation,
and a ten-year CAPE for 1871-1880 cannot be reconstructed without undocumented
pre-1871 earnings history. The original GNU Octave implementation is unavailable,
so source-code identity with the original engine cannot be established from the
published specification and independent workbook alone.

**Consequence:** Canonical CAPE remains the workbook-only extraction. The
archived snapshot must not be treated as the exact 2016 source or substituted
for the canonical series. The retired 2016-vintage replacement fixture must not
be recreated. Pre-1881 CAPE affects only earliest cohorts' regime membership;
the vintage difference changes some historical regime classifications but the
controlled sensitivity experiment bounds published-anchor sensitivity.
Revisit exact 2016 vintage or pre-1881 derivation only if new primary-source
evidence becomes available (for example the author's exact 2016 file or
documented pre-1871 earnings history). Revisit source-code identity only if the
original source or an equivalent authoritative specification appears.

---

## Historical FFR Provenance Limitation

**Decision:** The workbook's pre-1954 FFR segment is accepted as a recorded
fidelity limitation. Historical FFR observations `1954-07..2021-12` match the
raw FRED series after `/100` for all 810 overlapping months; column `N` before
`1954-07` is the workbook splice fallback and has no documented upstream
vintage. External FFH/T-bill reconstruction must not replace the historical
segment, and the frozen extension must not be refreshed during a run.

**Why:** FFR beyond the workbook's documented segment has no validated source
hook within the authorized dataset policy. Accepting undocumented external
reconstruction would introduce unvalidated rate behavior into Part 52 diagnostics.

**Consequence:** `data/inputs/ern/ffr.csv` is frozen. No active task extends or
corrects pre-1954 FFR. Revisit only if an identifiable authoritative source
meets the dataset policy and an approved scope accepts its impact on diagnostic
results.

---

## Part 42 Accumulation Temporal Semantics

**Decision:** The Part 42 OMY study uses research-layer pre-processing. The OMY
accumulation consumes the first months of one fixed total horizon; it does not
extend the study by an additional OMY period. The handoff snapshot is counted
once and is not a retirement return/withdrawal month.

### Timing

The total horizon is `horizon_years * 12` return transitions. The canonical
counts are:

| Study | Total snapshots | Accumulation snapshots | Retirement snapshots | Retirement transitions |
|---|---:|---:|---:|---:|
| 30Y no OMY | 361 | 1 | 361 | 360 |
| 30Y + 12m OMY | 361 | 13 | 349 | 348 |
| 50Y no OMY | 601 | 1 | 601 | 600 |
| 50Y + 12m OMY | 601 | 13 | 589 | 588 |
| 50Y + 24m OMY | 601 | 25 | 577 | 576 |

When OMY is disabled, the configured OMY duration is ignored and the
effective accumulation duration is zero; retirement spans the full fixed
horizon.

For a 30-year study the unique snapshot indices are:

| Phase | Snapshot indices | Months | Snapshots | Transitions |
|---|---:|---:|---:|---:|
| Accumulation | 0-12 | 12 | 13 | 12 |
| Retirement | 12-360 | 348 | 349 | 348 |
| Total | 0-360 | 360 | 361 | 360 |

`Dataset.slice(start, N)` returns N snapshots. The canonical relations are:

- `total_snapshots = horizon_years * 12 + 1`
- `accumulation_snapshots = omy_months + 1`
- `retirement_snapshots = total_snapshots - accumulation_snapshots + 1`
- `retirement_transitions = retirement_snapshots - 1`
- `PlannedSimulationUnit.horizon_months = retirement_snapshots`

Accumulation executes for `omy_months` transitions over
`accumulation_snapshots`. The retirement dataset starts at
`acc_dataset.snapshots[-1].date`; do not index it as
`dataset.snapshots[omy_months]`, because cohort start dates vary per cohort.
Retirement contexts use local period indices starting at 0. The engine is not
modified to preserve global study-level indices.

### Units and contributions

The simulation is currency-neutral. The ERN study is specified in US dollars,
but FBF canonicalizes monetary values as `Money(amount, Currency.EUR)`; all
values are proportional, so the currency label does not change results.

The `$5,000/month` contribution is constant in real terms and is not deflated.
Each accumulation month: value the portfolio at current prices, add the
contribution split by target weights, rebalance, then apply the market return.

### Handoff, bases, and targets

Each cohort's accumulation starts from an initial portfolio worth the original
study wealth at that cohort's first snapshot. The accumulation phase ends at
the handoff snapshot, and that portfolio becomes `initial_portfolio` for
retirement.

- `original_initial_wealth` / `SimulationContext.initial_wealth`: study-level
  wealth (`$2M` for Part 42), used as the final-value target base.
- `initial_portfolio`: post-OMY accumulation output at the retirement start.
- `SimulationContext.withdrawal_base`: fixed-real withdrawal basis. Part 42 sets
  it explicitly to `$2M`; generic OMY studies leave it unset and preserve each
  execution family's existing default.

The Part 42 final-value target is 25% of the original `$2M`, not 25% of the
post-OMY portfolio. Success is the trajectory verdict AND the final-value
criterion; a final-value miss may only downgrade success, never upgrade a
depleted trajectory.

### Accumulation uniqueness

Accumulation depends only on `(cohort_start_date, contribution_amount,
allocation_policy, initial_portfolio, dataset)`, not on retirement SWR, final
target, or horizon. The initial portfolio is built from the original wealth at
the cohort's accumulation start. Accumulation is computed once per unique
cohort and reused across retirement configurations. Total Part 42 time must not
exceed 2× the measured retirement-only baseline on the same machine and output
configuration.

**Public API:** `OmyStudyConfiguration` and `build_omy_study_plan()` (in
`fbf.core.study.builder`) build a Part 42 OMY research plan: accumulation runs
once per cohort (cached by start date), and the accumulated portfolio becomes
the `initial_portfolio` for the retirement units.

---

## Part 42 Published-Table Audit Retirement

**Decision:** The historical Part 42 published-table audit is retired and will
not be ported to the Numba path.

**Why:** The historical audit is not a clean oracle for the current path: it is
data-vintage dependent, and its Social Security scenarios do not validate the
current signed external-cash-flow semantics. Recreating it would revive a
retired validation target without current validation value.

**Consequence:** Part 42 keeps structural and accumulation-oracle coverage but
has no current published-table replication surface. The retired audit spec and
fixture were removed; do not recreate them. The obsolete
`part42_aggregation.py` module was deleted for the same reason: its only purpose
was the retired published-table audit, it had no consumers, and it was not part
of the public API.

---

## Part 49 Debt Temporal Semantics

**Decision:** The Part 49 leverage study uses an engine-level debt state model.
The margin loan balance, interest accrual, LTV evaluation, and forced
liquidation are managed by dedicated pipeline steps operating on
`SimulationState`. Policies observe an immutable `DebtInfo` snapshot in
`DecisionContext` but never mutate debt.

**Why:** Debt evolves during retirement, so it is execution state rather than
pre-processing or policy configuration. Engine management keeps mechanical
operations deterministic and preserves policy statelessness.

**Alternatives rejected:** Research-layer debt models, policy-owned debt state,
debt as configuration, and negative holdings. Each either misplaces runtime
state or violates the non-negative portfolio invariant.

### Monthly ordering

1. **Beginning-of-period state:** compute portfolio value from holdings and
   prices, carry the prior loan balance, compute LTV and net worth.
2. **Withdrawal decision:** observe beginning-of-period state. Portfolio
   withdrawal is `initial_wealth × withdrawal_rate / 12`; loan draw is
   `initial_wealth × loan_draw_rate / 12`. Part 49 uses 3% portfolio
   withdrawal plus a 1% loan draw for 4% total spending.
3. **Withdrawal execution:** sell at dataset[M] prices. A shortfall is recorded
   but not yet a failure; borrowing may cover it.
4. **Loan draw:** increase the loan balance and add borrowed cash to the
   portfolio. Debt is active immediately and participates in this period's
   returns, but borrowed funds are not used for the current withdrawal.
5. **Allocation decision:** observe beginning-of-period state, including debt.
6. **Rebalance:** rebalance at dataset[M] prices; debt is unaffected.
7. **Market evolution:** apply dataset[M] → dataset[M+1] returns.
8. **Interest accrual:** `interest = loan_balance × annual_rate / 12`;
   capitalize it at period end.
9. **LTV evaluation:** value the portfolio at dataset[M+1] prices. If LTV
   exceeds the limit, liquidate.
10. **Net worth:** `net_worth = portfolio_value - loan_balance` (derived).
11. **Failure detection:** stop on insolvency, depletion, or an unsatisfiable
    margin call.

### Liquidation

```text
liquidation_amount = (loan_balance - ltv_limit × portfolio_value) / (1 - ltv_limit)
```

After selling `x` and repaying the loan, `(L - x) / (P - x) <= λ`, so
`x >= (L - λP) / (1 - λ)`. Using only the numerator would leave LTV above the
limit because the denominator also shrinks.

Liquidation reduces portfolio value and debt by the same amount. A margin call
is unsatisfiable exactly when `loan_balance > portfolio_value`; the entire
portfolio is sold, debt is partially repaid, and the result is
`margin_call_impossible`.

When `loan_balance = portfolio_value`, liquidation sells the entire portfolio,
repays the loan, and leaves zero net worth. `loan_balance = 0` with
`portfolio_value = 0` is clean depletion. `loan_balance > 0` with zero
portfolio is an unsatisfiable margin call.

### Policy snapshot

`DecisionContext` exposes immutable `DebtInfo(loan_balance, interest_rate,
ltv_limit, net_worth)`. Policies may observe it but never mutate debt.

### Failure and invariants

Failure stops the simulation at the first condition:

- `"depleted"`: portfolio value is non-positive, with or without debt.
- `"margin_call_impossible"`: debt exceeds a portfolio that cannot satisfy the
  required liquidation.

Invariants:

1. `loan_balance >= 0` always.
2. All holding units remain non-negative.
3. A loan draw increases portfolio cash and debt by the same amount.
4. Interest capitalization follows `loan_balance += loan_balance × monthly_rate`.
5. Liquidation reduces portfolio value and debt equally and never creates
   wealth.
6. `net_worth = portfolio_value - loan_balance`.
7. Margin-call mechanics and pipeline ordering are deterministic.
8. Liquidation restores LTV to exactly the limit when the portfolio can pay.

---

## Part 49 LTV Enforcement

**Decision:** The ERN Part 49 canonical replication enforces the 75% LTV
margin-call constraint. A breach triggers terminal forced liquidation; the
trajectory does not continue or recover. LTV observation and enforcement are
both enabled.

**Why:** The article's published 84–93% LTV values for the 1965 cohort are
terminal measurements at margin-call failure, not steady-state observations.
Observation-only LTV is a different, legitimate study model, not the canonical
replication.

**Consequence:** `LTVEvaluationStep` enforces only when `ltv_enforcement=True`.
If liquidation is unsatisfiable, the portfolio is sold and the trajectory ends
with an appropriate margin-call failure state.

---

## Part 49.1 Analytical Reproduction Is Not Canonical Validation

**Decision:** Part 49.1 is an analytical reconstruction of the published Table 01
within its `0.01` percentage-point display precision. It is not canonical
market-data validation or a dataset certification target.

**Why:** It reproduces a small set of annual spending cells from historical
inputs rather than validating the full market path or current canonical data.

**Consequence:** Part 49.1 remains a documented analytical reference. Its
current implementation (`fbf.core.research.part49_preliminary`) uses hardcoded
analytical parameters (initial capital, final portfolio target, final loan
target, real interest rate, horizon years) and imports no canonical dataset
module, so the current analytical design has no canonical dataset dependency
and requires no canonical-regeneration recheck. A future change to its inputs
or approved scope may justify reassessment. All 18 published Table 01 cells
reproduce within the table's `0.01` percentage-point display precision under
the current analytical implementation and its tests. Do not promote chart or
visual estimates to exact oracles, and do not use Part 49.1 as production
acceptance.

---

## Part 52: Index-Level Drawdown and Repayment Triggers

**Decision:** Both the drawdown trigger and the fresh-ATH repayment trigger use
the S&P 500 TR index, not the simulated portfolio.

**Why:** ERN defines the triggers against the real S&P 500 TR ATH.
`MarketSnapshot.running_ath` and `is_ath` are index-level fields.

**Consequence:** No portfolio-peak state is needed. Drawdown comes from index
levels plus `running_ath`; repayment uses `is_ath`.

---

## Part 52: Loan Repayment as Explicit Pipeline Step

**Decision:** Repayment is a dedicated `LoanRepaymentStep` at sequence order 32,
not a negative loan draw or part of withdrawal execution.

**Why:** Repayment is a distinct debt-reducing transition. `LoanDrawStep`
rejects negative draws, and embedding repayment in withdrawal execution would
couple unrelated concerns.

**Consequence:** The step reads `WithdrawalDecision.is_repayment` and reduces
`loan_balance` by the excess withdrawal.

---

## Part 52: Periodic LTV Evaluation

**Decision:** LTV is evaluated once per month at end-of-month (step 66), after
interest accrual (step 65).

**Why:** The dataset is monthly. "Continuous" in the ERN decision context means
at every evaluation point within the simulation's temporal resolution. Interest
must be capitalized before the LTV check.

**Consequence:** The step enforces the 50% LTV constraint. A breach caused by
interest accrual triggers liquidation immediately.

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

## Part 52: Full-Universe Eligibility Is Diagnostic-Only

**Decision:** Part 52 canonical acceptance is the published-anchor
fixed-parameter feasibility surface for A2 (`1965-11`), A3 (`1965-11`), and A10
(`1929-09`). Full-universe runs are diagnostics.

| Layer | Cohorts | Role |
|---|---:|---|
| Historical market/CPI with observed FFR | 1,506 | Primary historical diagnostic |
| Workbook-native FFR sensitivity | 1,453 | Mandatory sensitivity |
| Distribution/projection | 1,739 | Projection-only diagnostic |
| Legacy terminal filter | 1,452 | Retired from eligibility policy |

**Why:** The article publishes only the case studies; neither the article nor
the Timing workbook defines a complete Part 52 universe. The 1,739 distribution
sheet is an SWR Toolbox artifact, not a Part 52 target. Without a source-defined
universe or independent published target, a full-universe count cannot be
canonical acceptance.

The 1,506 layer is preferred because every input is observed, not because it is
larger. Its 53 post-2021 cohorts use the frozen FRED extension permitted only in
the historical diagnostic, where market/CPI are observed, the FFR is within the
artifact endpoint, same-measure provenance and workbook overlap are retained,
and the artifact is not refreshed during the run. The 1,453 sensitivity bounds
the extension's effect.

**Consequence:** Full-universe reports must state the layer and dataset vintage,
report 1,506 alongside the 1,453 sensitivity, and never present either as
canonical acceptance. Test-only deterministic reproduction reproduces the
recorded workbook optimum within the documented tolerances; it does not prove
global optimality or replay GRG's iteration path. GRG-style solver numerical
limits are characterized for the active workbook model and tested edge cases,
as documented in [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md). Exact Frontline GRG
iteration-by-iteration replay is not reproducible from the available workbook
evidence and is an accepted limitation, not an actionable TODO task. See
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) for the reproduction contract.

---

## Part 52 Solver Reproduction Scope and Boundaries

**Decision:** The Part 52 reproduction is test-only deterministic evidence for
the recovered workbook model, not a production ERN methodology. It reproduces
the recorded active and secondary `BE:BL` Solver points at the active
`1965-10..1995-10`, `B25=3` workbook interval within documented tolerances.

**Scope:** Recovered workbook-dependent coverage includes `M34`/`M35`/`M36`
model semantics (including the cached `M35` monthly real-rate value and
`M36=1` debt-rate branch), `B25` values `1` through `4` with OFFSET-selected
draw/repay columns, nominal SPX input from `Return Data` column `D`, SPX-TR and
real branches, portfolio draw/repay behavior, alternate solvency/on-track
formulas, terminal-row handling, and generalized initial-row triggers including
recovered branch semantics.

**Boundaries:**
- The reproduction does not change canonical anchors, classifications,
  fixtures, acceptance criteria, or production behavior.
- It does not replay Excel Solver/GRG iterations or prove global optimality.
- No additional Solver target is evidenced by the recovered workbook. The 19
  named scenario summaries and four unnamed historical Store Results summary
  blocks (26 columns) are cached scenario results, not independently configured
  Solver runs; formula reproduction at recorded inputs is not Solver
  optimization reproduction.
- Exact Frontline GRG iteration-by-iteration replay is not reproducible from
  available workbook evidence and is an accepted limitation.
- Expanded branch/domain certification is documented under
  [Part 52 Certified Optimization](#part-52-certified-optimization); its
  guarantees remain conditional and bounded as stated there.
- A public or research-facing API and integration into production Part 52
  execution require separate scope and design decisions; they are outside
  `improvements/` absent an approved consumer requirement.
- Current canonical acceptance remains the A2/A3/A10 fixed-parameter feasibility
  surface in [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md).

**Why:** The formula evaluator and scan-and-refine optimizer justify
deterministic reproduction procedures while keeping the evaluator independent of
production. They do not provide evidence for additional workbook Solver targets:
the recovered specification records one active result and one secondary summary.
Expanding any area without new workbook evidence would add unvalidated scope.

---

## Part 52 Workbook Evidence Recovery

**Decision:** The authoritative workbook `Timing-Leverage-Calc.xlsx` (SHA-256
`e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38`) has been
recovered and inspected. This supersedes the earlier closure decision that
treated the workbook as unavailable and concluded that no additional workbook
evidence or implementation work was warranted.

`tools/ern/extract_part52_solver_spec.py` deterministically extracts and
validates the workbook-derived artifacts:

- `tests/fixtures/ern/part52_solver_workbook_spec.json` — recovered Solver
  configuration, formula semantics, and recorded active/secondary results
- `tests/fixtures/ern/part52_solver_workbook_1965_10.csv` and its provenance —
  Return Data input fixture for the 1965-10..1995-10 cohort
- `tests/fixtures/ern/part52_solver_workbook_1965_10_trajectory.csv` — cached
  active workbook trajectory
- `tests/fixtures/ern/part52_solver_workbook_1929_08.csv` and its provenance —
  Return Data input fixture for the 1929-08..1959-08 cohort
- `tests/fixtures/ern/part52_solver_workbook_1965_10_case_study.csv` and
  `tests/fixtures/ern/part52_solver_workbook_1929_08_case_study.csv` — cached
  case-study trajectories for both cohorts
- `tests/fixtures/ern/part52_solver_workbook_evidence.json` — workbook evidence
  manifest recording source hash, cohort row ranges, case-study sheet columns
  and formulas, cached scenario blocks, loan alternatives, Solver defined names,
  constraints, objective, decision variables, and reproduction boundaries

The manifest records the additional recovered workbook evidence:

- A second workbook cohort: 1929-08 through 1959-08 (360 withdrawal months
  plus terminal valuation), derived from the 1929 scenario block's month/year
  inputs and the same one-month OFFSET convention as the 1965-10 cohort.
- Cached scenario summary blocks `BE:BL` (1965) and `BP:BW` (1929), each with
  eight scenarios (`Base Case`, `Base case (50% LTV)`, `Timing Leverage`,
  `Loan repay`, `25% DD cutoff`, `30% DD cutoff`, `35% DD cutoff`,
  `PortfOnTrack`), plus the 1965 loan-alternative block `CC:CE` (`Loan through
  "Box Spread"`, `IB Margin Loan`, `HELOC`). These blocks contain cached values
  only; their scenario columns have no formulas.
- Four unnamed historical Store Results summary blocks on `Calc` rows `2:29`:
  `U:AC` (1929 batch), `AE:AM` (1965 batch), `AT:AW` (1965 loan sensitivity),
  and `AY:BB` (1929 loan sensitivity), 26 columns total. Their classification is
  `historical_cached_summary`, `unnamed`, `non_authoritative`, and
  `not_a_solver_target`. The manifest records each column's cached values,
  configuration inputs, and row semantics, together with block boundaries and
  counts. Rows `2:29` contain no formulas or column headers; no Calc formula,
  defined name, or chart series references those summary cells, and the charts
  target the active region (`Calc!AB39`/`AB40:AB400`, loan charts `AW:BA`,
  active rows `39:407`, trajectory rows `40:400`). All 26 columns are distinct
  and none exactly matches
  any of the 19 named scenarios. Under the current test-only evaluator only `U`
  and `V` fully reproduce every available formula row; the other 24 columns
  reproduce some rows but diverge on others. Historical Store Results remain
  cached evidence only and are not promoted to named scenarios, Solver targets,
  or current-model acceptance targets.
- `1929 Case Study` and `1965 Case Study` sheets with 361-row base-case
  portfolio trajectories and loan balances for four rate assumptions: `0.5%`,
  `1.25%`, and `2.75%` over FFR and `1.5% Real` via the `M36=1` branch.
  Portfolio and loan-balance columns `B:F` are static cached values. Ratio
  columns `G:J` are formula cells in every data row `6..366` (1,444 formula
  cells per sheet), represented through shared-formula master definitions and
  dependent-cell ranges without fabricating formula text not stored in the XML.
- One active Solver target: maximize `Calc!B12` (`B5*B11/12`) over decision
  variables `Calc!B11` and `Calc!B21` with the recovered hidden defined names
  and constraints. No additional Solver defined names, objective cells,
  decision-variable bindings, constraints, or starting points exist for the
  scenario blocks or loan alternatives. Those blocks are cached scenario
  results, not independently configured Solver runs or recoverable Solver
  optimization targets.
- Exact Frontline Systems GRG iteration-by-iteration replay is not reproducible
  from the available workbook evidence: the workbook contains no iteration trail
  or Solver starting point, and the proprietary GRG internals are not publicly
  documented. This is an accepted limitation, not an actionable TODO task.
  Legitimate GRG research metadata is preserved separately in
  `tests/fixtures/ern/part52_solver_grg_research_metadata.json`, outside the
  workbook-generated specification.

The independent formula evaluator in
`tests/support/ern/part52_workbook_formula.py` reproduces the case-study
trajectories for both cohorts and the supported formula rows of all 19 recovered
scenario summaries at their recorded WR/Borrow% inputs, using documented
blank-cell defaults. The supported formula rows are `10`, `12`, `13`, `14`,
`15`, `16`, `17`, `18`, `26`, `27`, and `29` where present; row `27` is absent
only where the workbook scenario cell is blank. Baseline SWR (`Calc!B10`) is
reproduced from the cumulative portfolio real-return series
`(O40-B6)/SUM(O40:O399)*12`, and real IRR (`Calc!B18`) is reproduced with a
Decimal Excel `RATE(360,B12,-B5,B16,1,0.04)` solver. The Decimal `RATE` helper
brackets a single sign-changing root and raises explicitly when no bracket
exists; it does not enumerate multiple roots or resolve roots within `1e-12` of
`-1`. This does not affect any workbook B18 case. This is formula reproduction,
not Solver optimization reproduction. The active-optimum formula and optimizer
reproduction remain as documented in the other Part 52 decisions in this
document.

The canonical A1-A11 functional scenarios, A2/A3/A10 published-anchor
acceptance, Part 19/20 anchors, CAPE artifacts, and production Part 52 behavior
are unchanged. Reconstructed optimizer outputs and cached scenario summaries
are not canonical acceptance criteria.

**Consequence:** Workbook evidence recovery is implemented and the earlier
closure decision is superseded. Exact Frontline GRG iteration-by-iteration
replay is not reproducible from available workbook evidence; no additional
Solver target is evidenced, and both the named scenario blocks and unnamed
historical Store Results summaries are cached scenario results rather than
Solver optimization targets. Historical Store Results are preserved as
non-authoritative cached evidence and are not promoted to current-model
acceptance targets. Those are accepted limitations, not conditional TODO tasks.
The approved expanded certification scope and AF35 interval construction are
documented in
[Part 52 Certified Optimization](#part-52-certified-optimization); the exact
global optimum of the active instance is covered by
[D042](#d042-exact-global-optimum-of-the-recovered-part-52-instance).

---

## Part 52 GRG-Style Solver Fidelity

**Decision:** The test-only deterministic GRG-style solver in
`tests/support/ern/part52_workbook_grg_solver.py` reproduces the recovered
active workbook optimum within WR `1e-6`, Borrow% `1e-6`, and monthly
consumption `1e-3` from its default configuration and from materially different
feasible starts (zero, moderate, and high Borrow% away from the recorded point),
while returning a strictly feasible point. The requested high start
`(WR=0.05, Borrow%=0.8)` is infeasible and is explicitly repaired to
`(0.03, 0.8)` before iteration 0; the high feasible-start fixture uses
`(0.03, 0.8)`. It preserves the recovered Solver settings as defaults but is not
a replay of Frontline Systems internals.

**Active-set, KKT, and termination contract:** Constraint activity is measured
with a dimensionless relative normalized residual
`|slack| / max(|limit|, |evaluated value|, floor)`, with per-constraint floors
of `$1` for monetary limits and `1e-6` for dimensionless ratios. This remains
well-defined for zero, near-zero, and badly scaled limits. `active_tolerance`
is an implementation choice with supported range `0 < active_tolerance <= 1e-3`
and is exercised through `1e-12`; it is not a recovered workbook setting.

Strict feasibility separately requires all raw constraint slacks to be
nonnegative. Approximate activity is not equality: KKT certification additionally
requires active normalized residuals no larger than
`min(active_tolerance, 1e-9)`, a nonnegative-multiplier stationarity check on
nearly independent active gradients, explicit dual feasibility, and explicit
complementary slackness over every inequality. Stationarity uses a fixed
relative tolerance of `1e-9` independent of `active_tolerance`; dual feasibility
uses `1e-12`; complementary slackness uses
`max_i |mu_i * slack_i| / max(1, |mu_i| * constraint_scale_i) <= 1e-12`, with
per-inequality raw products reported. The explicit inequalities are the four
recovered workbook constraints (`min_net_worth`, `terminal_net_worth`, `max_ltv`,
and `borrow_pct`, the Borrow% upper bound) plus the WR lower/upper bounds and
Borrow% lower bound. Equality-correction proposals may include constraints
within the documented near-boundary floor `max(active_tolerance, 1e-9)`, but
such a constraint is not classified active in the trace or KKT certificate
unless its normalized residual meets the active tolerance; proposals are
accepted only when the full evaluator confirms strict feasibility and objective
improvement.

Objective improvement uses the separate tolerance
`max(1e-12, precision * min_step)` so tighter convergence settings do not make
every measurable improvement invisible. `precision` is an implementation
parameter with several local roles: it scales that objective-improvement floor,
sets the candidate-direction floor `precision * max(1, ||grad_f||)`, and
triggers the line-search minimum-step exit when `max_step <= precision` (with
a separate `max_step <= min_step` check). These roles are deterministic
implementation choices, not recovered Frontline precision semantics. Tests
characterize selected positive `precision`/`min_step` combinations and verify
that only `kkt_certified` sets `converged=True`.

Candidate search combines the objective gradient, constraint-boundary tangent
rays, and coordinate directions with central finite-difference derivatives
using `gradient_step`. Because monthly consumption is linear in WR and
independent of Borrow%, the objective derivative is stable apart from Decimal
rounding and cancellation as the step shrinks. Constraint outputs are
path-dependent and piecewise. On the tested canonical point, large selected
steps changed piecewise envelope choices such as the month attaining maximum
LTV without changing discrete draw, repayment, or on-track branch flags, while
very small steps lost precision through Decimal rounding. Discrete
solvency-branch switching is tested separately during `B25=4` restoration. On
the tested canonical point, selected steps `1e-6`
through `1e-10` and `1e-12` kept constraint gradients within the characterized
reference deviation, whereas selected steps `1e-5` through `1e-2` exceeded it;
these selected values are characterization, not universal safe or unsafe
step-size bounds.

Line search re-evaluates the full formula model and attempts conservative
feasibility restoration by reducing WR for infeasible trials. Restoration
loops and re-evaluates constraints after each WR correction; a deterministic
canonical trial exercises a second correction driven by a tiny residual under
exact nonnegative feasibility checking. This is exact-feasibility rechecking,
not evidence of a substantial curved correction. Accepted points are checked
against freshly evaluated constraints and objectives, and crossing a `B25=4`
solvency branch recomputes the affected branch flags and constraints from the
restored point. Stale trial evaluation data is not accepted as the final
point.

Termination is reported through distinct statuses: only
`kkt_certified` sets `converged=True`; `approximate_stationary`,
`line_search_failed`, `restoration_failed`, `infeasible_trial`, `minimum_step`,
`iteration_budget_exhausted`, and `infeasible_start` are non-KKT outcomes.
`inconclusive` is reserved as the default field value for incomplete or
externally constructed results; no current `solve()` path returns it.
`approximate_stationary` is the classifier result when no failure kind is
recorded. A failed line search, failed restoration, insufficient step, or
exhausted budget never implies optimality. The adversarial tests in
`tests/integration/ern/test_part52_workbook_grg_replay.py` exercise
finite-difference step sensitivity, `precision`/`min_step`/objective-floor/
direction-floor/line-search interactions, false-KKT counterexamples,
active-tolerance sensitivity (`1e-6`, `1e-10`, `1e-12`) including stationarity
independence from `active_tolerance`, explicit complementarity and
variable-bound multipliers, restoration exact-feasibility rechecking and
fresh evaluation, discrete solvency-branch switching during restoration,
naturally occurring default `B25=4` restoration failures, failed restoration,
failed line search, infeasible starts including high-start repair, and
budget/minimum-step exhaustion. The scan-and-refine
optimizer is algorithmically independent but shares
`part52_workbook_formula`; it is not an independently implemented mathematical
model and no golden-section oracle exists.

Under the default GRG-style configuration, recovered `B25=4` with `M36=0` and
`M36=1` terminates `restoration_failed` while preserving the last accepted
strictly feasible iterate and never certifying KKT. This is a characterized
solver limitation, not a contradiction of the active workbook `B25=3`
reproduction contract or a new workbook target; the separate certified
optimization layer covers all recovered `B25=1..4`/`M36=0..1` branches.

**Boundaries:**
- The recovered objective, decision variables, limits, and fixed input
  constraints are verified from the recovered specification/fixtures; the
  search domain `WR in [0, 0.06]`, normalized active-tolerance semantics, KKT
  residual caps, explicit bound/complementarity tolerances, and
  objective-improvement floor are implementation choices, not workbook-defined
  settings.
- The returned point is a strictly feasible approximation within documented
  tolerances, distinct from the workbook's cached active point, which slightly
  exceeds maximum LTV and falls short of terminal net worth.
- Recovered convergence, automatic-scaling, and unbounded-iteration settings
  are retained as configuration evidence; KKT certification and failure statuses,
  the practical iteration safety budget, finite-difference scale/gradient noise,
  restoration assumptions, and active/domain choices are implementation
  decisions, not recovered Frontline semantics.
- Finite-difference gradients and single-variable WR restoration are numerical
  methods characterized on the active workbook model and synthetic
  KKT/line-search cases; tested step-size values are not guarantees, the
  default `B25=4` GRG restoration failure is a current limitation, and these
  methods are not proved universal.
- The solver does not prove global optimality, and tested starts do not
  establish behavior outside the recovered active model and domain. Broader
  solver numerical validation is not established by these tests.
- Exact Frontline GRG iteration-by-iteration replay is not reproducible from
  available evidence and remains an accepted limitation, not a TODO task.

---

## Part 52 Certified Optimization

**Decision:** The certified optimization layer is separate test-only support
for all recovered `B25=1`, `B25=2`, `B25=3`, and `B25=4` workbook branches and
both `M36=0` and `M36=1` debt-rate modes. Primary certified-validation evidence
uses the workbook's effective `1965-10..1995-10` cohort; the recovered
`1929-08..1959-08` cohort remains containment/branching evidence and is not a
primary certified-optimization cohort. The layer does not alter production Part
52 execution, the workbook-reproduction scan-and-refine optimizer, canonical
fixtures, published anchors, classifications, or acceptance criteria.

The `1929-08..1959-08` cohort fixture is verified against its provenance and
evidence manifest as 361 contiguous monthly observations from `1929-08-01`
through `1959-08-01`. Interval containment checks cover repayment-branch
uncertainty with conservative branch enclosure and exercise all eight
`B25`/`M36` combinations through the optimizer's normal evaluation paths;
direct interval sampling covers the default `B25=3`/`M36=0` branch. Verified
incumbents contain observed metrics; with `max_nodes=1` these remain
`UNRESOLVED` rather than certified optimization. The 1929 cohort and its
box/metrics are distinct from the `1965-10` cohort; shared specification
metadata retains 1965 identity but is not used to select the 1929 calculations.

The certified objective is to maximize withdrawal rate (`Calc!B11`, equivalent
to the active workbook's monthly-consumption objective `Calc!B12`) over decision
variables withdrawal rate and Borrow% (`Calc!B21`). Feasibility requires the
recovered workbook limits: `min_net_worth >= limit` (`S32 >= 1000` for the
active specification), `terminal_net_worth >= limit` (`S33 >= 250000`),
`max_ltv <= limit` (`B29 <= 0.50`), and `borrow_pct <= limit` (`B21 <= 1`).
The default configured domain is `WR in [0, 0.06]` and `Borrow% in [0, 1]`,
with default tolerance `1e-3`. An expanded `WR in [0, 0.10]` upper bound and
tighter `1e-4` tolerance are approved only when explicitly configured. The
configured domain is an explicit implementation assumption, not a workbook or
historical canonical limit.

The interval evaluator supports all recovered branches and debt-rate modes:
`B25=1` uses SPX drawdown, `B25=2` uses total-return SPX drawdown, `B25=3`
uses real SPX drawdown, and `B25=4` uses the solvency future-value comparison.
`M36=1` uses the exact-real twelfth-root enclosure for the debt real rate.
Outward-rounded Decimal intervals provide conservative hulls across uncertain
draw, repayment, and solvency branches; the weighted annual rate is enclosed
by interval arithmetic before monthly-rate conversion, with exact-real
monthly-rate and root guarantees. `B25=4` uses the division-free future-value
polynomial identity across zero or negative rate intervals.

### AF35 Interval Construction and Accepted Limitations

AF35 annual-rate computation uses exact point intervals with outward-rounded
interval multiplication and addition; both validation and `B25=4` branch paths
call the same shared AF35 helper before monthly-rate interval conversion. This
construction is independent of ambient Decimal context, and AF36 and M35 have
no equivalent scalar-before-interval inconsistency.

Input-digit resource validation runs before cache lookup for the supplied
Decimal representation, including numerically equal representations such as
`0.015` and `0.0150`. An over-limit representation therefore raises
`IntervalPrecisionExhaustionError` even when an equivalent within-limit
representation is already cached; interval containment is unchanged.

Accepted conservative behavior and known limitations remain:

- An exact AF35 `-1` can be conservatively rejected when the outward-rounded
  product interval lower endpoint falls below `-1`, with validation and branch
  both failing closed via `UnsupportedIntervalInputError`. This is accepted
  conservative behavior, not a containment defect.
- Optimizer certification status can vary at Decimal precision 2 because
  scalar candidate discovery uses the formula evaluator, also for `B25=3`.
  This is separate from interval-evaluator containment and does not demonstrate
  a containment defect.

Characterization coverage includes negative AF35 weights, evaluator-level
exact and below-`-1` rates, nonzero-width AF35 intervals through the evaluator,
pre-cache resource-limit validation for numerically equivalent
representations, and precision-2 scalar candidate-discovery variability for
`B25=3`, characterized separately from interval-based point verification.

LTV is evaluated with the workbook formula `debt / portfolio` for strictly
positive portfolio and exact fallback `1.01` for non-positive portfolio. A
strictly positive portfolio interval supports sound division; an entirely
non-positive portfolio interval gives `[1.01, 1.01]`; a zero-crossing portfolio
with zero debt gives `[0, 1.01]`. Otherwise no finite enclosure is fabricated:
`max_ltv` remains unavailable, while independently justified one-sided
`max_ltv_lower_bound` and `max_ltv_upper_bound` values support division-free
feasibility or infeasibility reasoning. Unavailable finite bounds are never
replaced with arbitrary finite values. Root-domain, precision/resource
exhaustion, and containment invariant failures propagate as distinct
exceptions and are never converted into finite enclosures or infeasibility
proofs.

A deterministic branch-and-bound search obtains incumbents from an initial
scalar grid configured by `initial_withdrawal_rate_steps=8` and
`initial_borrow_pct_steps=8` (a 9 x 9 grid of points) or caller-supplied
points. Scalar evaluation is candidate discovery only. A candidate becomes an
incumbent only after degenerate point-interval verification conservatively
proves every feasibility constraint; point verification consumes the
interval-evaluation budget separately from the scalar-evaluation budget.
Inconclusive point verification rejects the candidate without being classified
as a containment failure. Boxes are processed best-first by WR upper bound,
then Borrow% upper bound and insertion order. A box is pruned as infeasible
only when an interval enclosure proves a constraint fails for every point, with
equality retained, including division-free one-sided LTV lower-bound prunes.
Non-improving pruning requires a box's WR upper bound to be no greater than a
verified incumbent. Uncertain, unresolved, or failed boxes remain in
upper-bound accounting. Boxes split by exact-rational midpoint along the wider
normalized dimension.

**Default budgets and configuration contract:** `max_nodes=256`,
`max_interval_evaluations=256`, and `max_scalar_evaluations=1024` are separate
deterministic budgets. Defaults remain unchanged when expanded WR, alternative
Borrow% subdomains, tighter tolerance, or alternative budgets/grid steps are
explicitly configured. Certificate metadata reports the configured active
branch, specification identity, configured domain assumptions, and limitations.
There is no wall-clock budget.

**Status semantics and assumptions:**

- `CERTIFIED_GAP` — a point-interval-verified incumbent exists,
  `failed_evaluations == 0`, and `global_upper_bound -
  incumbent.withdrawal_rate <= tolerance`. Certified epsilon-optimality only for
  the configured domain, active recovered model, and tolerance, conditional on
  outward-rounded interval enclosures and conservative point verification.
- `UNRESOLVED` — a verified incumbent exists, but the tolerance gap was not
  closed within deterministic budgets, an evaluation failed, or unresolved
  boxes remain. Sound bounds are retained, but epsilon-optimality is not
  certified.
- `CERTIFIED_UPPER_ONLY` — no verified incumbent; only a sound upper bound is
  reported. No feasible point, lower bound, or gap is claimed.
- `CERTIFIED_INFEASIBLE` — no verified incumbent, complete box coverage by
  sound infeasibility proofs, no unresolved remainder, and no failed
  evaluations. It is not a general infeasibility claim outside the configured
  domain and model.
- `CONTAINMENT_FAILURE` — an interval enclosure, malformed interval result, or
  numerical evaluation contract was violated. Sound upper-bound information may
  be retained, but the result is non-certifying.
- `UNSUPPORTED` — specification/model validation failed or an unsupported
  branch/model was requested. No certificate or infeasibility proof is
  reported.

Status precedence is deterministic: `UNSUPPORTED` takes precedence over
`CONTAINMENT_FAILURE`; either takes precedence over certified/unresolved
outcomes. Root resource/precision exhaustion and inconclusive point
verification remain distinct non-certifying evaluation outcomes and are never
treated as infeasibility proofs.

**Scope limits:** This certificate applies only to configured domains within
the approved WR/Borrow bounds, the recovered `B25=1..4`/`M36=0..1` models, and
the reported tolerance. The primary cohort evidence is `1965-10`; `1929-08` is
containment/branching evidence only. It does not certify behavior outside the
configured domain, production behavior, public API behavior, canonical
acceptance, exact GRG iteration replay, or general global optimality. Exact
Frontline GRG iteration-by-iteration replay is an accepted limitation. The exact global
optimum of the active `1965-10`, `B25=3`, `M36=0` instance is proved separately in
[D042](#d042-exact-global-optimum-of-the-recovered-part-52-instance).

**Consequence:** Consumers must read statuses literally:
`UNRESOLVED`, `CERTIFIED_UPPER_ONLY`, `CONTAINMENT_FAILURE`, and `UNSUPPORTED`
are not certified optimality, and `UNSUPPORTED`/`CONTAINMENT_FAILURE` are not
infeasibility. The certified layer remains test-only research support.

---

## Simulation Contract Ownership

**Decision:** The execution pipeline owns mutable simulation state and the
simulation result/experiment contracts. `fbf.core.domain.model.simulation` and
its parallel `SimulationState`, timeline, result, statistics, and experiment
types are removed. `fbf.core.execution.pipeline.simulation.SimulationState`
remains the sole mutable simulation state.

**Why:** The domain layer contains immutable value objects and policy
contracts. Its simulation types had no consumers, duplicated execution-owned
contracts with different shapes, and created an ambiguous public API. The
execution pipeline is the layer that actually evolves state and produces
results.

**Consequence:** Consumers must import simulation state and results from the
execution pipeline. This breaking Tier 2 API change requires a Core minor
version increment; no compatibility aliases are provided.

---

## Legacy Debt Fixture Retirement

**Decision:** The standalone Part 49 debt fixture layer is retired. Its unique
known-answer month transitions and multi-month sequence now live in
`tests/integration/ern/test_debt_oracle.py`, alongside the independent oracle.

**Why:** The fixture module had no production consumer and its self-test
validated the oracle against a parallel fixture table rather than production
behaviour. The relocated tests preserve the independently derived exact
expected values without maintaining a parallel fixture layer.

**Consequence:** Add future debt known-answer cases directly to the oracle
integration suite. The oracle implementation remains independently maintained
and is not derived from production code.

---

## Execution Engine: Numba-only

**Decision:** Numba is the sole production execution engine. The legacy
`Decimal` engine, the Decimal fast path, the nine-step pipeline, execution
backend/strategy selectors, worker-count options, and parallel executor helpers
are removed.

**Why:** Two engines produced divergent recurrence, fee/timing semantics, and
permanent fallback ambiguity. Numba plus independent oracles removes that
divergence and forces unsupported configurations to fail explicitly.

**Alternatives rejected:** Deprecated selector aliases, a legacy AUTO fallback
that hides capability gaps, and silent Numba approximation of unsupported
workloads.

**Consequence:** One fail-closed capability dispatcher selects a Numba executor
for the complete plan. Unsupported configurations raise
`UnsupportedConfigurationError`; missing Numba raises an installation-guidance
`ModuleNotFoundError`. This breaking API change requires a Core minor version
increment.

---

## D037. Adopt the Shared Agent Workflow

**Context:** The FBF repositories had different, partly conflicting rules for
commits, open work, and project state. The owner chose one way of working for
all of them.

**Decision:** Follow `docs/WORKFLOW.md`. Work happens in one
worktree and branch per task, with small commits, and the coordinator integrates.
Decisions are numbered, open work lives in `improvements/`, and the current state
lives in `HANDOFF.md`. Agent roles and models are defined in `.claude/agents/`.

This replaces:

- one commit per phase, with authorization for each commit;
- `TODO.md` as the register of open work;
- the ban on progress records, only for `HANDOFF.md`, `docs/ROADMAP.md`, and
  `improvements/`.

**Alternatives rejected:** Linking to one copy outside the repositories. Each
repository is cloned on its own, so its rules must travel with it.

**Consequences and limits:** `docs/WORKFLOW.md` and `docs/TEMPLATES.md` are
identical in the three repositories and must change together. Rewriting history,
tagging, and publishing still need the owner's explicit authorization.

**Tests:** None. This decision changes process, not product behaviour.

---

## D038. LibreOffice Is Not a Dependency

**Context:** The Experiment E workbook tools and nine tests ran headless
LibreOffice to calculate formulas, so the suite failed on any machine without it,
including CI. `tests/unit/research/test_part20_experiment_e.py` already verifies
the same 18 anchors with an independent recurrence.

**Decision:** No tool or test may require LibreOffice. The builder writes formulas
only. The validator checks the manifest and formulas, and checks calculated values
only when given a copy saved by a spreadsheet application (`--recalculated`). The
tests that needed recalculation are removed.

This supersedes the LibreOffice recalculation requirement in
[Experiment E Excel Verification Is an On-Demand Shared-Source Calculation Cross-Check](#experiment-e-excel-verification-is-an-on-demand-shared-source-calculation-cross-check).

**Alternatives rejected:** Installing LibreOffice in CI, or skipping the tests when
it is missing. Both keep the dependency.

**Consequences and limits:** Anchor-mutation, input-sensitivity, and ordering checks
on the workbook are no longer automated. Anyone who changes its formulas must check
a recalculated copy by hand. No anchor, tolerance, or product code changes.

**Tests:** `tests/unit/scripts/test_part20_experiment_e_workbook.py`.

---

## D039. Delegate Implementation to Free-Tier Agent CLIs

**Context:** The owner chose Claude Code to coordinate work and external agent
CLIs to implement assignments, using their free tiers.

**Decision:** Claude Code is the coordinator. External agent CLIs implement
assignments using the routing and free-tier rules in
`docs/AGENT_CLIS.md`. The coordinator reviews their diffs,
runs the gate, and commits. For external CLIs, this supersedes D037's
worker-commit rule and agent-model rules. `docs/AGENT_CLIS.md` is a third shared
file alongside `docs/WORKFLOW.md` and `docs/TEMPLATES.md`.

**Alternatives rejected:** Claude subagents as default implementers, because
the owner wants external CLIs to implement (they remain the last resort);
Gemini CLI, retired for individual accounts; paid tiers.

**Consequences and limits:** Never buy credits, enable paid overage, add a
payment method, or switch to a paid API key. When a quota runs out, use the
next CLI in the routing table. Only when every external quota is used up may the
coordinator run Claude subagents, following the repository rules.
Routing is provisional and must be updated with evidence from real assignments.
Availability is tracked in the owner-editable register because some CLIs give
no reset time. Gemini CLI was rejected; the Gemini API free tier is wanted
instead and awaits the owner's key.

**Tests:** None. This decision changes process, not product behaviour.

---

## D040. Run CI Only for Releases and Use Development Versions

**Context:** Every push started a GitHub Actions run that repeated the local gate,
and following those runs cost agent tokens. The packages also declared version
`0.1.0`, as if it were already released.

**Decision:** Tests run locally during development and on GitHub only for releases.
`.github/workflows/ci.yml` runs on `v*` tags and by manual start (`workflow_dispatch`), not on pushes or pull requests.
All three packages stay at `0.1.0.dev0` until the owner releases 0.1.0.

**Alternatives rejected:** The literal `0.1.0-SNAPSHOT`, because it is not a valid
Python version and the package would not build.

**Consequences and limits:** Between releases nothing checks Python 3.13 or a clean
environment automatically, so a problem there appears only at release time. Start
the workflow by hand after a risky dependency or packaging change.

**Tests:** The package builds and reports `0.1.0.dev0`.

---

## D041. Reference the General Instructions from a Separate Repository

**Context:** The three FBF repositories each kept an identical copy of the general
instructions. Every change had to be made three times, and other projects or
computers could not reuse them.

**Decision:** `WORKFLOW.md`, `TEMPLATES.md`, and `AGENT_CLIS.md` live only in the
private repository `Raikuro/superagente-web`, cloned next to this one.
[`AGENTS.md`](../AGENTS.md) references it and keeps the rules specific to this
repository. This supersedes the shared-copy rule in D037 and D039; the rest of
both decisions stands. References to `docs/WORKFLOW.md`, `docs/TEMPLATES.md`, and
`docs/AGENT_CLIS.md` in earlier decisions now mean the files there.

**Alternatives rejected:** A Git submodule, because it adds a pinned commit to
update in every repository and breaks public clones. Moving `.claude/agents/` and
`tools/` too, because Claude Code reads agents from the project and the quality
gate must work in a public clone.

**Consequences and limits:** Reading a file costs the same tokens wherever it is,
and work across repositories now reads one copy instead of three. Public
contributors cannot see the general instructions, so `AGENTS.md` must be enough on
its own. The reference is not pinned: a change there applies to every project at
once.

**Tests:** None. This decision changes process, not product behaviour.

---

## D042. Exact Global Optimum of the Recovered Part 52 Instance

**Context:** D033 certifies only epsilon-optimality inside a configured domain.
Improvement 001 asked for a formal proof or a globally valid exhaustive method, with
a defined model and scope.

**Decision:** The scope is the instance frozen in
`research/part52_global_optimality/stage0/`: cohort `1965-10..1995-10`, `B25=3`,
`M36=0`, in exact rational arithmetic over the recovered decimal strings. Within it, a
certificate proves the unique global maximum over every real WR and every Borrow% up
to 1. This is wider than the stage 0 domain (`WR <= 0.06`, `Borrow% >= 0`). Floats only
propose witnesses; a checker that never calls the solver proves them with exact
fractions. The result and proof are in
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#part-52-exact-global-optimum).

**Alternatives rejected:** Tightening the D033 interval search, because it never
reaches a zero gap and still needs a bounded domain. Numerical sampling, because it
proves nothing between points. Minimizing every cell exactly, because it takes about
two minutes and only the best cell needs its exact minimum.

**Consequences and limits:** The proof does not cover other `B25` or `M36` values,
other cohorts, or Excel's binary-double execution; extending it is not planned. For
`B25=4` the branches depend on the decision variables, and for `M36=1` the monthly
debt rate is irrational, so this method does not apply as it is. D033 remains the
evidence for those models on the `1965-10` cohort. The certificate is test-only and
changes no production behaviour, anchor, or acceptance criterion.

**Tests:** `tests/integration/ern/test_part52_workbook_exact_optimizer.py` (certificate,
uniqueness, active constraints, agreement with an independent exact calculation and
with the workbook evaluator, and rejection of altered certificates).
