# Domain Model

This document describes the domain concepts of the FIRE Backtesting Framework,
their relationships, and the invariants that must be preserved. For
architectural structure, see [ARCHITECTURE.md](../ARCHITECTURE.md). For
design rationale, see [DESIGN.md](./DESIGN.md).

---

## Two Domains

The system contains two conceptually distinct domains:

* **Engine** — executes simulations using generic financial concepts
  (Portfolio, Allocation, Withdrawal, Dataset, Simulation). It never knows
  about specific studies or experiments.
* **Research** — defines scientific studies describing which simulations
  must be executed. It never implements simulation logic, and expresses a study
  as configuration of Engine capabilities.

This separation ensures the engine is reusable for any retirement research.

---

## Core Concepts

### Study Configuration (`StudyConfiguration`)

A complete study specification: metadata, allocation and withdrawal policy
axes, horizon axes, optional cohort bounds and final-value targets, and the
sections for debt, loans, and other kinds of study. `StudyConfiguration` is the
normalized mapping interpretation layer and is immutable once constructed. It
contains no results, portfolio state, or statistics.

`StudyConfiguration.from_mapping` refuses unknown keys in every section, and
construction refuses settings that the chosen parameterization mode or
withdrawal policy would ignore. The error names the setting and why it is
refused; for example, debt list axes are refused with
`allocation_policy.configurations` or `experiments`, Part 49 refuses Part 52
settings, Part 52 refuses `loan_draw_rate`, and fixed-real or constant policies
refuse debt and FFR settings.

Planning materializes the configuration into a `ResearchPlan` of
`PlannedSimulationUnit` values. Execution consumes a pipeline
`ExperimentDefinition`, which carries an ordered tuple of simulation contexts
and does not itself own results.

### Cohort

A historical start date within a study. Each cohort represents a different
starting point in the dataset, enabling analysis across market conditions.

### Planned Simulation Unit (`PlannedSimulationUnit`)

One materialized simulation request within a `ResearchPlan`: a cohort, scalar
parameter configuration, concrete allocation and withdrawal policies, an
initial portfolio, a cohort-sliced dataset, and a horizon. Optional fields carry
evaluation targets, cash-flow schedules, and Part 49 debt parameters. Units are
independent — the order in which they execute never affects results.

### Portfolio

An immutable snapshot of asset ownership at a point in time. A `Portfolio`
contains a sequence of `AssetHolding` values; each holding pairs an `AssetClass`
with a `units` quantity.

**Valuation:**
At a given `MarketSnapshot`, each holding's value is
`units × MarketSnapshot.index_levels[asset_class]`. Total portfolio value is the
sum of those values over all holdings. `index_levels` provide the per-unit index
level for each asset; the `Portfolio` itself stores no monetary values.

**Invariants:**
1. Holding units are non-negative.
2. Total wealth equals the sum of `units × index_level` over all holdings at the
   valuation snapshot.
3. Derived allocation weights sum to exactly 100% within the domain's `Decimal`
   arithmetic.
4. Portfolio operations do not create or destroy wealth.

`Portfolio` and `AssetHolding` are frozen dataclasses and are never mutated.
Production execution in the Numba kernels computes updated holdings for
withdrawals, rebalances, and market evolution; the domain layer performs no
portfolio operations.

### AssetClass

An abstract category of financial asset, such as an equity or government-bond
index. Identifies a time series within a Dataset. Never stores money or
portfolio state and contains no simulation logic.

### Dataset and MarketSnapshot

A **Dataset** is a collection of historical time series (one per AssetClass),
loaded and validated before simulation begins. Every snapshot must contain
exactly the same set of AssetClass index levels; adding or omitting an asset
class in any snapshot is rejected. Consistently empty asset sets are
structurally valid at the domain-model level. Completely immutable and shared
by all simulations. `Dataset.frequency` is always `"monthly"`; any other value
is rejected at construction. Monthly is a semantic frequency contract, not a
guarantee that consecutive snapshot dates are exactly one calendar month apart.

A **MarketSnapshot** is an immutable point-in-time market state for a single
month: date, per-AssetClass index levels used to value holdings, inflation
rate/assumption, cumulative CPI level, running all-time-high, underwater
status, and optional CAPE. Never contains portfolio information. In the canonical
dataset, the all-time high starts with the first snapshot, and a month of the
projection has no CAPE.

---

## Policies

### What Policies Do

Allocation and withdrawal policies are immutable configuration objects consumed
by the production executors. Active policy classes validate their parameters at
construction and expose them as attributes. The executors record
each month's amounts in a `WithdrawalDecision`.

### What Policies Must Not Do

* Hold mutable simulation state
* Perform I/O, such as reading or writing a database
* Perform portfolio operations
* Depend on execution or infrastructure

### Policy Contract

The domain base classes `Policy`, `AllocationPolicy`, and `WithdrawalPolicy`
are parameter carriers and validation boundaries. Production execution reads
policy parameters and computes decisions.

Given the same dataset, configuration, and policy parameters, production
execution is deterministic. This is the determinism contract.

### AllocationPolicy

Defines the target allocation (which percentage of wealth should be in each
asset class).

Current implementations are `ConstantAllocationPolicy`,
`GlidepathAllocationPolicy`, and `BuyAndHoldAllocationPolicy`. The
`AllocationPolicyType` enum exposes `CONSTANT`, `GLIDEPATH`, and
`BUY_AND_HOLD`.

A passive glidepath advances every month. An active one advances only when the nominal
equity index closes below its highest value since the start of the cohort
([evidence](ERN_METHODOLOGY.md#active-glidepath-ath)).

### WithdrawalPolicy

Defines the withdrawal amount (nominal and real). Production execution
represents the resolved amount as a `WithdrawalDecision`.

Current implementations are `FixedRealWithdrawalPolicy`,
`ConstantWithdrawalPolicy`, `Part49WithdrawalPolicy`,
`Part52WithdrawalPolicy`, and `EscalatingWithdrawalPolicy`, with the types
`FIXED_REAL`, `CONSTANT`, `PART49`, `PART52`, and `ESCALATING` in the
`WithdrawalPolicyType` enum. A study cannot declare `EscalatingWithdrawalPolicy`:
only the deterministic engine of Part 20 runs it.

A study declares how often it withdraws in `withdrawal_policy.frequency`: `monthly`, the default, or
`annual`. The executors run annual withdrawals only with `FixedRealWithdrawalPolicy`, for a
`ConstantAllocationPolicy`, a `GlidepathAllocationPolicy`, or a `BuyAndHoldAllocationPolicy`. Any other annual
study is refused with `UnsupportedConfigurationError`. An annual study with a fixed real rate takes the spending
of 12 months at once, at the start of each year
([timing](../ARCHITECTURE.md#122-withdrawal-timing-semantics)). That money counts as spent: it earns nothing
and is not wealth.

### Leverage and Withdrawal Parameter Validation

Financial parameters are validated as finite `Decimal` values at the earliest
public boundary, including the study mapping, policy construction, study
configuration, planning, execution context, deterministic trajectories, and
Part 52 evaluation.

* `withdrawal_rate`, `loan_draw_rate`, `interest_rate`, `expense_ratio`, and
  `debt_interest_rate` are non-negative with no upper bound. Zero is valid, and
  withdrawal rates above `1` remain valid.
* `borrow_pct` and `drawdown_threshold` are inclusive `[0, 1]`.
* In Part 52, `debt.repays: false` keeps the loan when the index is back at its peak. The
  on-track rule (`debt.on_track`) replaces the threshold, and always repays.
* In Part 52, `debt.interest_rate_is_real` needs a fixed rate: with a rate schedule, the run
  fails.
* `ltv_limit` is inclusive `[0, 1]`. Without a value it is `1`: the loan may equal the
  portfolio but not exceed it. See
  [D023](DECISIONS.md#maximum-ltv-and-debt-failure).
* `interest_rate_schedule` entries and `variable_rate.spread` values are finite and greater than
  `-1` (`-100%`); a lower value can make a debt negative. If a monthly rate becomes negative, it
  is applied as it is and the debt goes down.
* `debt_interest_rate_values` and `drawdown_threshold_values` apply the same bounds to every
  entry as their scalar forms.

Optional parameters remain `None` where the API permits omission. Invalid
values raise field-scoped errors; array entries include their index.

### Loans to Invest

A study borrows money to invest with a top-level list, `loans`, of at most 10:

```yaml
loans:
  - amount: 0.3
    interest_rate: 0.03
    repayment: instalments
    term_years: 30
    ltv_enforcement: false
    ltv_is_failure: false
  - amount: 0.2
    variable_rate: {reference: federal_funds, spread: 0.015}
    repayment: at_end
    ltv_enforcement: true
    ltv_is_failure: true
    ltv_limit: 0.35
```

| Field | Meaning |
|---|---|
| `amount` | Fraction of the own money, above 0 |
| `interest_rate` | Fixed annual rate. Nominal, unless `interest_rate_is_real` is `true` |
| `variable_rate` | Instead of `interest_rate`: the `reference` rate, `federal_funds`, plus a `spread` greater than `-1` (-100%). Always nominal |
| `review_months` | Every how many months the rate and the instalment are reviewed, up to the whole term. Only with `variable_rate` and `instalments`, and required there |
| `repayment` | `at_end`: the interest is added to the debt. `instalments`: the portfolio pays a constant amount each month, nominal unless the rate is real |
| `term_years` | From 1 to 100. Only with `instalments`, and required there |
| `ltv_enforcement` | Required. If passing the maximum LTV forces a sale |
| `ltv_is_failure` | Required. If passing it counts as a failure |
| `ltv_limit` | The maximum LTV, above 0 and up to 1. Required if one of the two settings is `true`; refused if not |

The weights are fractions of the own money and must add up to 1 plus the loans, here 1.5. With `equity_allocation`,
the rest is bonds. In these studies `final_wealth` is the net worth: the portfolio minus all debts.

The loan for spending of Parts 49 and 52 has the same two settings, `debt.ltv_enforcement` and
`debt.ltv_is_failure`, both `true` by default, and the same `variable_rate`, in `debt.variable_rate`. There it also
accepts `inflation_adjustment`, an annual inflation to subtract, for data without a price level. For what each
combination of the LTV settings does, see [D023](DECISIONS.md#maximum-ltv-and-debt-failure); for the rules of the loans
to invest, and the studies that can have them, see [D051](DECISIONS.md#d051-loans-to-invest); for the variable rates and
the limits of their data, see [D052](DECISIONS.md#d052-loans-with-a-variable-rate).

---

## Rate Series

A `RateSeries` is a tuple of annual rates greater than `-1`, one for each month,
validated when it is built. A `ReferenceRateSeries` also refuses negative rates.
Thousands of simulations share one series, so the type saves validating it again
([`rate_series.py`](../src/fbf/core/domain/model/rate_series.py)).

---

## Simulation Results

The domain layer defines immutable value objects, policy parameters, and
validation. It defines no mutable simulation state and no simulation result.
Those belong to the execution pipeline: the contracts are in
[`simulation.py`](../src/fbf/core/execution/pipeline/simulation.py) and
[`simulation_context.py`](../src/fbf/core/execution/pipeline/simulation_context.py).

### SimulationTimeline

A chronological, ordered collection of MonthlyResult objects — one per
simulated month. No duplicates, no gaps.

### MonthlyResult

A complete immutable snapshot of a simulation at the end of a period:
time, market state, portfolio state, allocation and withdrawal decisions,
drawdown, and optional debt or net-cash-flow data.
It contains the information needed to reconstruct the simulation at that point.

### SimulationResult

The final immutable result of one simulation, containing a
`SimulationTimeline` and `SimulationStatistics`. An `ExperimentRun` aggregates
results for an `ExperimentDefinition`.

### SimulationStatistics

Final wealth, maximum drawdown, success and failure state, failure month,
simulated months, and execution time. `SimulationStatistics` is frozen and
assembled from the completed simulation; policies never touch it.

Maximum drawdown is optional. `None` means the metric is unavailable for that
simulation; `0.0` means it was measured and the portfolio never declined below
its running peak. `MonthlyResult.drawdown` follows the same distinction. The
first monthly observation is always unavailable because a drawdown requires a
prior peak. Empty or single-observation paths, invalid initial values, and
non-finite intermediate values also produce `None`. Availability is independent
of success and failure state. Storage, aggregation, and presentation must
preserve this distinction rather than substituting zero.

---

## Numerical Precision

All monetary values use `decimal.Decimal`. Never float. There is no
rounding policy: the few places that round, such as a published table, do it for themselves. All comparisons between monetary
values use Decimal. Derived statistical metrics may use other numeric
representations where explicitly appropriate.

---

## Reproducibility

Given the same code, Dataset, configuration, and execution definition, results
must be identical. Execution order of simulations never affects results.
