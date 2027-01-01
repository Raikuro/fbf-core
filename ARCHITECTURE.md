# FBF Architecture — FIRE Backtesting Framework

This document describes the high-level architecture of the FIRE Backtesting
Framework (FBF): the responsibilities of each repository, the public API
boundary, the dependency direction, and the key invariants.

For design rationale and rejected alternatives, see
[docs/DESIGN.md](./docs/DESIGN.md).
For durable architectural decisions, see [docs/DECISIONS.md](./docs/DECISIONS.md).
For environment setup, regeneration, and validation workflows, see
[docs/DEVELOPMENT.md](./docs/DEVELOPMENT.md).

---

## 1. Design Priorities

Architecture choices follow the priority ordering in
[`docs/DESIGN.md`](./docs/DESIGN.md#priority-hierarchy): correctness,
reproducibility, traceability, extensibility, then performance.

## 2. Repository Overview

The code of the FBF ecosystem is four packages in three Git repositories, which are **peers**:
there is no parent repository. Core and the service are two packages of this one
([D055](./docs/DECISIONS.md#d055-only-the-service-uses-core)).

```
/workspace/
├── fbf-core/          — simulation engine and research library (this repo)
│   └── api/           — fbf-api, background study storage and execution service
├── fbf-cli/           — terminal command-line interface
└── fbf-ui/            — web interface, orchestration, and visualization
```

Only `fbf-api` depends on `fbf-core`. It reads the studies, runs them in the background, and
stores them in PostgreSQL. `fbf-cli` and `fbf-ui` are its clients over HTTP, and do not install
Core. Research data is in a fourth
repository, `fbf-data`
([D049](./docs/DECISIONS.md#d049-research-data-lives-in-its-own-repository)).

---

## 3. fbf-core — Simulation Engine

### 3.1 Responsibility

`fbf-core` is the computation and research library. It owns:

* **Domain model** — value objects (`Money`, `Portfolio`, `AssetClass`, `Dataset`,
  market snapshots, loans, rate series) with `Decimal` arithmetic.
* **Policies** — base classes for withdrawal and allocation policies, and the
  built-in policies (`FixedRealWithdrawalPolicy`, etc.).
* **Numba simulation engine** — the single production engine. One
  executor covers the debt studies: Part 52, Part 49 (rebalanced or
  buy-and-hold), and investment loans (fixed or variable rate). Another covers
  the generic fixed-real, constant-percentage, buy-and-hold, and glidepath policy
  families.
  The engine is fail-closed: an unsupported configuration raises
  `UnsupportedConfigurationError` rather than falling back to another engine.
* **Withdrawal-first recurrence** — withdrawals precede growth, the fee model
  is additive, and horizon derivation shares trajectory prefixes where the
  supported kernels define identical semantics.
* **Sequential execution** — each Core call executes sequentially in one process.
  Consumers may run multiple calls in separate processes.
* **Simulation executor** — `SimulationExecutor` is the abstract interface of the
  Numba executors. It has one operation:
  `execute(definition: ExperimentDefinition) -> ExperimentRun`.
* **Study identity** — `StudyDefinition` holds a study, turns it into canonical text and back,
  and the same text gives the same plan; the results of a study built from its files carry their provenance
  ([D001](./docs/DECISIONS.md#d001-identity-of-a-study-its-data-and-its-runs)).
* **Study planning** — cohort generation, parameter sweeps, experiment
  definitions. The plan of a call, a whole study or one batch of cohorts, is fully
  materialized before its execution. A plan that runs in slices is only divided then.
* **Withdrawal-rate search** — the highest rate of a study that ran a grid of
  rates, for all cohorts or for one
  ([D048](./docs/DECISIONS.md#d048-one-rate-for-every-cohort-is-a-study)).

### 3.2 What fbf-core must NOT contain

* Any import from any CLI package or external-consumer package.
* Argument parsing, `argparse`, `sys.argv` access, or presentation logic.
* `yaml` imports or YAML parsing at runtime. Consumers own their study-file
  formats; Core receives a mapping through `StudyConfiguration.from_mapping`.
* UI progress display, formatting utilities, or console escape sequences.
* Storage of studies or results. It belongs to the consumer; see
  [`docs/DESIGN.md`](./docs/DESIGN.md#storage-belongs-to-the-consumer).

---

## 4. External Consumers

`fbf-core` is usable on its own, by front-ends, web applications, notebooks, and
other libraries. The dependency direction is one-way: consumers import Core,
through Tier 1 or Tier 2 only, and Core never imports from a consumer.

---

## 5. Public Core API Boundary

The Core API is organised in three access tiers:

| Tier | Modules | Access |
|------|---------|--------|
| **Tier 1** | `fbf.core` (root facade) | All consumers |
| **Tier 2** | `fbf.core.domain`, `fbf.core.domain.model`, `fbf.core.domain.policies`, `fbf.core.study`, `fbf.core.execution`, `fbf.core.optimization` | Consumers with explicit need |
| **Tier 3** | `fbf.core.study.internal` and all other non-facade submodules | Core tests only |

External consumers are **forbidden** from importing Tier 3 modules. Core
tests may freely test implementation details.

### 5.1 Tier 1 Public Surface

Tier 1 (`fbf.core`) is the **curated public surface intended for external
consumers**. It re-exports the essential types and functions needed to
configure and execute simulations without reaching into internal
modules.

The exact exported symbol set is authoritative in the package (`fbf.core.__all__`)
and guarded by the `test_public_facade_symbols` contract test. This document
describes the boundary and purpose; the package remains authoritative for the
complete symbol list.

### 5.2 Code of the Articles

A consumer runs the ERN articles as studies. The package has the withdrawal policies
and debt families that the loans of Parts 49 and 52 need. The code that only checks the articles is test support, in `tests/support/ern/`,
which the tests and `tools/` use. Their independent oracles are in `tests/` and
`tools/ern/`.

---

## 6. Dependency Direction

```
fbf-cli, fbf-ui ──HTTP──► fbf-api ──► fbf-core

fbf-core ──► Python stdlib, NumPy, Numba
```

The single production engine needs NumPy and Numba. A consumer passes a study to Core as a
mapping, with the content of a study file.

### 6.1 Import Law

| Importer | May import |
|----------|-----------|
| `fbf.core.*` | Python stdlib; other `fbf.core.*` submodules (no upward domain violations); NumPy and Numba |
| External consumers | Python stdlib; `fbf.core` Tier 1 & Tier 2; consumer-owned dependencies |
| Consumer tests | Same as external consumers, plus an allow-list that the consumer documents |
| Core tests | Python stdlib; all of `fbf.core.*` including Tier 3; NumPy and Numba; test-only PyYAML from the `dev` extra |

---

## 7. Layer Isolation Rules (enforced by contract tests)

1. **Domain purity:** `fbf.core.domain` must never import `fbf.core.execution`,
   `fbf.core.study`, or `fbf.core.optimization`.
2. **Execution / optimization isolation:** `fbf.core.execution` must never
   import `fbf.core.optimization`.
3. **Consumer→Core direction:** External consumers may only import Core via
   Tier 1 or Tier 2.
4. **No legacy imports:** No `engine.*`, `research.*`, `infrastructure.*`, or
   old `cli.*` imports may appear in the package or its tests.

Contract tests in `tests/contract/` read the imports. Those of Core check rules 1, 2, and 4; those
of `fbf-api`, rule 3 in its `src/`; and those of `fbf-cli` and `fbf-ui`, that they do not import Core.

---

## 8. Repository Interaction

`fbf-core` is an independently installable Python package. It is not published, so
install it from a checkout:

```bash
pip install .    # Core with NumPy and Numba
pip install -e . # the same, editable
```

`fbf-api` is installed [from `api/`](./api/README.md#install) and declares its own dependency on `fbf-core`. It has no version constraint until the
first release. Breaking Core API changes (during 0.x development)
require a Core minor version increment.

---

## 9. Local Development

Environment setup, quality gates, regeneration, and functional validation are
documented in [docs/DEVELOPMENT.md](./docs/DEVELOPMENT.md).

---

## 10. Key Invariants

1. `fbf-core` is usable without any specific consumer installed.
2. `fbf-core` requires NumPy and Numba, and no other third-party package.
3. Monetary values use `decimal.Decimal` — no `float` for `Money` objects or
   monetary domain operations. Derived statistical metrics may use other numeric
   representations where explicitly appropriate.
4. The Numba engine is the sole production execution engine; unsupported
   workloads fail explicitly and never fall back to a second engine.
5. In every cell of the ERN acceptance matrix, the success rate, rounded to a whole percent,
   equals that of the independent oracle, without tolerance.
6. External consumers import exclusively through the public Core API (Tier 1 and Tier 2).
7. The published Git history of the FBF repositories is not rewritten.
8. **Execution determinism:** each Core call is deterministic and executes
   sequentially in one process. Consumers may run separate processes over cohort batches.
   `run_cohort_batch()` runs one batch without building the whole plan;
   `iter_execute_study_plan()` streams a plan that is already built, and
   `execute_plan()` is its per-slice primitive.
9. **Domain purity:** `fbf.core.domain` never imports from execution, study, optimization, or CLI.
10. **Policy determinism:** The same dataset, configuration, and policy parameters produce identical production decisions and results.
11. **Portfolio and allocation invariants:** see [`docs/DOMAIN.md`](./docs/DOMAIN.md#portfolio).
12. **Executor boundary:** the `SimulationExecutor` interface imports no domain model, no policy, and no study module.
13. **Trajectory identity:** A trajectory is defined by (start cohort/date, allocation parameters, withdrawal parameters, initial wealth, initial portfolio, other state-affecting simulation inputs). Evaluation-only dimensions such as `final_value_target` MUST NOT participate in trajectory identity and MUST NOT cause additional trajectory execution. See [docs/DECISIONS.md](./docs/DECISIONS.md#evaluation-dimensions-vs-simulation-dimensions).

## 11. Dataset Distribution & Ownership

Datasets are not shipped in the wheel. They are external local artifacts. The
study builder loads the canonical ERN CSV series through
`prepare_ern_dataset(Path(data_dir), ...)`, or accepts an already-loaded `Dataset`
from its caller. There is no generic JSON dataset resolver, identifier/version
lookup, or process-local dataset cache. `fbf-api` resolves
its configured dataset directory. See
[DATASETS.md](./DATASETS.md) for canonical sources, filenames, and provenance.

---

## 12. Execution Flow and Semantics

### 12.1 Data Flow

Each planned simulation consumes the materialized dataset slice and portfolio
supplied by the planning boundary; execution does not independently resolve or
reload datasets for individual simulation tasks.

Performance analysis distinguishes three independent optimization categories:

1. mathematical work;
2. execution overhead;
3. data-access/IO.

Optimization decisions must be based on measurement, not theoretical
complexity analysis, and must not assume that an improvement in one category
addresses another. See [docs/PROFILING.md](./docs/PROFILING.md) for the
profiling and timing workflow.

### 12.2 Withdrawal Timing Semantics

Every policy of a study follows one set of timing rules, with or without a loan:

1. A trajectory of `H` monthly rows has `H - 1` withdrawal and growth periods.
   The last row is only a valuation.
2. Each period withdraws before growth, and every period grows, including the
   last one: `V_{m+1} = (V_m - W_m) * g_m`.
3. A withdrawal that cannot be paid in period `m` is a failure in month
   `m + 1`.
4. Row 0 is the initial value, and each row records the value, and the loan,
   before the next withdrawal. Row `m + 1` carries the withdrawal, loan draw, and
   repayment of period `m`; row 0 has none.
5. A withdrawal that pays everything and leaves 0 is not a failure; the next
   withdrawal is, if there is one. With a loan outstanding, 0 is a failure.

`tests/unit/strategies/test_one_set_of_rules.py` runs the policies with a
fixed amount through the same cases, and `ConstantWithdrawalPolicy` through the recurrence. A new
policy of a study must be added to it.

For fixed-real withdrawals, a monthly withdrawal is
`withdrawal_base * withdrawal_rate / 12` in every period. An annual withdrawal
is `withdrawal_base * withdrawal_rate` in periods `m % 12 == 0` (including the
first period) and zero otherwise. The withdrawal base defaults to the value of
the initial portfolio; an explicit withdrawal base overrides it. A
buy-and-hold withdrawal sells both assets pro rata, while weights drift with
the asset returns. `ConstantWithdrawalPolicy` withdraws
`V_m * withdrawal_rate / 12` in every period and runs only monthly.

With loans to invest, the portfolio of row 0 is the own money plus the loans.
From the second row, each loan first adds its interest. A period then pays the
withdrawal, pays the instalments (from the second row), makes the forced sales,
checks the LTV, and applies growth. The last row is only a valuation: it has
interest and the LTV check, but no payments. All amounts are real, so the debt
of a nominal rate also falls with inflation. See
[D051](docs/DECISIONS.md#d051-loans-to-invest) and
[D052](docs/DECISIONS.md#d052-loans-with-a-variable-rate).

`execute_deterministic_trajectory()` has its own contract: every row withdraws,
including the last one, and the fee of a period is taken on the value at its
start. Only it runs `EscalatingWithdrawalPolicy`.

These rules are encoded by two Numba kernels in `numba_kernel.py`,
`_simulate_spending` and `_simulate_loans`, and pinned by hand-calculated and
independent-recurrence tests. Changing them changes results and is a semantic
change, not a refactor.

### 12.3 Public Execution API

The signatures and contracts are in the docstrings.

**Tier 1 (`fbf.core`):**

* **`execute_study_plan(plan, options)`** — runs a complete `BuiltStudy` with one
  Numba executor and returns a `ResearchExecutionResult`.
* **`ExecutionOptions`** — `profiler`, `summary_only`, `materialize_timeline` (every
  month of every simulation, limited by `max_materialized_units`; not with
  `summary_only`), `progress_callback`, and `glidepath_gf_cache`.
* **Deterministic execution** — `execute_deterministic_trajectory()`,
  `DeterministicTrajectory`, and `DeterministicResult` evaluate one trajectory with
  `Decimal` inputs and results. A dedicated Numba kernel
  (`deterministic_kernel.py`) calculates it.
* **Cohort batches** — `open_study(definition, data_dir)` loads the data of a
  `StudyDefinition` once and refuses a study that no executor supports;
  `split_cohorts()` divides its cohorts into ranges; `run_cohort_batch()` builds and
  runs one range; `combine_cohort_batches()` joins the batches, in any order, into
  the result of the whole study. `run_trajectories()` recalculates the monthly
  values of one configuration over a range of cohorts. Core knows nothing of queues
  or databases: whoever owns the run decides where each batch runs and is stored.
  See [D045](./docs/DECISIONS.md#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations).
* **State at the start** — `cohort_start_states(study)` gives, for each cohort of an
  `OpenStudy`, the CAPE and the fall of the real index from its peak in the first
  snapshot of the run, to group results by the market on the day of retirement. The
  limits of the groups belong to the consumer.
* **Memory of a run** — `estimate_memory()` and `plan_workers()`, see
  [D046](./docs/DECISIONS.md#d046-estimate-memory-from-fitted-costs).

**Tier 2 (`fbf.core.execution`):**

* **`execute_plan(plan, simulation_executor, ...)`** — runs one slice with a given
  `SimulationExecutor`. It does not select the executor.
* **`iter_execute_study_plan(plan, options, *, max_units_per_slice)`** — streams a
  built plan as cohort-aligned `ExecutionSlice(start_index, result)` values, calling
  `execute_plan()` once per slice. Cohorts are never split; release a slice before
  advancing to keep memory bounded.
* **`ProgressCallback`** (`(completed_units, total_units)`) and **`ProgressEvent`**.

Profiling is described in [`docs/PROFILING.md`](./docs/PROFILING.md).

---

## 13. Architectural Principles

The layers, API tiers, invariants, and execution semantics above are normative.
Their rationale is in [`docs/DESIGN.md`](./docs/DESIGN.md), and the domain
contracts, such as immutability and policies, in
[`docs/DOMAIN.md`](./docs/DOMAIN.md).

### Specification-Driven Development

Intended contracts are documented; code implements them and tests validate them.
A divergence between code and documented intent is a finding to resolve
explicitly, never permission to silently redefine intended behaviour.

### Deterministic Execution

Identical inputs produce identical outputs unless nondeterminism is explicitly
part of the modeled behaviour. This applies to simulation runs and all domain
computations.

### YAGNI

A new abstraction, extension point, hook, strategy, callback, or generic
interface requires justification from the current specification or an approved
milestone. Potential future use cases alone are insufficient.
