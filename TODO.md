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

- Source: `src/fbf/core/domain/model/return_sequence.py`
  (`expand_annual_to_monthly` docstring) and remaining dataset/return
  documentation examples.
- Expected: documentation matches actual snapshot counts, input lengths,
  module paths, and executable examples.
- Close when: doc examples or doctests pass and the remaining dataset/return
  documentation is reconciled.

## Part 20 acceptance

### Experiment E is not an executed acceptance target

- Source: Experiment E has adapter implementation and unit/behavior coverage,
  but no end-to-end comparison against the published anchors. The audit
  classifies its eight anchors as `CAPABILITY GAP` because the harness produces
  no Experiment E observation.
- Expected: decide separately whether Experiment E should become an executed
  target of the canonical Part 20 acceptance audit. Distinguish adapter
  implementation, unit/behavior verification, and end-to-end published-anchor
  comparison.
- Close when: the decision is recorded. If integration is approved, obtain
  explicit acceptance-matrix approval, define comparison semantics for
  reproduced versus published values, add dedicated E2E coverage, and review
  the effect on the eight `CAPABILITY GAP` rows. Do not integrate without that
  approval.

## Part 20 methodology

### ATH evidence may contradict current methodology

- Source: `src/fbf/core/research/part20_aggregation.py` (`_ath_evidence`)
  states that ERNet uses a nominal S&P 500 total-return ATH while FBF uses a real
  total-return ATH. `docs/DECISIONS.md:415-418` states that both triggers use
  the real S&P 500 total-return ATH. A historical Part 20 replication
  correction note, removed with the research documents in 6c50f39, reportedly
  said the ATH is CPI-adjusted real, not nominal.
- Expected: verify the historical correction and current implementation;
  establish whether the aggregation evidence is stale or intentionally
  historical; determine whether a correction would alter methodology
  interpretation or observed classifications.
- Close when: the evidence is verified against the current implementation and
  decisions, then either corrected (updating affected test assertions in the
  same batch) or documented as intentional historical context.

## Part 20 test hardening

### Experiment E annual rebalance boundary coverage is indirect

- Source: `tests/unit/research/test_part20_experiment_e.py` verifies annual
  rebalance configuration and pins weights that indirectly show intra-year
  drift, but no test directly checks rebalance behavior immediately before and
  after annual boundaries.
- Expected: optional hardening test that directly verifies annual rebalance
  timing.
- Close when: the focused test is added, or a decision records that the pinned
  weights provide sufficient coverage.

## Part 20 dataset scope

### Synthetic sequence support is research-adapter only

- Source: `src/fbf/core/research/part20_experiment_e.py` builds prescribed
  synthetic Bear→Bull and Bull→Bear sequences via `build_prescribed_dataset`;
  no general canonical dataset or CLI configuration exposes them.
- Expected: keep the distinction between research-adapter support and general
  canonical dataset/CLI support explicit. Do not broaden the API or modify CLI
  behavior without a separate approved scope.
- Close when: general canonical dataset/CLI support is explicitly approved and
  implemented, or the limitation is accepted and documented.
