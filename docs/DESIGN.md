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

Performance is explicitly last.

---

## Numba Engine and Independent Oracles

Production simulation runs on the float64 Numba engine. Correctness is pinned
by independent `Decimal` and hand-calculated oracles, including the 180-cell
ERN acceptance matrix, rather than by maintaining a second production engine.

This design exists because:

* SWR research requires exact expected values. The oracles are expressed as
  `Decimal`; a discrepancy between production and an independent oracle is a defect.
* A single production engine eliminates divergent recurrence implementations,
  fee/timing differences, and permanent fallback ambiguity.
* Independent oracles make conformance verifiable without routing production
  execution through the Numba implementation itself.

The Numba engine is the sole production path. Unsupported workloads fail
explicitly; they never fall back to a legacy or `Decimal` engine.

---

## Multi-Horizon Execution

In the generic families a shorter horizon is a prefix of the longest one, so only
the longest is simulated. Sliced execution is equivalent to whole-plan execution
because slices never split a cohort and keep plan order. The debt families and
the measurements are in [`DECISIONS.md`](./DECISIONS.md#multi-horizon-execution).

---

## Repository Separation

The split between Core and its consumers exists because:

* The simulation engine is independently reusable — it has no inherent
  coupling to terminal UI, argument parsing, or study-file formats.
* Core's runtime dependencies are limited to NumPy and Numba for the single
  production engine; adding another needs the owner's approval.
* Independent release control: CLI can release without requiring Core
  changes, and Core can be consumed by alternative front-ends.
* The dependency direction is strictly one-way: external consumers depend on
  Core; Core never knows about any consumer.

---

## Domain Purity

The domain layer (`fbf.core.domain`) must never import from execution,
study, optimization, or CLI.

**Why:** The domain contains the value objects and policy interfaces that
define the problem space. If domain objects depended on execution or
infrastructure, they could not be reasoned about independently, tested in
isolation, or reused in alternative execution contexts.

Domain objects are constructed from primitive data. They never acquire
datasets, never access the filesystem, and never perform I/O.

---

## Immutability

Core domain models are immutable; [`DOMAIN.md`](./DOMAIN.md) defines which
models are frozen and how execution produces updated values. Mutable simulation
working state belongs to the execution layer, not to domain value objects.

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

## Errors End the Execution

An error in one simulation ends the whole call, with an exception. Core does
not return a result without some of its simulations. A wrong configuration or a missing
cohort is refused before anything runs.

**Why:** A success rate over fewer simulations than the study has would look like a correct
one. To lose little work, a caller runs the study in batches and keeps those that ended.

---

## Policy Abstraction

Policies are configuration and validation only, and the executors compute the
amounts. This keeps the calculation in the kernels and lets policy validation be
tested in isolation. A new policy also needs support in an executor. The contract is in
[`DOMAIN.md`](./DOMAIN.md#policies).

---

## Performance Principles

* Profile before optimising; measure benchmarks and change one thing at a time.
* Correctness is never traded for speed.
* Optimisations are empirically validated and never change simulation results.
* Memory is bounded by batch size. `estimate_memory()` and `plan_workers()` fit
  batches in a memory limit, and `execute_study_plan()` refuses monthly values
  for a plan above `max_materialized_units`.

See [`ARCHITECTURE.md#12-execution-flow-and-semantics`](../ARCHITECTURE.md#12-execution-flow-and-semantics) for the
current execution and performance categories; [`docs/PROFILING.md`](./PROFILING.md)
for instrumentation.

---

## Storage Belongs to the Consumer

Core returns results and stores nothing. `fbf-api` stores the runs. A caller that uses
Core as a library stores the `StudyDefinition`, which is plain text and rebuilds the same
plan ([D001](DECISIONS.md#d001-identity-of-a-study-its-data-and-its-runs)), next to its results.

**Why:** A storage layer in Core has to mirror every field of the plan and its policies,
and a field it misses is lost in silence. It also ties a pure library to one database.

---

## API Philosophy

The facade (`fbf.core`, Tier 1) is the curated public surface. It re-exports
the types and functions external consumers need without requiring imports into
internal modules. Tier 3 modules are implementation details and may change
without notice. Stability and import tiers are defined in
[`ARCHITECTURE.md#5-public-core-api-boundary`](../ARCHITECTURE.md#5-public-core-api-boundary).

---

## Deliberately Rejected Approaches

* **Dual production engines:** Rejected. A second, `Decimal` engine means
  divergent semantics and fallback ambiguity. Numba is the sole production engine; independent `Decimal`
  oracles define expected results.
* **Whole-plan materialization:** Rejected because the full grid with
  monthly values needs about 400 GB. Slice-based dispatch is mandatory.
* **Base/fallback policy scalar duality:** Rejected. Parameter arrays form a
  Cartesian product; `allocation_policy.configurations` is an alternative for
  constrained tuples, crossed with the remaining axes.
* **`parameters` section in study config:** Rejected. The arrays-only model
  eliminates base/fallback redundancy and precedence ambiguity.
* **Grid-ness inferred from shape:** Rejected. Exactly one
  policy-resolution rule applies to all study kinds.
* **Independent whole-horizon execution:** Rejected for the generic families.
  Multi-horizon derivation preserves the required semantics and makes the
  independent path redundant.

---

## Non-Goals (Deliberately Out of Scope)

The following are explicitly excluded from the framework:

* Real-time trading or live data feeds
* Multi-currency support
* Behavioral finance modelling
* Tax optimization
* Monte Carlo stochastic simulation
* Interactive UI or web dashboards in Core (`fbf-ui` is the web interface)
* Machine learning predictions
* High-frequency data

Keeping scope tight is a deliberate architectural decision. Each excluded
capability would fundamentally alter the architecture.
