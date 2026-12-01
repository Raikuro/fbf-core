# TODO

Unresolved technical work. Each item records its source, the expected
behaviour, and the evidence needed to close it. Completed work is removed.

## Datasets and documentation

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

## Domain and study validation

### Non-finite final-value targets are accepted

- Source: `StudyExperiment.__post_init__` in
  `src/fbf/core/study/builder.py` compares `final_value_target < 0`, while
  `StudyConfiguration.final_value_target_values` is not validated.
- Expected: explicit experiments and configuration targets reject `NaN`,
  signaling `NaN`, and both infinities with `ValueError`, consistent with
  `Money` and parameter validation.
- Close when: direct construction and YAML/configuration parsing tests reject
  every non-finite value without leaking `decimal.InvalidOperation`.

### Non-finite decimals leak through portfolio and policy constructors

- Source: `AssetHolding.units`/`Portfolio` in
  `src/fbf/core/domain/model/portfolio.py`, `GlidepathAllocationPolicy` in
  `src/fbf/core/domain/policies/glidepath.py`, and
  `EscalatingWithdrawalPolicy.escalation_rate` in
  `src/fbf/core/domain/policies/escalating_withdrawal.py`.
- Expected: non-finite `Decimal` values are rejected with `ValueError` at
  construction; `NaN` must not leak `decimal.InvalidOperation`.
- Close when: constructor tests cover positive and negative infinity, `NaN`,
  and signaling `NaN` for each affected field, and every failure is
  `ValueError`.
