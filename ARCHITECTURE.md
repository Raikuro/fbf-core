# FBF Architecture — FIRE Backtesting Framework

This document describes the high-level architecture of the FIRE Backtesting
Framework (FBF): the responsibilities of each repository, the public API
boundary, the dependency direction, and the key invariants.

For design rationale and rejected alternatives, see
[docs/DESIGN.md](./docs/DESIGN.md).
For durable architectural decisions, see [docs/DECISIONS.md](./docs/DECISIONS.md).
For environment setup, extraction, and validation workflows, see
[docs/DEVELOPMENT.md](./docs/DEVELOPMENT.md).

---

## 1. Design Priorities

Architecture choices follow the priority ordering in
[`docs/DESIGN.md`](./docs/DESIGN.md#priority-hierarchy): correctness,
reproducibility, traceability, extensibility, then performance.

## 2. Repository Overview

The FBF ecosystem is split into four standalone Git repositories that are
**peers with no parent Git repository**:

```
/workspace/
├── fbf-core/          — simulation engine and research library (this repo)
├── fbf-cli/           — terminal command-line interface
├── fbf-ui/            — web interface, orchestration, and visualization
└── fbf-api/           — background study storage and execution service
```

`fbf-cli`, `fbf-ui`, and `fbf-api` are independent peers. All three depend
directly on `fbf-core`; none depends on another. `fbf-api` stores studies and
runs them in the background in PostgreSQL. There is **no umbrella `fbf/.git`**
and no monorepo layer.

---

## 3. fbf-core — Simulation Engine

### 3.1 Responsibility

`fbf-core` is the computation and research library. It owns:

* **Domain model** — value objects (`Money`, `Portfolio`, `Asset`, `Dataset`,
  market snapshots, decision contexts) with deterministic `Decimal` arithmetic.
* **Policy interfaces** — abstract protocols for withdrawal and allocation
  decisions; concrete built-in implementations (`FixedRealWithdrawalPolicy`,
  etc.).
* **Numba simulation engine** — the single production engine. Dedicated
  executors cover Part 52, Part 49, Part 49 buy-and-hold, and the generic
  fixed-real, constant-nominal, escalating, buy-and-hold, and glidepath policy
  families. The engine is fail-closed: an unsupported configuration raises
  `UnsupportedConfigurationError` rather than falling back to another engine.
* **Withdrawal-first recurrence** — withdrawals precede growth, the fee model
  is additive, and horizon derivation shares trajectory prefixes where the
  supported kernels define identical semantics.
* **Sequential execution** — each Core call executes sequentially in one process.
  Consumers may run multiple calls in separate processes.
* **Simulation executor** — application-layer coordinator only. No financial
  model and no statistics. One public operation:
  `execute(definition: ExperimentDefinition) -> ExperimentRun`.
* **Study identity** — `StudyDefinition` stores a study as text and rebuilds its
  plan; results carry their provenance
  ([D001](./docs/DECISIONS.md#d001-identity-of-a-study-its-data-and-its-runs)).
* **Study planning** — cohort generation, parameter sweeps, experiment
  definitions. The plan of a call, a whole study or one batch of cohorts, is fully
  materialized before its execution; no plan construction during execution.
* **SWR optimisation** — binary-search solver for maximum safe withdrawal rates.
  Domain-agnostic optimizer; architecture permits alternative solvers without
  modifying the engine.
* **Persistence** — SQLite-backed study repository (codecs, schema, context).
  Domain never knows persistence implementation; SQLite is swappable.
* **ERN oracle** — canonical Decimal truth table for regression testing.

### 3.2 What fbf-core must NOT contain

* Any import from any CLI package or external-consumer package.
* Argument parsing, `argparse`, `sys.argv` access, or presentation logic.
* `pyyaml` at runtime (YAML is an optional, lazily imported convenience; the
  caller is expected to own the YAML dependency).
* UI progress display, formatting utilities, or console escape sequences.

---

## 4. External Consumers

`fbf-core` is independently usable and may be consumed by any application
that needs FIRE simulation capabilities. External consumers include CLI
front-ends, web applications, notebooks, and other Python libraries.

The dependency direction is strictly one-way:

```
External consumers (fbf-cli, fbf-ui, fbf-api, notebooks, libraries)
       │
       ▼
   fbf-core
       ├──► Python stdlib (base package)
       └──► optional NumPy + Numba extra (production execution)
```

Core never imports from any consumer. Consumers import through Tier 1 or
Tier 2 only.

---

## 5. Public Core API Boundary

The Core API is organised in three access tiers:

| Tier | Modules | Access |
|------|---------|--------|
| **Tier 1** | `fbf.core` (root facade) | All consumers |
| **Tier 2** | `fbf.core.domain`, `fbf.core.domain.model`, `fbf.core.domain.policies`, `fbf.core.study`, `fbf.core.execution`, `fbf.core.optimization`, `fbf.core.persistence`, `fbf.core.research` | Consumers with explicit need |
| **Tier 3** | `fbf.core.study.internal` and all other non-facade submodules | Core tests only |

External consumers are **forbidden** from importing Tier 3 modules. Core
tests may freely test implementation details.

### 5.1 Tier 1 Public Surface

Tier 1 (`fbf.core`) is the **curated public surface intended for external
consumers**. It re-exports the essential types and functions needed to
configure, execute, and persist simulations without reaching into internal
modules.

The exact exported symbol set is authoritative in the package (`fbf.core.__all__`)
and guarded by the `test_public_facade_symbols` contract test. This document
describes the boundary and purpose; the package remains authoritative for the
complete symbol list.

### 5.2 Tier 2 Research Facade

`fbf.core.research` is the public entry point for supported research
workflows. Consumers import named operations and result types from this
package rather than from its implementation submodules. The symbols exported
by `fbf.core.research.__all__` are stable Tier 2 API; every submodule below it
(for example `fbf.core.research.part3_pipeline`) remains Tier 3.

---

## 6. Dependency Direction

```
fbf-cli ──depends on──► fbf-core
fbf-ui  ──depends on──► fbf-core
fbf-api ──depends on──► fbf-core

fbf-core (base)        ──► Python stdlib
fbf-core[numba] extra  ──► NumPy + Numba (production execution)
```

* `fbf-core` has **no required third-party dependencies** in its package
  metadata. The base domain, planning, persistence, and oracle APIs are
  importable using the Python 3.13 standard library.
* Production study execution requires the optional `numba` extra, which
  provides NumPy and Numba: `pip install "fbf-core[numba]"`.
* The dependency arrow is **strictly one-directional**. Core never imports
  from any consumer.

### 6.1 Import Law

| Importer | May import |
|----------|-----------|
| `fbf.core.*` | Python stdlib; other `fbf.core.*` submodules (no upward domain violations); optional NumPy/Numba in modules that require the `numba` extra |
| External consumers | Python stdlib; `fbf.core` Tier 1 & Tier 2; consumer-owned dependencies |
| Consumer tests | Same as external consumers |
| Core tests | Python stdlib; all of `fbf.core.*` including Tier 3; optional NumPy/Numba for execution tests |

---

## 7. Layer Isolation Rules (enforced by contract tests)

1. **Domain purity:** `fbf.core.domain` must never import `fbf.core.execution`,
   `fbf.core.study`, `fbf.core.optimization`, or `fbf.core.persistence`.
2. **Execution / optimization isolation:** `fbf.core.execution` must never
   import `fbf.core.optimization`.
3. **Consumer→Core direction:** External consumers may only import Core via
   Tier 1 or Tier 2.
4. **No legacy imports:** No `engine.*`, `research.*`, `infrastructure.*`, or
   old `cli.*` imports may appear in any production source file.

These rules are enforced by automated AST contract tests in each repository's
`tests/contract/` directory.

---

## 8. Repository Interaction

`fbf-core` is an independently installable Python package:

```bash
pip install fbf-core            # base package: planning, domain, persistence, oracles
pip install "fbf-core[numba]"   # adds the production execution engine
```

For local development:

```bash
pip install -e ".[numba]"
```

Consumers declare their own dependency on `fbf-core` with an appropriate
version constraint. Breaking Core API changes (during 0.x development)
require a Core minor version increment.

---

## 9. Local Development

Environment setup, quality gates, extraction, regeneration, functional
validation, and release builds are documented in
[docs/DEVELOPMENT.md](./docs/DEVELOPMENT.md).

---

## 10. Key Invariants

1. `fbf-core` is usable without any specific consumer installed.
2. `fbf-core` has no required third-party runtime dependencies. Production
   execution requires the optional `numba` extra.
3. Monetary values use `decimal.Decimal` — no `float` for `Money` objects or
   monetary domain operations. Derived statistical metrics may use other numeric
   representations where explicitly appropriate.
4. The Numba engine is the sole production execution engine; unsupported
   workloads fail explicitly and never fall back to a second engine.
5. ERN oracle acceptance matrix passes with exact `Decimal` equality (no float tolerance).
6. External consumers import exclusively through the public Core API (Tier 1 and Tier 2).
7. The published Git history of the FBF repositories is not rewritten.
8. **Execution determinism:** each Core call is deterministic and executes
   sequentially in one process. Consumers may run separate processes over cohort batches.
   `run_cohort_batch()` runs one batch without building the whole plan;
   `iter_execute_study_plan()` streams a plan that is already built, and
   `execute_plan()` is its per-slice primitive.
9. **Domain purity:** `fbf.core.domain` never imports from execution, study, optimization, persistence, or CLI.
10. **Policy determinism:** The same dataset, configuration, and policy parameters produce identical production decisions and results.
11. **Portfolio invariant:** Total wealth equals sum of asset holdings; no negative holdings; allocation sums to 100%.
12. **Executor boundary:** `SimulationExecutor` is an application-layer coordinator only — no financial model, no pipeline steps, no statistics.
13. **Trajectory identity:** A trajectory is defined by (start cohort/date, allocation parameters, withdrawal parameters, initial wealth, initial portfolio, other state-affecting simulation inputs). Evaluation-only dimensions such as `final_value_target` MUST NOT participate in trajectory identity and MUST NOT cause additional trajectory execution. See [docs/DECISIONS.md](./docs/DECISIONS.md#evaluation-dimensions-vs-simulation-dimensions).

## 11. Dataset Distribution & Ownership

Datasets are not shipped in the wheel. They are external local artifacts. The
study builder loads the canonical ERN CSV series through
`prepare_ern_dataset(Path(data_dir), ...)`, or accepts an already-loaded `Dataset`
from its caller. There is no generic JSON dataset resolver, identifier/version
lookup, or process-local dataset cache. `fbf-cli` exposes `--data-dir`;
`fbf-ui` resolves its configured dataset directory. See
[DATASETS.md](./DATASETS.md) for canonical sources, filenames, and provenance.

---

## 12. Execution Flow and Semantics

### 12.1 Data Flow

Simulation execution operates on materialized, immutable dataset data prepared
before task execution.

Each planned simulation consumes the materialized dataset slice and portfolio
supplied by the planning boundary; execution does not independently resolve or
reload datasets from persistence for individual simulation tasks.

Simulation execution does not access persistence or SQL. Persistence is a
separate concern outside the simulation execution path.

Performance analysis distinguishes three independent optimization categories:

1. mathematical work;
2. execution overhead;
3. data-access/IO.

Optimization decisions must be based on measurement, not theoretical
complexity analysis, and must not assume that an improvement in one category
addresses another. See [docs/PROFILING.md](./docs/PROFILING.md) for the
profiling and timing workflow.

### 12.2 Withdrawal Timing Semantics

A withdrawal strategy fixes both an amount schedule and a cash-flow timing.
For the escalating-withdrawal strategy:

* **Annual lump sums occur at month 0.** The first annual withdrawal is taken at
  `m = 0` using the base annual amount before any escalation; escalation then
  advances once per year at `m % 12 == 0`, using
  `(1 + escalation_rate) ** (m // 12)`.
* **Monthly withdrawals are one twelfth of the applicable annual amount**, taken
  every month, with the escalation step still advancing at annual boundaries.
* **Withdrawal precedes growth.** Each month's withdrawal is applied to the
  portfolio value before that month's market return.
* **No growth after the final withdrawal.** Market growth is applied for months
  `0 … horizon - 2`; the last scheduled withdrawal closes the trajectory.

When escalating withdrawals are combined with a glidepath allocation, the
withdrawal timing above is preserved. The glidepath target advances according to
its configured cadence (`MONTHLY`, or annually at `m // 12` boundaries) and is
rebalanced monthly before each growth period. This combined path is distinct
from the fixed-real glidepath recurrence and from the deterministic
Experiment E adapter, which retain their own contracts.

The failure boundary is intentional: a scheduled withdrawal **strictly greater**
than the available value fails at that month, whereas a withdrawal **exactly
equal** to it drains the portfolio to zero without triggering that failure
condition. These rules are encoded by the Numba kernel (`numba_kernel.py`) and
pinned by hand-calculated and independent-recurrence tests. Changing them
changes results and is a semantic change, not a refactor. See
[`docs/DESIGN.md`](./docs/DESIGN.md#withdrawal-timing-semantics) for rationale.

### 12.3 Public Execution API

The execution layer exposes the following public symbols:

**Tier 1 (`fbf.core`):**
* **`execute_study_plan(plan, options)`** — executes a complete `BuiltStudy`
  plan through a single selected Numba executor and returns a
  `ResearchExecutionResult`.
* **`ExecutionOptions`** — execution configuration with fields including
  `profiler` (default `NoOpProfiler`), `summary_only`, `materialize_timeline`
  (opt-in full per-month timeline reconstruction; mutually exclusive with
  `summary_only`), `max_materialized_units` (safety guard, default `1_000`),
  and `glidepath_gf_cache` (optional shared glidepath growth-factor cache
  across bisection searches).
* **Deterministic execution** — `execute_deterministic_trajectory()`,
  `DeterministicResult`, and `DeterministicTrajectory` provide a
  Decimal-based deterministic trajectory evaluation path independent of the
  Numba kernels.

* **Cohort batches** — `open_study(definition, data_dir)` loads the data of a
  `StudyDefinition` once; `split_cohorts()` divides its cohorts into ranges;
  `run_cohort_batch()` builds and runs one range, without the rest of the plan;
  and `combine_cohort_batches()` joins the batches, in any order, into the result
  of the whole study. `run_trajectories()` recalculates the monthly values of one
  configuration over a range of cohorts, building only that configuration, and
  returns the same outcomes as `run_cohort_batch()`. Outcomes are compact and
  carry the provenance of the whole study. Core knows nothing of queues or
  databases: whoever owns the run decides where each batch runs and is stored.
  See
  [D045](./docs/DECISIONS.md#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations).
* **Memory of a run** — `estimate_memory(study, mode)` returns the simulations of an
  open study and the peak memory of the whole run and of one batch, without building
  the plan; `plan_workers(study, mode, memory_limit_bytes=...)` returns the batch size
  and the workers that fit in a limit given by the caller. See
  [D046](./docs/DECISIONS.md#d046-estimate-memory-from-fitted-costs).

**Tier 2 (`fbf.core.execution`):**
* **`execute_plan(plan, simulation_executor, ...)`** — the per-slice execution
  primitive; takes a resolved `SimulationExecutor` and runs the plan through
  `ResearchExecutor`, optionally stripping per-month timelines when
  `summary_only` is set. Returns a `ResearchExecutionResult`. Executor
  selection is performed by `execute_study_plan`.
* **`iter_execute_study_plan(plan, options, *, max_units_per_slice)`** — the
  public slice-based streaming orchestration path. Slices the plan into
  cohort-aligned chunks and calls `execute_plan()` once per slice, yielding
  `ExecutionSlice` values. Cohorts are never split; callers should release the
  previous slice before advancing to keep memory bounded.
* **`ExecutionSlice(start_index, result)`** — one contiguous slice of a
  streamed execution; `start_index` is the global index of the first unit in
  the complete plan.
* **`ProgressCallback` / `ProgressEvent`** — `ProgressCallback` is
  `Callable[[int, int], None]` receiving `(completed_units, total_units)`;
  `ProgressEvent` is a frozen dataclass carrying `completed_units` and
  `total_units`.

See [`docs/DESIGN.md`](./docs/DESIGN.md#plan-execution-orchestration) for the
execution orchestration rationale and
[`docs/PROFILING.md`](./docs/PROFILING.md) for profiling instrumentation.

---

## 13. Persistence

The persistence layer provides SQLite-backed storage for study results. Key
properties:

* **Domain independence:** The domain never knows persistence implementation.
  SQLite is swappable for PostgreSQL, DuckDB, Parquet, or CSV by implementing
  new Repository adapters.
* **Schema ownership:** The persistence layer owns the schema. The domain
  never references table names, columns, or SQL.
* **Write serialization:** SQLite allows one writer at a time. Writes are
  serialized, and WAL mode permits concurrent readers while writes are in
  progress. The repository configures WAL mode and synchronous NORMAL.
* **Incremental execution:** An execution result has an explicit lifecycle
  (`executing`, `completed`, `failed`, `abandoned`) and an attempt token.
  Completed slices are committed with their counters in one transaction;
  appends are contiguous and idempotent per attempt. Completed-result readers
  expose only `completed` rows. Interrupted work is recovered or failed
  explicitly, never by age.
* **Soft deletion:** Entities are soft-deleted via `deleted_at` columns.
  Restoration requires semantic equivalence of content fields, not ID matching.
* **Schema evolution:** A version-tracking table records the current schema
  version. Databases created by an older schema are rejected on open; persisted
  studies must be regenerated rather than migrated in place.
* **Codec pattern:** New persisted types require encoder/decoders. Lossless
  round-trip is mandatory: every domain object persisted and retrieved must be
  field-for-field identical.
* **Decimal storage:** All Decimal values stored as strings to avoid
  floating-point precision loss.

See [docs/DESIGN.md](./docs/DESIGN.md) for persistence design rationale.

---

## 14. Architectural Principles

The normative architecture is defined by the layers, API tiers, invariants, and
execution semantics above. The rationale and rejected alternatives for these
principles are in [`docs/DESIGN.md`](./docs/DESIGN.md); domain contracts are in
[`docs/DOMAIN.md`](./docs/DOMAIN.md).

### Specification-Driven Development

Intended contracts are documented; code implements them and tests validate them.
A divergence between code and documented intent is a finding to resolve
explicitly, never permission to silently redefine intended behaviour.

### Immutability by Default

Value objects are frozen dataclasses. State transitions are explicit, and hidden
mutation is avoided. Simulation execution contracts belong to the execution
pipeline; see
[`docs/DOMAIN.md`](./docs/DOMAIN.md#simulation-execution-contracts).

### Policy Abstraction

Policies are immutable configuration and validation objects; production
executors compute and apply decisions. The policy contract and determinism
requirements are defined in
[`docs/DOMAIN.md`](./docs/DOMAIN.md#policies).

### Deterministic Execution

Identical inputs produce identical outputs unless nondeterminism is explicitly
part of the modeled behaviour. This applies to simulation runs and all domain
computations.

### YAGNI

A new abstraction, extension point, hook, strategy, callback, or generic
interface requires justification from the current specification or an approved
milestone. Potential future use cases alone are insufficient.
