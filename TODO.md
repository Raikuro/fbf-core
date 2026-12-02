# TODO

Unresolved technical work. Each item records its source, the expected
behaviour, and the evidence needed to close it. Completed work is removed.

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

### Experiment E presets are research-internal; generic prescribed sequences are public

- Source: `src/fbf/core/research/part20_experiment_e.py` defines the four
  Experiment E Bear→Bull/Bull→Bear presets. This module is Tier 3 research
  functionality; the presets are not exported through the `fbf.core.research`
  public API.
- Current capability: `build_prescribed_dataset` is a public Tier 1 API that
  accepts arbitrary `ReturnSequence` instances. `ReturnSequence`,
  `annual_to_monthly`, and `expand_annual_to_monthly` are public Tier 2 APIs via
  `fbf.core.domain.model`. Synthetic sequences can therefore be supplied
  programmatically through public APIs; the research adapter is not required.
- Missing workflow: no canonical CSV selector, CLI option, or
  `StudyConfiguration` mechanism selects the Experiment E presets.
- Expected: keep the distinction between generic programmatic
  prescribed-sequence support, research-internal Experiment E presets, and the
  absent canonical dataset/CLI workflow explicit. Do not broaden the API,
  exports, or CLI behavior without a separate approved scope.
- Close when: a canonical dataset/CLI workflow is explicitly approved and
  implemented, or the limitation is explicitly accepted in a decision record.
