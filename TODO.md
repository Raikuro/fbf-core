# TODO

Unresolved technical work. Each item records its source, the expected
behaviour, and the evidence needed to close it. Items may record deferred work,
conditional maintenance obligations, decisions requiring approval, or
limitations that may only be revisited if new evidence becomes available.
Completed work is removed.

## Part 19/20 research attribution

### Actual ERN monthly execution ordering and difference-attribution variants A/C remain unresolved

- Source: Historical audit §10 at commit `0442fd7` defines the internal
  difference-attribution hypotheses A (execution ordering:
  `return → withdrawal → rebalance`), B (nominal ATH), and C (A + B). The new
  market-first counterfactual is recorded in `docs/DECISIONS.md` "Part 19/20
  Difference-Attribution Variants Are Internal Audit Hypotheses".
- Current limitation: The reviewed sources do not establish the actual monthly
  execution order ERN used for the Part 19 A–D simulations. Historical V1's
  reorder was a structural no-op and therefore provided no causal evidence. A
  separate market-first counterfactual on the same 46 historical A–D anchors,
  using current canonical data, is sensitivity evidence only: 33/46 anchors
  changed, classifications moved from `19/2/25` to `9/9/28`, and 15
  classifications transitioned (2 improvements, 13 worsenings). It does not
  resolve the actual ordering. Variant A's historical assessment and the new
  counterfactual are distinct pieces of evidence. Variant C was never
  independently executed and remains provisionally withdrawn as the A+B
  combination. B is superseded by the author's clarification that the ATH uses
  the CPI-adjusted real total-return index at the last monthly close. The
  Experiment E deterministic allocation-anchor ordering hypothesis is a separate,
  untested source/reference ambiguity and is not part of the A/B/C closure.
- Evidence limitation: The counterfactual used a temporary harness and aggregate
  JSON; these are ephemeral and lack dataset/manifest hashes and raw per-cohort
  arrays. The reviewer verified aggregate consistency from the JSON but did not
  independently regenerate all 46 raw anchor values. Experiment C worsened in
  aggregate (6 cells narrowed absolute error, 11 widened, and 8 were unchanged),
  not uniformly. The old V1 `44U` versus current `19R` baseline difference is
  not solely a dataset-regeneration effect: the current path also uses the
  `0.05%` expense ratio.
- Current implementation: `src/fbf/core/research/part20_aggregation.py:145-160`
  documents the current ordering and real-ATH basis; `:227-242` retains the
  historical T2.1 runtime evidence strings. Tests preserve those strings as
  regression contracts (`tests/functional/ern/test_part20_e2e_audit.py:791-800`,
  `tests/functional/ern/test_part20_e2e_audit.py:1045-1055`). Neither A nor C is
  an ERN-published glidepath configuration. The counterfactual made no
  production change.
- Condition before work proceeds: establish the actual monthly ordering from
  source evidence, or approve a separately scoped source/empirical investigation
  defining the variants, datasets, comparison cells, and how results affect
  classification evidence. Do not treat A/B/C or the market-first counterfactual
  as ERN-published methodology or as canonical conclusions.
- Close when: the actual monthly ordering is established and A/C status is
  resolved, or a decision explicitly accepts the ambiguity and the historical
  evidence as sufficient for the current baseline.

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

## Part 20 Experiment E ordering ambiguity

### Deterministic Experiment E allocation-anchor ordering hypothesis remains untested

- Source: Historical audit §10 at commit `0442fd7`;
  `docs/DECISIONS.md` "Part 19/20 Difference-Attribution Variants Are Internal
  Audit Hypotheses".
- Current limitation: the Experiment E deterministic allocation-anchor ordering
  hypothesis is a separate source/reference ambiguity. It was not covered by the
  46-anchor Experiments A–D V1 isolation and is not part of the A/B/C closure.
- Condition before work proceeds: approve a separate empirical scope defining
  the dataset, comparison cells, and classification impact.
- Close when: the approved investigation is implemented and reviewed, or a
  decision records that the ambiguity is accepted.

## Part 19/20 execution-order source investigation

### Establish ERN's actual monthly Part 19 execution ordering

- Source: `docs/DECISIONS.md` "Part 19/20 Difference-Attribution Variants Are
  Internal Audit Hypotheses"; `docs/ERN_METHODOLOGY.md` "Part 19 — Equity
  Glidepaths".
- Current limitation: The reviewed sources do not establish whether ERN used
  market-first or withdrawal-first ordering for the monthly Part 19 A–D
  simulations. Historical V1's reorder was a structural no-op, and the
  market-first counterfactual is sensitivity evidence only.
- Expected work: locate and document primary source evidence (article text,
  author comments, workbook formulas, or equivalent) that establishes the
  intra-month ordering. If no such evidence exists, define an approved empirical
  scope that states what would count as evidence.
- Condition before work proceeds: do not change production methodology or
  acceptance anchors until the ordering evidence or an approved scope is
  accepted.
- Close when: the actual ordering is established with cited evidence, or a
  decision records that the ambiguity is accepted and no further work is
  warranted.

## Part 19/20 runtime evidence wording

### Reconcile runtime ordering evidence with the documented V1/counterfactual distinction

- Source: `src/fbf/core/research/part20_aggregation.py:145-151`;
  `docs/DECISIONS.md` "Part 19/20 Difference-Attribution Variants Are Internal
  Audit Hypotheses"; `docs/ERN_METHODOLOGY.md` "Part 19 — Equity Glidepaths".
- Current limitation: `_ordering_evidence()` states that the historical ERN
  comparison ordered market return before withdrawal and rebalance, but the
  documentation now establishes that historical V1 was a structural no-op, that
  the market-first counterfactual is separate evidence, and that ERN's actual
  monthly execution order remains unknown. The runtime evidence wording conflicts
  with that documented distinction.
- Expected work: investigate the wording's source and reconcile it with the
  documented V1 no-op, market-first counterfactual, and unresolved ERN ordering.
  Do not change runtime behavior or classification semantics as part of a
  documentation-only task.
- Condition before work proceeds: approve a scoped runtime/documentation
  consistency change before editing the evidence string.
- Close when: the runtime evidence string is reconciled, or a decision records
  why it remains unchanged.
