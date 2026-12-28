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

Cite decisions by number. A new decision takes the next number, D043, with the heading
`## Dnnn. <Title>` and a row here. Numbers of deleted decisions are not reused.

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
| D035 | [Debt Known-Answer Cases Live in the Oracle Suite](#debt-known-answer-cases-live-in-the-oracle-suite) |
| D036 | [Execution Engine: Numba-only](#execution-engine-numba-only) |
| D037 | [D037. Adopt the Shared Agent Workflow](#d037-adopt-the-shared-agent-workflow) |
| D038 | [D038. LibreOffice Is Not a Dependency](#d038-libreoffice-is-not-a-dependency) |
| D040 | [D040. Run CI Only for Releases and Use Development Versions](#d040-run-ci-only-for-releases-and-use-development-versions) |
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
requires exactly one value per array.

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

**Consequence:** Numba execution uses slice-based dispatch. Cohorts are never
split. Process-parallel execution is not a production strategy.

---

## Policy Instance Sharing

**Decision:** Reuse one policy instance per distinct parameter value rather
than creating a fresh object per simulation unit.

**Why:** Parameterized studies repeat policy values across units. Sharing
replaces about 626k objects with roughly 14 instances and cuts plan-build RSS by
about 46%.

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
production through a second engine.

**Why:** SWR research requires exact expected values. Oracle comparison uses
exact `Decimal` equality; a discrepancy is a defect, not a tolerance issue.
Independent oracles make correctness verifiable without a parallel production
engine.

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

**Decision:** The four Experiment E Bear→Bull/Bull→Bear cases are Tier 3
research-adapter trajectories. No canonical CSV selector, CLI option, or
`StudyConfiguration` preset exists for them. Consumer-facing Experiment E presets
and arbitrary synthetic input sequences are outside Core product scope.

**Why:** The article presents Experiment E as a deterministic 10-year case study
with fixed inputs, not as a dataset selector or workflow. The canonical Part 20
CLI study is the 320-cell glidepath grid. Programmatic construction is available
through the public prescribed-dataset APIs.

**Consequence:** Experiment E is exercised only by the research adapter and the
audit matrix. A consumer-facing preset or synthetic-sequence generator needs a
separately approved scope and design decision.

---

## Experiment E Case Study Uses the Fee-Free Table Convention

**Decision:** Experiment E uses a zero expense ratio to reproduce the published
Table 01/05 case study. The general `0.05% p.a.` ratio applies only to the Part 20
historical planner. There is no Experiment E fee variant.

**Why:** The published Year 0 post-withdrawal balances and Year 1 opening values
reconcile exactly without a fee (Table 01: `675,500 × 0.70 + 289,500 × 1.08 =
785,510`). Applying `0.05%` would not reproduce them. The author's `0.05%`
reference (comment of 2019-05-22) concerns the article's calculations in general.

**Consequence:** The year-end realization convention reproduces the annual table
only; it does not establish a historical monthly return path.

---

## Experiment E Withdrawal-Source Anchors Are Net Asset-Funding Shares

**Decision:** The eight published Experiment E withdrawal-source percentages are
cumulative net pre-withdrawal minus post-withdrawal stock/bond funding shares,
including rebalancing trades. They are neither allocation weights nor gross-sale
shares.

**Why:**

- The article labels the columns `Withdrawals at the beginning of the Year —
  Stocks / Bonds` and states that rebalancing happens with the withdrawal, so the
  post-withdrawal portfolio holds the target weights. Net funding is therefore
  invariant to the order of gross sales and purchases.
- Table 01 Year 1 shows a negative stock withdrawal (`-67,013`) that only
  rebalancing purchases explain.
- Allocation-weight and gross-sale candidates fail all eight share anchors, while
  the net interpretation matches all 18 Experiment E anchors at display precision.

**Consequence:** Negative shares and shares above 100% are valid and must not be
clipped. The evidence is in
`tests/fixtures/ern/part20_experiment_e_primary_source.json` and is tested by
`tests/unit/research/test_part20_experiment_e.py`.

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

## Part 19/20 Difference-Attribution Variants Are Internal Audit Hypotheses

**Decision:** Three internal audit hypotheses about the Part 19/20 differences are
not ERN methodology and are not explanations of the remaining differences:

- **A — execution ordering** (`return → withdrawal → rebalance`): rejected.
  Primary sources establish withdrawal before return; see
  [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#ordering-and-fees).
- **B — nominal ATH:** rejected. The author states that the ATH basis is the
  CPI-adjusted total-return index at the last monthly close; see
  [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#active-glidepath-ath).
- **C — A plus B:** rejected with its components.

**Why:** Besides contradicting the sources, ordering A does not help: a market-first
counterfactual on the 46 Experiments A–D anchors improves 3 classifications,
worsens 15, and raises the aggregate absolute error from `36.55` to `42.45`. It is
sensitivity evidence only, frozen under `tests/fixtures/ern/` and regenerated by
`tools/ern/build_part20_market_first_counterfactual.py`.

**Consequence:** Do not reopen A, B, or C without new primary-source evidence or a
newly specified independent hypothesis.

---

## Part 19/20 Residual Anchor Attribution Closure

**Decision:** The 20 Part 19/20 anchors that the canonical audit classifies
`UNEXPLAINED DIFFERENCE` are accepted as unresolved limitations with the attribution
`UNATTRIBUTED`. No complete causal explanation is established for any of them.

**Why:** Numerical reproduction is necessary but not sufficient for attribution.
A July 2017 data cutoff explains part of the Experiment C drift, and some variants
reproduce individual displays exactly, but only with conventions that the articles
do not state: the forward projection, the CAPE lag, the return/CPI vintage, and the
percentile and rounding rules. The author ran these simulations in Matlab and does
not share the code, so those conventions cannot be verified.

**Consequence:** Anchors, data, thresholds, classification rules, and production
behaviour stay as they are. Do not promote a controlled comparison to a causal
attribution, and do not reopen the investigation, without new primary-source
evidence. The recovered 2017 CAPE vintages are research-only.

**Evidence:** The per-anchor values, variants, and dispositions live only in the
fixtures `tests/fixtures/ern/part1920_residual_*.json`, of which
`part1920_residual_closure_ledger.json` holds the outcome. The findings that
matter for the methodology are in
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#part-1920-residual-differences).

---

## Part 3 Historical Provenance Limitations

**Decision:** Three provenance limits are accepted; none is an implementation
defect: the exact 2016 Shiller CAPE vintage cannot be established, the workbook's
1871-1880 CAPE values cannot be derived independently, and equivalence with the
original GNU Octave source cannot be proven.

**Why:** Part 3 gives no download date, file version, or vintage. The archived
snapshot is contemporaneous but not proven identical to the author's file, and
Shiller's files omit pre-1881 CAPE, which cannot be reconstructed without
undocumented earnings history. The Octave code is unavailable.

**Consequence:** Canonical CAPE is the workbook-only extraction. Do not substitute
the archived snapshot, build a replacement series, or claim source-code
equivalence. The effect on published anchors is bounded in
[`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md#historical-cape-provenance-and-2016-vintage).
Revisit only if new primary-source evidence appears, such as the author's exact file.

---

## Historical FFR Provenance Limitation

**Decision:** The workbook's pre-1954 FFR segment is accepted as a recorded fidelity
limitation. It is the workbook's splice fallback and has no documented upstream
vintage.

**Why:** No validated source for that period exists within the dataset policy.
Undocumented external reconstruction would introduce unvalidated rate behaviour
into the Part 52 diagnostics.

**Consequence:** `data/inputs/ern/ffr.csv` is frozen, and external FFH/T-bill
reconstruction must not replace the segment. Revisit only if an authoritative source
meets the dataset policy and an approved scope accepts its impact. Provenance is in
[`DATASETS.md`](../DATASETS.md#ffr-frozen-exception).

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

**Decision:** Part 42 has no published-table replication. Its coverage is
structural and oracle-based.

**Why:** The published tables are not a clean oracle for the Numba path: they depend
on the data vintage, and their Social Security scenarios do not match the signed
external-cash-flow semantics.

**Consequence:** Do not add a Part 42 published-table audit, fixture, or aggregation
module.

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

**Why:** It reproduces a small set of annual spending cells rather than validating
the full market path. `fbf.core.research.part49_preliminary` uses hardcoded
analytical parameters and no canonical dataset.

**Consequence:** Regenerating canonical data requires no Part 49.1 recheck. Do not
promote chart or visual estimates to exact oracles, and do not use Part 49.1 as
production acceptance.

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
canonical acceptance.

---

## Part 52 Solver Reproduction Scope and Boundaries

**Decision:** The Part 52 Solver reproduction is test-only evidence for the
recovered workbook model, not production ERN methodology. It reproduces the recorded
active optimum and the formulas behind the cached scenario summaries.

**Why:** The workbook evidences exactly one Solver target. Its named scenario blocks,
loan alternatives, and unnamed Store Results blocks are cached results without
independent Solver configuration, so treating them as targets would add unvalidated
scope.

**Consequence:** Canonical acceptance is only the A2/A3/A10 feasibility surface
([D029](#part-52-full-universe-eligibility-is-diagnostic-only)). A public API for the
solvers, or their integration into production, needs its own scope and design
decision. The model and results are in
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

## Simulation Contract Ownership

**Decision:** The execution pipeline owns mutable simulation state and the simulation
result and experiment contracts.
`fbf.core.execution.pipeline.simulation.SimulationState` is the only mutable
simulation state; the domain layer defines no parallel types.

**Why:** The domain layer contains immutable value objects and policy contracts. The
execution pipeline is the layer that evolves state and produces results, and
duplicate contracts would make the public API ambiguous.

**Consequence:** Consumers import simulation state and results from the execution
pipeline.

---

## Debt Known-Answer Cases Live in the Oracle Suite

**Decision:** Known-answer debt transitions and sequences live in
`tests/integration/ern/test_debt_oracle.py`, next to the independent oracle. There is
no separate debt fixture layer.

**Why:** A parallel fixture table would validate the oracle against itself rather than
against production behaviour.

**Consequence:** Add debt known-answer cases to that suite. The oracle is maintained
independently and is never derived from production code.

---

## Execution Engine: Numba-only

**Decision:** Numba is the sole production execution engine. There is no `Decimal`
engine, backend or strategy selector, worker-count option, or parallel executor.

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
