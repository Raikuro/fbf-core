# TODO

Unresolved technical work. Each item records its source, the expected
behaviour, and the evidence needed to close it. Items may record deferred work,
conditional maintenance obligations, decisions requiring approval, or
limitations that may only be revisited if new evidence becomes available.
Completed work is removed.

## Part 20 acceptance

### Experiment E is not an executed acceptance target

- Source: Experiment E has adapter implementation and unit/behavior coverage,
  but no end-to-end comparison against the published anchors. The audit
  classifies its 18 anchors as `CAPABILITY GAP` because the harness produces
  no Experiment E observation
  (`tests/fixtures/ern_part20_e2e_audit.yaml:87-103`,
  `tests/functional/ern/test_part20_e2e_audit.py:130-148`,
  `tests/functional/ern/test_part20_e2e_audit.py:786-789`).
- Current limitation: the canonical Part 20 audit does not execute Experiment E,
  so adapter implementation and unit/behavior verification remain distinct from
  end-to-end published-anchor comparison.
- Condition before work proceeds: decide whether Experiment E should become an
  executed target of the canonical Part 20 acceptance audit. If integration is
  approved, obtain explicit acceptance-matrix approval, define comparison
  semantics for reproduced versus published values, add dedicated E2E coverage,
  and review the effect on the 18 `CAPABILITY GAP` rows. Do not integrate
  without that approval.
- Close when: the decision is recorded. If integration is approved, close only
  after the approved comparison semantics and acceptance-matrix changes are
  implemented.

### Experiment E anchor inventory is represented but execution and comparison remain unresolved

- Source: `docs/ERN_METHODOLOGY.md:547-603` documents the 18 published
  Experiment E anchors and withdrawal-source semantics.
  `tests/fixtures/ern_part20_e2e_audit.yaml:204-225` represents six portfolio,
  four total-withdrawal, and eight withdrawal-source anchors. The four
  total-withdrawal rows are separate, and negative bond-source shares are
  preserved.
- Current limitation: the canonical audit still does not execute Experiment E or
  produce observations, so all 18 anchors remain `CAPABILITY GAP`
  (`tests/functional/ern/test_part20_e2e_audit.py:786-789`). Published evidence
  is not an accepted or reproduced result.
- Condition before work proceeds: decide whether to execute Experiment E and
  compare reproduced values against the 18 published anchors. Do not change
  classifications, acceptance status, or published values without explicit
  approval.
- Close when: the execution/comparison decision is recorded and any approved
  changes are implemented.

## Part 20 test hardening

### Optional Experiment E adapter-level annual rebalance boundary coverage

- Source: `tests/unit/research/test_part20_experiment_e.py` verifies annual
  rebalance configuration and pins Experiment E weights. The underlying
  annual-rebalance behavior already has direct generic coverage:
  `tests/unit/execution/test_deterministic_kernel.py:455-481` verifies drift
  before periods 12 and 24 and weight reset at those annual boundaries.
- Current limitation: no Experiment E-specific assertion checks weights
  immediately before and after an annual boundary. There is no remaining generic
  coverage gap; only optional adapter-level coverage is absent.
- Condition before work proceeds: decide whether an adapter-level assertion is
  desirable. Do not add a redundant generic rebalance test.
- Close when: the adapter-level test is added, or a decision records that the
  generic kernel-level boundary coverage is sufficient.

## Part 20 dataset scope

### Canonical Experiment E preset workflow requires an explicit decision

- Source: `src/fbf/core/research/part20_experiment_e.py` defines the four
  Experiment E Bear→Bull/Bull→Bear presets. This module is Tier 3 research
  functionality; the presets are not exported through the `fbf.core.research`
  public API.
- Current capability: `build_prescribed_dataset` is a public Tier 1 API that
  accepts arbitrary `ReturnSequence` instances. `ReturnSequence`,
  `annual_to_monthly`, and `expand_annual_to_monthly` are public Tier 2 APIs via
  `fbf.core.domain.model`. Synthetic sequences can therefore be supplied
  programmatically through public APIs; the research adapter is not required.
- Current limitation: no canonical CSV selector, CLI option, or
  `StudyConfiguration` mechanism selects the Experiment E presets.
- Condition before work proceeds: decide whether this absence is an accepted
  limitation or whether a separate implementation scope should be approved. Do
  not broaden the API, exports, or CLI behavior without that approval.
- Close when: a canonical dataset/CLI workflow is explicitly approved and
  implemented, or the limitation is explicitly accepted in a decision record.

## Part 19/20 research attribution

### Variant isolation and difference attribution remain deferred

- Source: `src/fbf/core/research/part20_aggregation.py:224-240` still emits
  evidence stating that variant isolation is pending or not run. Tests preserve
  this evidence contract
  (`tests/functional/ern/test_part20_e2e_audit.py:593-601`,
  `tests/functional/ern/test_part20_e2e_audit.py:810`).
- Current limitation: methodology variants were not executed to attribute
  explained or unexplained Part 19/20 differences in the T2.1 baseline. This is
  deferred research work; it does not by itself invalidate the current canonical
  audit or its recorded classifications.
- Condition before work proceeds: define and approve the Part 19/20 shared
  difference-attribution work, including which variants are in scope and how
  their results affect classification evidence.
- Close when: variant attribution is implemented and its evidence reviewed, or a
  decision records that the baseline evidence is sufficient.

## Part 52 scope

### Full Part 52 Solver replication remains deferred

- Source: `docs/DECISIONS.md:493-500`.
- Current limitation: canonical acceptance is the A2/A3/A10 published-anchor
  feasibility surface. The test-only deterministic reproduction recovers the
  recorded workbook optimum but does not prove global optimality or replay GRG's
  iteration path. Full Solver replication remains a separate deferred
  milestone.
- Condition before work proceeds: approve a separate Solver-replication
  milestone. Do not treat it as required canonical acceptance.
- Close when: the approved milestone is implemented, or a decision removes the
  deferred scope.

### Euro-area reference rates remain research-only

- Source: `docs/ERN_METHODOLOGY.md:714-715`, `DATASETS.md:196-197`.
- Current limitation: no euro dataset, loader, or Part 52 path is implemented.
  Euro-area reference rates are research-only candidates and are not canonical
  acceptance inputs.
- Condition before work proceeds: approve a separate scope covering the dataset,
  loader, provenance, and Part 52 integration before implementing anything.
- Close when: such a scope is approved and implemented, or a decision rejects
  Euro-area integration explicitly.

## Part 3 data provenance

### Historical CAPE vintage and pre-1881 values remain provenance limitations

- Source: `docs/ERN_METHODOLOGY.md:462-480`,
  `docs/ERN_METHODOLOGY.md:703`.
- Current limitation: the exact 2016 Shiller CAPE vintage cannot be identified
  from available evidence, and the workbook's pre-1881 CAPE values have no
  documented source or derivation. No practical recovery path currently exists;
  speculative reconstruction would not establish the workbook's actual source.
  The controlled experiment bounds the sensitivity of published anchors.
- Condition before work proceeds: revisit only if new source evidence becomes
  available, such as the author's exact 2016 vintage file or documented pre-1871
  earnings history.
- Close when: new evidence permits reconciliation, or a decision records that
  the limitation must remain accepted with no recovery path.

## Part 49 maintenance

### Part 49.1 analytical reproduction requires recheck after canonical data regeneration

- Source: `docs/ERN_METHODOLOGY.md:626-630`.
- Current limitation: Part 49.1 is an analytical reconstruction within the
  table's `0.01` percentage-point display precision, not canonical market-data
  validation. It must be rechecked after canonical data regeneration.
- Condition before work proceeds: perform the recheck only as part of an
  approved canonical data regeneration that changes relevant inputs. This is a
  conditional maintenance obligation, not an immediately executable task.
- Close when: the next approved canonical data regeneration includes the
  recheck, or a decision records that no relevant canonical inputs have changed.

## Dataset validation

### Dataset validates monthly frequency but not calendar spacing

- Source: `src/fbf/core/domain/model/dataset.py:16-38`,
  `DATASETS.md:36-40`.
- Current limitation: `Dataset` enforces `frequency == "monthly"`, ordered
  dates, and unique dates, but does not verify that consecutive snapshots are
  one calendar month apart. The canonical loader performs additional
  monthly-contiguity checks; generic `Dataset`, prescribed, and custom dataset
  builders do not.
- Condition before work proceeds: decide whether calendar-spacing validation
  belongs in generic `Dataset`, should remain a documented limitation, or should
  apply only to specific builders. Consider effects on custom and prescribed
  datasets.
- Close when: the decision is recorded. If validation is approved, implement it
  with focused tests in a separate batch.
