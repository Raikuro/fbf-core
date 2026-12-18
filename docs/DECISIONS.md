# Architectural Decisions

Durable decisions whose rationale should survive implementation churn. Each
record states the choice, why it was made, and the consequence a future
maintainer must respect. Superseded variants and historical implementation
narratives are omitted.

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

---

## Multi-Horizon Execution

**Decision:** Execute the longest horizon per family and derive shorter
horizons by truncation. Derived results reuse identical objects. Work is split
into cohort-aligned slices and merged in plan order.

**Why:** Derivation cuts month-work by about 3× without changing semantics
(for example 169M → 56M months). Whole-plan materialization would hold about
0.37 MiB per unit, extrapolating to roughly 110 GiB for a full ERN grid;
sliced dispatch bounds peak memory.

**Consequence:** Numba execution uses slice-based dispatch. Cohorts are never
split. Process-parallel execution is not a production strategy.

---

## Policy Instance Sharing

**Decision:** Reuse one policy instance per distinct parameter value rather
than creating a fresh object per simulation unit.

**Why:** Parameterized studies repeat policy values across units. Sharing
reduced about 626k objects to roughly 14 instances and plan-build RSS by 46%.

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
production through a second engine. The documented T vs T+1 and fee-convention
differences remain separate comparison targets.

**Why:** SWR research requires exact expected values. Oracle comparison uses
exact `Decimal` equality; a discrepancy is a defect, not a tolerance issue.
Independent oracles make correctness verifiable without a parallel production
engine.

**Consequence:** ERN E2E gates are opt-in. The float64 Numba engine is the sole
production path. Float boundary divergences are documented and pinned.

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
`StudyConfiguration` preset is added for them. The absence of a canonical preset
workflow is an accepted scope limitation.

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
matrix only. A consumer-facing preset workflow requires a separately approved
scope and must not be added to Core opportunistically.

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

## Part 19/20 Difference-Attribution Variants Are Internal Audit Hypotheses

**Decision:** ERN's published Part 19 and Part 20 glidepath configurations are
distinct from the Part 20 audit difference-attribution hypotheses A/B/C. ERN
publishes 24 Part 19 glidepaths (2 endpoints × 3 starting points × 2 slopes ×
2 passive/active modes) and 32 Part 20 glidepaths (the 24 plus 8 additional
paths). The internal audit hypotheses are:

- **A — execution ordering:** `return → withdrawal → rebalance`. This
  market-first ordering remains an internal historical hypothesis only; primary
  sources establish that ERN withdrew before the month's return.
- **B — nominal ATH:** change the underwater/all-time-high basis to the nominal
  S&P 500 total-return index.
- **C — A plus B:** apply both changes.

B is superseded by the author's explicit clarification that the ATH is the
CPI-adjusted real total-return index using the last monthly close. A was
assessed historically on 46 earlier Experiments A–D research anchors in the V1
execution-order isolation. That V1 reorder was a structural no-op:
`MarketEvolutionStep` only revalued the portfolio at the current snapshot, while
`SimulationStateUpdateStep` advanced the snapshot later. Moving the former
therefore did not apply a return before withdrawal, and V1 provided no causal
evidence about execution ordering.

A separate market-first counterfactual was subsequently run as sensitivity
evidence only. It is not a reproduction of ERN's published methodology. It
replaced the workbook recurrence with `return → withdrawal` for the same 46
historical Experiments A–D anchors (A 10, B 7, C 25, D 4; a subset of the
current 87-anchor fixture, which is 69 A–D plus 18 Experiment E anchors) on
current canonical data. The baseline recurrence was `V ← (V − C) × g`; the
counterfactual recurrence was `V ← V × g − C`, with depletion checks mirrored
to the ordering.
The baseline and counterfactual classifications were `19/2/25` and `9/9/28`
(REPRODUCED/EXPLAINED/UNEXPLAINED). In total, 33/46 anchors changed (A 9, B 5,
C 17, D 2); 15 classifications transitioned, with 2 improvements and 13
worsenings. Changed A/B/D anchors moved by one display ULP, while the Experiment
C anchors moved by −2 to −10 display ULPs. Experiment C worsened in aggregate:
6 cells narrowed absolute error, 11 widened, and 8 were unchanged; aggregate
absolute error rose from 65.1 to 67.7. This counterfactual is sensitivity
evidence, not a reproduction of ERN's methodology. The Part 20 annual
beginning-of-period withdrawal case study cannot be generalized into proof of the
monthly Part 19 implementation.

The market-first counterfactual is a separate sensitivity experiment. A durable
artifact is committed under `tests/fixtures/ern/` and is regenerated by
`tools/ern/build_part20_market_first_counterfactual.py`. It retains the 46
per-anchor results and the raw per-cohort outcomes, and it pins the dataset,
manifest, canonical-audit, and selector hashes. The artifact reproduces the
recorded baseline/counterfactual classifications and the Experiment C aggregate
exactly. It remains sensitivity evidence only; it does not attribute the
residual anchors and does not change production or canonical acceptance.

**Reassessment against current canonical data.** The remaining A/C question is
whether either hypothesis can explain the historical baseline drift or the
residual anchor differences. It cannot. A is not ERN's method: primary sources
establish withdrawal-first ordering, V1's reorder was a structural no-op, and
the separate market-first counterfactual changed 33/46 anchors but produced 13
worsenings against 2 improvements and raised aggregate absolute error from 65.1
to 67.7, so it does not explain the residual. B is not open: the author's
clarification fixes the ATH basis as the CPI-adjusted real total-return index,
and the current baseline already uses that basis; the nominal-ATH premise is
superseded. C was never independently executed and, as A + B, inherits A's
rejection and B's supersession; it remains withdrawn and is not a candidate
explanation. The drift from the V1 baseline of 44 UNEXPLAINED / 2 REPRODUCED to
the current 19 REPRODUCED / 2 EXPLAINED / 25 UNEXPLAINED is therefore not an
A/C effect. It coincides with demonstrated data and methodology changes: the
Part 20 cohort population grew from 1,485 to 1,739 CAPE-available cohorts
(under the V1-era cohort-start conditioning the binary split was 383 HIGH /
1,102 LOW; today's prior-month conditioning yields 416 HIGH / 1,323 LOW), actual
returns now extend through 2026-06 instead of 2016-09 (the forward-projection
boundary moved from 2016-10 to 2026-07), CAPE conditioning moved to the prior
month, CAPE values moved from four-decimal rounding to exact workbook precision,
the 0.05% expense-ratio convention was introduced, and the ATH basis was
corrected to the real total-return index. The expense-ratio forensic
at commit `0442fd7` found zero anchor changes at 0.05% and 0.10% on the
then-current 46 anchors, so the fee path is not a demonstrated anchor-level
cause. The exact contribution of the other factors is not decomposed per anchor;
the durable counterfactual artifact retains the per-anchor and per-cohort data,
but no attribution analysis has been performed.

A/C status is therefore resolved as attribution hypotheses: A is rejected
because it is not ERN's method, B is superseded, and C remains withdrawn and is
not independently validated. The resolution is scoped to attribution status; it
does not assert that C was numerically executed, and C's inherited status rests
on its definition as A + B. The residual UNEXPLAINED anchors recorded for the
historical 46-anchor baseline remain unattributed and require independent
hypotheses; they are not an A/C result and are tracked separately in
`TODO.md`.
The Experiment E deterministic allocation-anchor ordering hypothesis is a
separate, untested source/reference ambiguity and is not part of this closure.
The A/B/C definitions and experimental conclusions come from the historical
audit, not from the ERN articles. No production recurrence, canonical anchor,
classification rule, or acceptance matrix is changed.

The actual monthly ordering used by ERN is established by primary sources as
withdrawal-first: the withdrawal is taken at the beginning of the month, then
the month's real market return is applied, and the next withdrawal/rebalance
occurs at month end.

- [Part 1](https://earlyretirementnow.com/2016/12/07/the-ultimate-guide-to-safe-withdrawal-rates-part-1-intro/),
  "Methodology in detail": the initial withdrawal is taken at the previous
  month's close; "The remainder of the portfolio grows at the real market return
  during the current month. At the end of the month the retiree withdrawals the
  next monthly installment and rebalances the portfolio weights to the target
  equity and bond shares."
- [Part 8](https://earlyretirementnow.com/2017/02/01/the-ultimate-guide-to-safe-withdrawal-rates-part-8-technical-appendix/),
  "Deriving SWRs analytically": "even the final month’s withdrawal is subjected
  to a return rT because the withdrawal comes out at the beginning of the month
  while the final asset value is marked at the end of the final month."
- [Part 39](https://earlyretirementnow.com/2020/08/05/rebalance-swr-series-part-39/),
  "Some preliminary calculations" and "Case studies": monthly rebalancing was
  assumed "throughout the entire series," explicitly including Part 19 and
  Part 20; the first withdrawal for a September 1 retirement occurs on August
  31, before the first month's return. Part 39's description of withdrawing and
  rebalancing after applying a month's returns is consistent with Part 1's next
  month-end installment, which then precedes the following month's return.

The market-first alternative (`return → withdrawal → rebalance`) pairs the
withdrawal with the preceding return and is contrary to Part 8 and Part 39. The
initial withdrawal at the previous close is not a separate exception; it is the
first installment of the same withdrawal-before-return convention. The Part 20
annual case study is specific to that deterministic example and is not needed
for the conclusion.

**Article source:** [ERN Part 19](https://earlyretirementnow.com/2017/09/13/the-ultimate-guide-to-safe-withdrawal-rates-part-19-equity-glidepaths/),
section "Simulation assumptions" (24 glidepath configurations; passive/active
definitions); [Part 19 author comment
#35147](https://earlyretirementnow.com/2017/09/13/the-ultimate-guide-to-safe-withdrawal-rates-part-19-equity-glidepaths/comment-page-4/#comment-35147)
(2025-01-10) establishing the CPI-adjusted real total-return month-end ATH;
[ERN Part 20](https://earlyretirementnow.com/2017/09/20/the-ultimate-guide-to-safe-withdrawal-rates-part-20-more-thoughts-on-equity-glidepaths/),
sections "More on the glidepath mechanics" and "Back to the historical
simulations: more glidepaths" (32 glidepath configurations, additional 30-year
horizon and CAPE split); [Part 20 author comment
#15225](https://earlyretirementnow.com/2017/09/20/the-ultimate-guide-to-safe-withdrawal-rates-part-20-more-thoughts-on-equity-glidepaths/comment-page-2/#comment-15225)
(2019-05-22) recording the general `0.05% p.a.` weighted expense ratio.

**Project source:** Historical audit §10 at commit `0442fd7`
(`docs/research/ern_part20_e2e_audit.md`, deleted from the current tree);
`tests/functional/ern/test_part20_e2e_audit.py:791-800`;
`src/fbf/core/research/part20_aggregation.py:145-160`;
`docs/ERN_METHODOLOGY.md` §1 "Ordering and fees" and "Active-glidepath ATH".

**Why:** The articles define the published glidepath configurations and their
simulation assumptions, but they do not define A/B/C. The historical audit is
the source of those internal hypotheses and of the 46-anchor V1 assessment of the
historical Variant A hypothesis. That V1 implementation was a structural no-op:
it did not execute or validate the alternative market-first recurrence, so its
zero-change result is not evidence for or against that recurrence. The later
market-first counterfactual is separate sensitivity evidence and must not be
retroactively attributed to V1. The primary-source timing evidence independently
rules out market-first ordering as ERN's method and leaves Variant A as a
rejected internal hypothesis. The author's ATH clarification makes B a
superseded historical specification. The historical A/C evidence is
data-dependent, but it no longer leaves A/C open as attribution hypotheses.

**Consequence:** Legacy T2.1 runtime evidence strings such as "variant isolation
pending" and "variant isolation not run" describe the historical baseline and
are not current-status or causal claims. No simulation recurrence, anchor,
classification, or acceptance-matrix change is made. The runtime
ordering-evidence string is updated to cite the established ERN order. The
market-first counterfactual remains sensitivity evidence only and is not a
reproduction of ERN. A/C status is resolved as above; unattributed residual
anchors are tracked separately in `TODO.md`.

---

## Part 3 CAPE Provenance Limitations

**Decision:** The exact 2016 Shiller CAPE vintage used by ERN cannot be
established, and the workbook's pre-1881 CAPE values cannot be independently
derived. Both are accepted as unresolved historical provenance constraints, not
implementation defects. No reconstruction, substitute series, or replacement
fixture is introduced.

**Project source:** `docs/ERN_METHODOLOGY.md` "Historical CAPE provenance and
2016 vintage" and "Historical uncertainty assessment"; `DATASETS.md`
"Non-canonical and research-only artifacts".

**Why:** Part 3 gives no download date, file version, or historical data
vintage. The available Wayback snapshot is contemporaneous but not proven
identical to the author's file; the current workbook differs from it across
every overlapping month; and both the archived and current Shiller files mark
1871-1880 CAPE as unavailable. The workbook's 120 early values have no
documented source or derivation, and a ten-year CAPE for 1871-1880 cannot be
reconstructed without undocumented pre-1871 earnings history. The controlled
vintage-sensitivity experiment bounds the effect on published anchors but does
not recover the source provenance.

**Consequence:** Canonical CAPE remains the workbook-only extraction. The
archived snapshot must not be treated as the exact 2016 source or substituted
for the canonical series. The retired 2016-vintage replacement fixture must not
be recreated. The pre-1881 limitation affects only the earliest cohorts'
CAPE-regime membership; the exact-vintage difference changes some historical
regime classifications, but the controlled experiment bounds published-anchor
sensitivity. Revisit only if new primary-source evidence becomes available,
such as the author's exact 2016 vintage file or documented pre-1871 earnings
history.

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
canonical acceptance. Full Solver replication remains a separate deferred
milestone. A test-only deterministic reproduction of the recorded workbook
optimum is complete; it does not prove global optimality or replay GRG's
iteration path. See [`ERN_METHODOLOGY.md`](ERN_METHODOLOGY.md) for the
reproduction contract.

---

## Part 52 Phase C Reproduction Scope

**Decision:** Phase C of the Part 52 Solver replication is scoped to
reproduction contract consolidation and consistency hardening. Phase C is a
limited reproduction-consolidation effort; it does not authorize full Solver
replication, global-optimality proof, or GRG iteration replay. It documents a
single deterministic reproduction procedure and reconciles the production-kernel
reproduction test with the Phase B2 non-monotonicity finding. It does not add
workbook scenarios or cohorts, expand the formula evaluator, expose a public or
research-facing API, integrate the reproduction into production, or change any
canonical ERN anchor, classification, fixture, or acceptance criterion.

**Why:** Phase B1 delivered an independent test-only formula evaluator and Phase
B2 delivered a deterministic scan-and-refine optimizer that reproduces the
recorded workbook optimum within the established tolerances. Those results
justify making the existing reproduction easier to rerun and keeping its status
and assumptions consistent. They do not provide evidence for additional workbook
Solver targets: the recovered specification records one active Solver result and
one secondary summary at the active `1965-10..1995-10`, `B25=3` point. They also
do not establish a consumer for a public API, and the evaluator's value depends
on remaining independent of the production Part 52 kernel. Expanding any of
those areas would add unvalidated scope without new workbook evidence.

**Included:**
- C0: scope definition, `TODO.md` traceability, this decision record, and the
  stale B2 status correction in `docs/ERN_METHODOLOGY.md`.
- C1: a documented deterministic reproduction procedure covering the independent
  evaluator/optimizer and the production-kernel comparison.
- C2: reconciliation of the production-kernel reproduction test's monotonicity
  assumptions with the Phase B2 finding, without changing production behaviour.
  C1 is recommended before C2. C2 must preserve or equivalently strengthen the
  existing coarse-grid regression and add a non-monotone counterexample
  regression at the documented Borrow% `0.975`-`1.0` region; `TODO.md` records
  the full acceptance criteria.

**Excluded and deferred:**
- Additional workbook cohorts or scenarios; no additional recorded Solver target
  is recovered or evidenced.
- Expanded formula/evaluator coverage (`M35`/`M36`, `B25` values other than `3`,
  nominal drawdown/repayment columns, generalized triggers, and zero/negative
  LTV fallbacks); excluded from Phase C and subsequently authorized under Phase
  D1 (`TODO.md` "Part 52 scope", Phase D).
- A public or research-facing API; no justified consumer exists.
- Integration with production Part 52 execution; it would remove the
  independent-oracle property required by Phase B1.
- Exact Excel GRG iteration replay, global-optimality proof, and certified
  scan-resolution guarantees; tracked in `TODO.md` "Part 52 scope", Phase D
  (D2), and not required for project acceptance.

**Consequence:** Phase C cannot change canonical anchors, classifications,
fixtures, or production methodology. Full Solver replication remains a separate
deferred milestone and is not authorized by Phase C. Each subphase requires
separate approval before implementation, and `TODO.md` records the stable
identifiers and status. The reproduction remains test-only evidence that the
recovered workbook model is reproduced at its recorded optimum; it is not a
production ERN methodology and does not replace the A2/A3/A10 canonical
feasibility acceptance surface.

---

## Part 52 Phase D1 Workbook-Independent Coverage

**Decision:** Phase D1 was authorized for coverage that can be
implemented and validated from the committed Part 52 specification and
fixtures. The authorized workbook-independent scope is: a deterministic
121 x 41 WR/Borrow grid over the documented domain with exact workbook formula
identities and supported response invariants; `AB40` zero/negative-portfolio
LTV fallback and boundary tests; invalid, missing, and synthetic evaluator
cases; generalized initial-row triggers under the documented `B23`/`B24`
formulas on the active `B25=3` path; and optimizer regressions justified by the
existing evaluator and fixtures. Global LTV monotonicity and global optimality
are not asserted.

**Why:** The committed fixtures support these checks without additional
workbook evidence, while the active `B25=3` reproduction and C2 search behavior
must remain unchanged. This coverage improves regression protection without
expanding scenarios, exposing an API, integrating into production, or changing
canonical anchors or acceptance criteria.

**Initial workbook-dependent limits:** `M35`/`M36` recovery and `M36=1`;
non-active `B25` draw/repay mappings and OFFSET-selected columns; nominal
drawdown/repayment formulas and outputs; alternate solvency formulas and
outputs; initial-row semantics depending on those branches; and fixture
regeneration or extraction validation requiring the original workbook. These
required the original workbook or an authoritative equivalent and were
subsequently resolved by the authorized extension recorded in the following
section. D1 was subsequently completed and committed at `ef84f03`. Phase D2
remained separate and unauthorized at the time of this decision; D2.1 was
subsequently authorized as a separate scope.

**Consequence:** D1 workbook-independent tests and documentation are test-only
and preserve the active trajectory and recorded optimum. `TODO.md` records the
implemented requirements and current phase status.

---

## Part 52 Phase D1 Workbook-Dependent Coverage

**Decision:** Following explicit authorization and verification of the original
workbook with SHA-256
`e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38`, D1 was
extended to the recovered workbook-dependent branches and extraction evidence.
The approved extension adds:

- Recovered `M34`/`M35`/`M36` model semantics, including the cached `M35`
  monthly real-rate value and `M36=1` debt-rate branch.
- Recovered `B25` values `1` through `4`, OFFSET-selected draw/repay columns,
  nominal SPX input from `Return Data` column `D` and nominal drawdown/repayment
  formulas, SPX-TR and real branches, portfolio draw/repay behavior, and
  alternate solvency/on-track formulas including terminal-row handling.
- Generalized initial-row triggers and recovered branch initial-row semantics.
- Regenerated committed specification and trajectory fixtures, an input fixture
  with the appended `spx` column, and updated provenance metadata, with
  extraction validation against the workbook.
- Formula-evaluator and optimizer integration tests covering the recovered
  branches while preserving the active `B25=3` trajectory, recorded optimum, C2
  search behavior, and bounded grid evidence.

**Why:** The verified workbook supplies the authoritative formulas and cached
values for the branches that the committed fixtures could not recover alone.
The extension closes the recovered formula-coverage gap without changing
canonical values, production behavior, or the independent test-only status of
the reproduction.

**Excluded:** D2 global-optimality and scan-resolution work remained separate and
unauthorized by this decision; no production, public API, canonical anchor,
acceptance-criterion, additional-cohort, or additional-scenario changes are
authorized; no global optimality or exact Excel replay claim is made.

**Validation:** Focused Part 52 formula/optimizer/reproduction tests pass
(`106 passed, 2 skipped`; extractor tests skip without `ERN_TIMING_WORKBOOK`);
focused extractor tests with the read-only workbook pass (`2 passed`); the full
default suite passes (`3093 passed, 132 skipped`); contract tests pass
(`22 passed`); `ruff check .`, `mypy --strict .`, and `git diff --check` pass.
E2E tests remain skipped and the authoritative workbook was read-only.

**Status:** D1 was subsequently completed and committed at `ef84f03`. D2.1 was
subsequently completed and committed at `45e870d`. D2.2 was subsequently
authorized, implemented, independently reviewed, and committed at `c79b60d`.
D2.3 was subsequently authorized, implemented, independently reviewed, and
committed at `5d21855`. D2.4 documentation and phase-closure work is complete
pending independent review and acceptance; commit is not authorized.

---

## Part 52 Phase D2 Certified Optimization

**Decision:** Phase D2 is a separate, test-only certified optimization layer for
the recovered active `B25=3` workbook model. It does not alter production
Part 52 execution, the workbook-reproduction scan-and-refine optimizer,
canonical fixtures, published anchors, classifications, or acceptance criteria.
The certified objective is to maximize withdrawal rate (`Calc!B11`,
corresponding to the active workbook's monthly-consumption objective
`Calc!B12`) over decision variables withdrawal rate and Borrow% (`Calc!B21`).
Feasibility requires the recovered workbook limits: `min_net_worth >= limit`
(`S32 >= 1000` for the active specification), `terminal_net_worth >= limit`
(`S33 >= 250000`), `max_ltv <= limit` (`B29 <= 0.50`), and `borrow_pct <= limit`
(`B21 <= 1`). The domain `WR in [0, 0.06]` and `Borrow% in [0, 1]` is an explicit
implementation assumption, not a workbook constraint.

D2.1 supplies outward-rounded Decimal interval arithmetic, rigorous
monthly-rate and exact-real twelfth-root enclosures, and an interval evaluator
for the active `B25=3` model with conservative hulls across uncertain draw,
repayment, and solvency branches. Non-active `B25=1`, `B25=2`, and `B25=4`
branches are rejected rather than approximated. Maximum LTV remains unresolved
when a denominator interval contains zero and debt is nonzero. D2.2 supplies a
deterministic branch-and-bound search: scalar-verified incumbent candidates
come from a default 9 x 9 initial grid or caller-supplied points; boxes are
processed best-first by withdrawal-rate upper bound; strict interval
comparisons prune infeasible boxes only when a constraint fails for every point
in the box, with equality retained; non-improving pruning requires a box's WR
upper bound to be no greater than a verified incumbent; and uncertain,
unresolved, or failed boxes remain in the global upper-bound accounting. The
global lower bound is the highest scalar-verified feasible WR, the global upper
bound is the maximum WR upper bound over all unresolved boxes and the incumbent,
and the gap is `upper - lower`. D2.3 adds deterministic adversarial and
regression validation and two manual research-validation runs.

**Why:** The earlier scan-and-refine optimizer samples finite WR/Borrow grids
and refines only locally observed transitions. Fixed-WR growth feasibility is
not monotonic in Borrow% (for example at WR `0.0463`, Borrow% `0.975`/`0.98`
are feasible while `0.99`/`1.0` are infeasible), and narrow or disconnected
regions can be missed. Sound interval enclosures plus branch-and-bound provide
a bounded certificate when a finite scan cannot exclude open regions. Retaining
uncertain and failed boxes prevents interval uncertainty from becoming a false
infeasibility proof. Deterministic node, interval-evaluation, and
scalar-evaluation budgets, with no wall-clock timeout, make results
reproducible. Keeping the layer test-only preserves the distinction between
workbook reproduction, research validation, and production Part 52
functionality.

**Status semantics and assumptions:** `CERTIFIED_GAP` means a verified
incumbent exists and `global_upper_bound - incumbent.withdrawal_rate <=
tolerance`; it is certified epsilon-optimality only for the configured domain,
active `B25=3` model, and tolerance, conditional on the D2.1 outward-rounded
interval guarantee and valid scalar verification. `UNRESOLVED` retains sound
bounds for a verified incumbent but does not certify the requested tolerance.
`CERTIFIED_UPPER_ONLY` reports a sound upper bound without a feasible incumbent
or lower/gap claim. `UNSUPPORTED` reports validation failure or an unsupported
branch and supplies no certificate or infeasibility proof. The initial scalar
grid and box probes are heuristic incumbent discovery; certificate soundness
comes from interval enclosures and complete upper-bound accounting, not grid
completeness. The certificate relies on the supported interval-evaluator input
domain, including the documented `M36=1` exact-root limitation for extreme
`M34` values.

**Non-goals:** D2 does not prove general global optimality beyond the reported
certificate and tolerance, does not certify behavior outside the active
`B25=3` model or configured domain, does not replay Excel Solver/GRG
iterations, does not extend the production ERN API or integrate optimization
into production Part 52 execution, does not change canonical values or the
acceptance matrix, and does not add cohorts, scenarios, or a follow-on phase.
These remain accepted limitations rather than implied guarantees.

**Consequence:** Consumers must read statuses literally and must not present
`UNRESOLVED` or `CERTIFIED_UPPER_ONLY` as certified optimality or
`UNSUPPORTED` as infeasibility. D2 evidence remains test-only research support.
D2.1 was committed at `45e870d`, D2.2 at `c79b60d`, and D2.3 at `5d21855`; D2.4
documentation closure is complete pending independent review and acceptance,
with commit not authorized. The D2.3 full default suite result (`3200 passed,
134 skipped`) is implementation-reported; independent review verified focused
tests and manual research functions directly without setting `RUN_ERN_E2E=1`,
as recorded in `TODO.md`.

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
