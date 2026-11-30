# TODO

Unresolved technical work. Each item records its source, the expected
behaviour, and the evidence needed to close it. Completed work is removed.

## Persistence

### `_retry_on_lock` contains unreachable duplicate code

- Source: `src/fbf/core/persistence/studies/sqlite/sqlite_repository.py`
  (`_retry_on_lock` and its write-operation call sites).
- Expected: keep the actively used helper wired into write operations with its
  bounded retry policy, and remove the unreachable duplicate
  `raise last_error`.
- Close when: the unreachable branch is gone and the bounded retry behavior is
  covered by a lock-contention test.

## Domain and model invariants

### Frozen models expose mutable internals and aliases

- Source: `src/fbf/core/domain/model/allocation.py` (`Allocation`,
  `AllocationTarget` store `dict`), `src/fbf/core/domain/model/portfolio.py`
  (`Portfolio` stores the caller's sequence), and
  `src/fbf/core/domain/policies/concrete.py`
  (`BuyAndHoldAllocationPolicy` caches and returns one mutable target).
- Expected: value objects are actually immutable or clearly documented as
  mutable; construction takes defensive copies; policies do not leak shared
  mutable state.
- Close when: tests prove source-list mutation cannot change a portfolio,
  allocation dictionaries cannot be mutated after construction, and repeated
  `BuyAndHoldAllocationPolicy.decide` calls are isolation-safe.

### `Money` does not reject infinity

- Source: `src/fbf/core/domain/model/money.py`.
- Expected: define whether monetary amounts are finite-only. If finite-only,
  reject positive/negative infinity at construction and prevent arithmetic
  from silently propagating it.
- Close when: construction and arithmetic tests cover `Decimal("Infinity")`
  and the chosen invariant is enforced consistently.

### `materialize_research_plan` ignores its `initial_portfolio` argument

- Source: `src/fbf/core/study/plan.py` (`materialize_research_plan`).
- Expected: use the supplied initial portfolio or change the API and
  documentation so the parameter is not misleading. The current docstring
  says the portfolio is shared by every unit, but the code rebuilds a
  per-cohort portfolio.
- Close when: a non-default initial portfolio is preserved through planning, or
  the parameter is removed/rejected with an explicit contract and updated
  documentation.

### Leverage parameter validation is incomplete

- Source: `src/fbf/core/study/builder.py` (debt configuration validation) and
  `src/fbf/core/domain/policies/part52_withdrawal.py`
  (`Part52WithdrawalPolicy` direct construction).
- Expected: document and enforce valid ranges for `ltv_limit`,
  `loan_draw_rate`, `drawdown_threshold`, `withdrawal_rate`, `interest_rate`,
  `expense_ratio`, and `borrow_pct` at the earliest public boundary. Reject
  non-finite, negative, and otherwise degenerate values consistently.
- Close when: parameterized invalid-value tests cover both YAML construction
  and direct policy construction, and each accepted range matches the
  documented contract.

## Datasets and documentation

### Dataset loading relies on assertions and unchecked row order

- Source: `src/fbf/core/datasets/ern.py` (`_load_csv`,
  `_default_historical_cutoff`, historical snapshot construction).
- Expected: malformed headers raise explicit exceptions rather than
  `AssertionError`; duplicate or out-of-order dates are rejected or sorted
  deliberately; the historical cutoff does not trust the last input row;
  historical `inflation` semantics are documented and consistent with
  `inflation_cumulative`; the private `_HISTORICAL_END` is not a test-only
  coupling point.
- Close when: tests cover malformed headers, unsorted/duplicate rows, cutoff
  selection, and historical inflation semantics with `python -O` in mind.

### README Quick Start imports a non-exported `Currency` symbol

- Source: `README.md` line 29 imports `Currency` from
  `fbf.core.domain.model`; `src/fbf/core/domain/model/__init__.py` does not
  export or import `Currency`.
- Expected: the Quick Start import succeeds. `Currency` is currently exported
  from `fbf.core.domain`, and is defined in
  `src/fbf/core/domain/model/money.py`.
- Close when: the README import is corrected or `Currency` is deliberately
  re-exported from `fbf.core.domain.model`, and the documented snippet is
  executable.

### Documentation drift in dataset and return-conversion APIs

- Source: `src/fbf/core/domain/model/dataset.py` (`Dataset.slice` docstring),
  `src/fbf/core/domain/model/return_sequence.py`
  (`expand_annual_to_monthly` docstring), and Part 20 references across
  `docs/`.
- Expected: documentation matches actual snapshot counts, generic input
  lengths, module paths, and link targets. Examples remain executable.
- Close when: doc examples or doctests pass and the Part 20 references resolve
  to current modules/documents.

### CAPE regime boundary checks execute at import time

- Source: `src/fbf/core/domain/policies/cape_regime.py`.
- Expected: production imports do not rely on `assert` side effects for
  correctness; boundary invariants live in tests or explicit validation.
- Close when: import-time assertions are removed and equivalent boundary tests
  run under the normal test suite (including optimized Python mode).

## Optimization and research

### `Part52Evaluator` reports success for an empty result set

- Source: `src/fbf/core/optimization/part52_evaluator.py`
  (`successful == total`).
- Expected: an evaluation with zero simulated units returns an explicit
  failure or insufficient-data outcome, never `success=True`.
- Close when: an empty-execution regression test asserts the chosen outcome.

### `optimize_study_swr` forwards untyped keyword arguments

- Source: `src/fbf/core/optimization/__init__.py` (`optimize_study_swr`).
- Expected: expose the supported optimizer options explicitly or validate the
  pass-through surface so invalid/unknown arguments fail at the public
  boundary with a documented error.
- Close when: tests cover supported options and unknown-keyword rejection.
