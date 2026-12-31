# 058 - Delete What Nothing Uses

- **Status:** proposed
- **Version:** unassigned
- **Priority:** medium
- **Created:** 2026-12-31
- **Related:** 054, 056

## Motivation

Public names, fields, and checks without a use in production in the four repositories:

- **Market data:** `is_ath`, `is_underwater`, `running_ath`, `inflation`, and `cape` of `MarketSnapshot` are written and never read,
  except by the check that calculates them again (`datasets/ern.py:421-443`). About 110 lines.
- **Checks that cannot fail:** `datasets/ern.py:287-405` counts again what the lines before have counted. Keep
  `_validate_canonical_cpi`, the only one that finds a gap in the CPI file. About 140 lines.
- **Plans:** the representative policies of `ExperimentDefinition`, two parameters of `materialize_research_plan`, and the branches
  for them. About 120 lines.
- **Execution:** the progress of `plan_executor.py:62-76`, which no executor reaches; `NumbaReport`, which repeats the metrics;
  parts of the profiler that are never filled; `ExecutionSchedule`, `checkpoints`, and an array of the deterministic kernel; dead
  parameters. About 350 lines.
- **Small ones:** `CohortGenerator.from_start_dates`, `ParameterSweepEngine.generate`, `load_ern_dataset`, the `Evaluator` of the
  comparator, `month_by_month`, and one of the twins `Allocation` and `AllocationTarget`. About 230 lines.

Each unit is also translated to a context twice, or three times when streaming, only to choose the executor
(`execution/__init__.py:132-152`).

## Proposal

Delete them with their tests, after 056, which removes some of the callers. Translate each unit once.
Ask before deleting the profilers of CPU and memory (about 390 lines more): `docs/PROFILING.md` offers them for manual use.

## Risks

- Many tests build a `MarketSnapshot` by hand.
- Some names are public (Tier 1 and 2), and nothing is published yet, so this is the moment.
- Passing the contexts on keeps them in memory for the whole call: measure it.

## Acceptance criteria

- [ ] Nothing in the list remains without a use in production, or the card says why
- [ ] No result changes, and the memory estimate stays true
