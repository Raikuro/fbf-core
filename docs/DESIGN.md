# Design Rationale

This document explains *why* the FBF architecture is shaped the way it does.
For what the architecture *is*, see [ARCHITECTURE.md](../ARCHITECTURE.md).

---

## Priority Hierarchy

All design decisions are evaluated against this ordering:

1. **Correctness** — mathematical precision over convenience.
2. **Reproducibility** — identical inputs produce identical outputs, always.
3. **Traceability** — audit trails for all decisions.
4. **Extensibility** — clean seams for new policies and strategies.
5. **Performance** — never at the cost of the above.

Performance is explicitly last. Optimisations are opt-in, empirically
validated, and never alter default behaviour.

---

## Numba Engine and Independent Oracles

Production simulation runs on the float64 Numba engine. Correctness is pinned
by independent `Decimal` and hand-calculated oracles, including the 180-cell
ERN acceptance matrix, rather than by maintaining a second production engine.

This design exists because:

* SWR research requires exact expected values. The oracles are expressed as
  `Decimal`, and any discrepancy is a defect rather than a tolerance issue.
* A single production engine eliminates divergent recurrence implementations,
  fee/timing differences, and permanent fallback ambiguity.
* Independent oracles make conformance verifiable without routing production
  execution through the Numba implementation itself.

The Numba engine is the sole production path. Unsupported workloads fail
explicitly; they never fall back to a legacy or `Decimal` engine.

---

## Multi-Horizon Execution

Multi-horizon study grids have prefix-consistent datasets: shorter horizons
are prefix subsets of the longest horizon. Execution runs only the
longest-horizon context per family, then derives shorter horizons by
truncation.

**Why it exists:** It reduces month-work by about 3× (historical measurement:
e.g. 169M → 56M months) without any correctness sacrifice. Derived results
reuse identical `MonthlySimulationResult` objects and aggregation semantics.

**Why slice-based dispatch is mandatory:** Whole-plan materialization would
hold ~0.37 MiB per unit (historical measurement), extrapolating to ~110 GiB
for a full grid. Sliced dispatch bounds peak memory. Slices are cohort-aligned
(cohorts never split) to preserve horizon families. Result merging is
order-preserving, making sliced execution equivalent to whole-plan.

---

## Plan Execution Orchestration

`execute_plan()` is the per-slice execution primitive: it takes a resolved
`SimulationExecutor`, translates units through `ResearchExecutor`, and
optionally strips per-month timelines for summary-only callers. It is not an
execution-mode selector.

`iter_execute_study_plan()` is the public slice-based streaming orchestration
path. It slices the plan into cohort-aligned chunks and calls `execute_plan()`
once per slice. Slices preserve horizon families and result order, so sliced
execution is equivalent to whole-plan execution.

---

## Repository Separation

The core/CLI split exists because:

* The simulation engine is independently reusable — it has no inherent
  coupling to terminal UI, argument parsing, or YAML file formats.
* Zero third-party runtime dependencies for Core means it can be embedded
  in any Python environment without conflict.
* Independent release control: CLI can release without requiring Core
  changes, and Core can be consumed by alternative front-ends.
* The dependency direction is strictly one-way: external consumers depend on
  Core; Core never knows about any consumer.

---

## Domain Purity

The domain layer (`fbf.core.domain`) must never import from execution,
study, optimization, persistence, or CLI.

**Why:** The domain contains the value objects and policy interfaces that
define the problem space. If domain objects depended on execution or
infrastructure, they could not be reasoned about independently, tested in
isolation, or reused in alternative execution contexts.

Domain objects are constructed from primitive data. They never acquire
datasets, never access the filesystem, and never perform I/O.

---

## Immutability

Core domain models are immutable; [`DOMAIN.md`](./DOMAIN.md) defines which
models are frozen and how services produce new instances. Mutable state belongs
to the execution layer (for example
`execution.pipeline.simulation.SimulationState`), not to domain value objects.

**Why:** Immutability makes state transitions explicit and auditable. It
prevents hidden mutation, enables safe sharing across execution paths (the same
`Dataset` and `MarketSnapshot` objects can be referenced by thousands of
simulations without duplication), and makes the simulation deterministic by
construction. Hidden mutation would make results depend on execution order,
which is unacceptable for reproducible research.

The separation between **Configuration** (immutable: Dataset, AllocationPolicy,
WithdrawalPolicy, Horizon, Target) and **State** (mutable execution data such
as period counters, cash and debt balances, and accumulated results) is
absolute. They must never be mixed. `ExperimentDefinition` is completely
immutable and never contains results. `SimulationResult` is constructed exactly
once at simulation end and never modified.

---

## Two-Domain Split

The system is split into two conceptually distinct domains:

* **Engine** — executes simulations using generic financial concepts
  (Portfolio, Allocation, Withdrawal, Dataset, Simulation). It never knows
  about specific studies or experiments.
* **Research** — defines scientific studies. It describes which simulations
  must be executed, never implements simulation logic, and expresses everything
  through configuration using only Engine capabilities.

See [`docs/DOMAIN.md`](./DOMAIN.md) for model definitions and lifecycle contracts.

---

## Error Isolation

A failure in one simulation must never cause the failure of other simulations
in the same experiment run. Errors are logged. Recoverable errors (invalid
dataset, wrong configuration, nonexistent cohort) are reported via validation
results. Non-recoverable errors terminate only the corresponding execution.

**Why:** Research grids may contain thousands of simulation units. A single
bad configuration in one unit should not destroy hours of computation in
others.

---

## Policy Abstraction

Policies are pure decision functions. They receive a `DecisionContext`
(immutable snapshot of current state) and return a `PolicyDecision`. They never
modify state, never perform I/O, and never depend on execution or
infrastructure.

Policy contract: `decide(context: DecisionContext) -> PolicyDecision`. The same
`DecisionContext` must produce an identical `PolicyDecision`.

Services apply policy decisions without side effects from policies. This keeps
strategies swappable without touching execution logic and lets each policy be
tested in isolation. See [`docs/DOMAIN.md`](./DOMAIN.md#policies).

---

## Withdrawal Timing Semantics

Withdrawal timing is part of a strategy definition because it changes the
simulated outcome. The normative timing rules, failure boundary, and Numba
encoding are specified in
[`ARCHITECTURE.md#122-withdrawal-timing-semantics`](../ARCHITECTURE.md#122-withdrawal-timing-semantics).

---

## Performance Principles

* Profile before optimising; measure benchmarks and change one thing at a time.
* Correctness is never traded for speed.
* Optimisations are opt-in and empirically validated; explicit performance
  modes never alter default financial semantics.
* Memory is bounded by slice sizing; whole-plan materialization is prohibited
  when extrapolation exceeds available RAM.

See [`ARCHITECTURE.md#12-execution-flow-and-semantics`](../ARCHITECTURE.md#12-execution-flow-and-semantics) for the
current execution and performance categories; [`docs/PROFILING.md`](./PROFILING.md)
for instrumentation.

---

## Persistence Design

SQLite is the initial persistence implementation because it is file-based,
requires no server, supports concurrent reads, and provides transactional
durability. The domain never depends on persistence implementation details, so
SQLite is swappable for PostgreSQL, DuckDB, Parquet, or CSV by implementing new
Repository adapters.

Current mechanics are documented in
[`ARCHITECTURE.md#13-persistence`](../ARCHITECTURE.md#13-persistence). The durable
rationale behind that design is below.

**Schema philosophy:** Store only results, never use persistence as a simulation
data source. Normalized tables whenever possible; Decimal values as strings;
dates ISO 8601; policy parameters as JSON.

**Schema evolution:** A version-tracking table records the schema. Older
databases are rejected and must be regenerated; no in-place migration or legacy
fallback.

**Write concurrency:** One SQLite writer at a time; WAL mode and synchronous
NORMAL give durable writes with concurrent readers.

**Incremental execution:** Persistence accepts completed slices, each committed
in one `BEGIN IMMEDIATE` transaction. Appends are contiguous and idempotent per
attempt; coverage verification runs before results become visible.
Interrupted work is recovered or failed explicitly, never by age.

**Soft deletion:** `deleted_at` columns restore by semantic equivalence of
content fields, not ID matching.

---

## API Philosophy

The facade (`fbf.core`, Tier 1) is the curated public surface. It re-exports
the types and functions external consumers need without requiring imports into
internal modules. Tier 3 modules are implementation details and may change
without notice. Stability and import tiers are defined in
[`ARCHITECTURE.md#5-public-core-api-boundary`](../ARCHITECTURE.md#5-public-core-api-boundary).

---

## Deliberately Rejected Approaches

* **Dual production engines:** Rejected. Maintaining a legacy `Decimal` engine
  and a high-throughput engine produced divergent semantics and fallback
  ambiguity. Numba is the sole production engine; independent `Decimal`
  oracles define expected results.
* **Whole-plan materialization:** Rejected due to ~110 GiB memory
  extrapolation. Slice-based dispatch is mandatory.
* **Base/fallback policy scalar duality:** Rejected in favour of a
  universal arrays-only model. The Cartesian product of three value arrays
  is the sole materialization path.
* **`parameters` section in study config:** Rejected. The arrays-only model
  eliminates base/fallback redundancy and precedence ambiguity.
* **Grid-ness inferred from shape:** Rejected. Exactly one
  policy-resolution rule applies to all study kinds.
* **Independent whole-horizon execution:** Rejected. Multi-horizon
  derivation preserves the required semantics and makes the independent path
  redundant.

---

## Non-Goals (Deliberately Out of Scope)

The following are explicitly excluded from the framework:

* Real-time trading or live data feeds
* Multi-currency support
* Behavioral finance modelling
* Tax optimization
* Monte Carlo stochastic simulation
* Interactive UI or web dashboards
* Machine learning predictions
* High-frequency data

Keeping scope tight is a deliberate architectural decision. Each excluded
capability would fundamentally alter the architecture.
