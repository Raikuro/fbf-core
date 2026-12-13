# TODO

Unresolved technical work. Each item records its source, the expected
behaviour, and the evidence needed to close it. Items may record deferred work,
conditional maintenance obligations, decisions requiring approval, or
limitations that may only be revisited if new evidence becomes available.
Completed work is removed.

## Part 52 scope

### Full Part 52 Solver replication remains deferred

- Source: `docs/DECISIONS.md:686-692`.
- Current limitation: canonical acceptance is the A2/A3/A10 published-anchor
  feasibility surface. The test-only deterministic reproduction recovers the
  recorded workbook optimum but does not prove global optimality or replay GRG's
  iteration path. Full Solver replication remains a separate deferred
  milestone.
- Condition before work proceeds: approve a separate Solver-replication
  milestone. Do not treat it as required canonical acceptance.
- Close when: the approved milestone is implemented, or a decision removes the
  deferred scope.

## Part 49 maintenance

### Part 49.1 analytical reproduction requires recheck after canonical data regeneration

- Source: `docs/ERN_METHODOLOGY.md:688-692`.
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

## Part 20 residual anchor attribution

### Historical 46-anchor residual differences remain unattributed

- Source: Historical audit §10 at commit `0442fd7`;
  `docs/DECISIONS.md` "Part 19/20 Difference-Attribution Variants Are Internal
  Audit Hypotheses".
- Completed investigation phase: the P1–P6 research-attribution phase is complete
  and its temporary report has been independently reviewed and accepted. It found
  C16 partially explained at the research-attribution level by a non-unique
  projection-related contribution, while the other 24 anchors remain unresolved.
  No canonical classification changed, and the report is not a complete
  reproduction of the historical results.
- Current limitation: A/C status is resolved as attribution hypotheses (A
  rejected, B superseded, C remains withdrawn and not independently validated),
  but the 25 UNEXPLAINED anchors recorded in the market-first counterfactual
  baseline for the historical 46-anchor population are not individually
  attributed. The historical 46-anchor list is a subset of the current
  87-anchor fixture (69 A–D plus 18 Experiment E), and the V1 report and datasets
  are present in the committed history. A durable counterfactual artifact now
  retains the per-anchor results and raw per-cohort arrays with pinned dataset,
  manifest, canonical-audit, and selector hashes, but the residual has not been
  attributed per anchor.
- Future work: revisit the original ERN article and its supporting references,
  and continue source-level investigation of the unattributed anchors alongside
  any further analysis of the durable artifact.
- Condition before work proceeds: use the durable artifact
  (`tests/fixtures/ern/part20_market_first_counterfactual.json` and
  `tests/fixtures/ern/part20_market_first_counterfactual_cohorts.csv.gz`) and
  obtain approval for the attribution analysis before making any numerical
  attribution claim.
- Close when: the residual anchors are independently attributed and reviewed, or
  a decision accepts them as an unresolved limitation of the current baseline.
