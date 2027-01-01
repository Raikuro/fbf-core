# Profiling Infrastructure

Profiling and timing instrumentation of `fbf-core`. It is **opt-in**: the default
`NoOpProfiler` does nothing. The classes are documented in
[`profiling.py`](../src/fbf/core/execution/profiling.py).

## Quick Start

### Enable execution profiling

```python
from fbf.core import ExecutionOptions, ExecutionProfiler, execute_study_plan

options = ExecutionOptions.with_profiling()  # built_study: from build_study_plan()
result = execute_study_plan(built_study, options)
print(options.profiler.get_report().format())
```

### Enable nested profiling with CPU and memory

```python
from fbf.core import CompositeProfiler, ExecutionOptions, execute_study_plan

profiler = CompositeProfiler(
    wall_clock=True,
    cpu_profiling=True,
    memory_profiling=True,
)
options = ExecutionOptions(profiler=profiler)
result = execute_study_plan(built_study, options)
print(profiler.get_enhanced_report().format())
```

## What Is Measured

### Phases

| Phase | What | Source |
|-------|------|--------|
| `total` | Full execution | `execute_study_plan()` |
| `executor_selection` | Numba executor selection | `execute_study_plan()` |
| `execution_dispatch` | Full execution dispatch | `execute_study_plan()` |
| `execution_setup` | Executor setup | `execute_plan()` |
| `execution` | Research executor | `execute_plan()` |
| `execution_strip_timelines` | Summary-only result filtering | `execute_plan()` |
| `context_translation` | Unit to context, before the executor selection; inside `execution` when `execute_plan()` is called on its own | `execute_study_plan()`, `ResearchExecutor` |
| `engine_execution` | Executor | `ResearchExecutor` |
| `numba_grouping`, `numba_growth_factors_static`, `numba_growth_factors_glidepath`, `numba_kernel_execution`, `numba_assembly` | Phases of the generic executor | `NumbaSimulationExecutor` |
| `<family>_grouping`, `<family>_growth_factors`, `<family>_kernel_execution`, `<family>_assembly` | Phases of the other executors | `loans`, `part49`, `part49_bh`, `part52` |

A `*_kernel_execution` phase also includes the Python that prepares the kernel inputs and
stores the results. The compiled kernels themselves take a few percent of a run or less.

`iter_execute_study_plan()` records `total`, `context_translation`, `executor_selection`,
and the phases of each slice, without `execution_dispatch` or `total_units`.

### Scalar Metrics

`<family>` is `numba`, `loans`, `part49`, `part49_bh`, or `part52`.

| Key | Description |
|-----|-------------|
| `total_units`, `execution_units` | Simulations of the plan, and of the last slice |
| `<family>_groups` | Groups of contexts that share a path |
| `<family>_derived` | Results stored from those paths |
| `<family>_month_work` | Months simulated |
| `<family>_gf_cache_hits`, `<family>_gf_cache_misses` | Growth-factor cache |

`SimulationStatistics.execution_time_seconds` is 0.0: the executors run the simulations
together and do not time each one. The field does not take part in equality.

### CPU Profiling

`CpuProfiler` wraps Python's `cProfile.Profile`. When enabled via
`CompositeProfiler(cpu_profiling=True)`, it profiles the entire execution
and the enhanced report gives the functions that took most time as `cpu_hotspots`.
With `iter_execute_study_plan()`, that includes what the caller does between two slices.

### Memory Profiling

`MemoryProfiler` uses `resource.getrusage(RUSAGE_SELF)` for peak RSS
and `/proc/self/status` for current RSS (Linux). With
`CompositeProfiler(memory_profiling=True)`, the peak is read at the start and end of
each phase, and the enhanced report gives it as `peak_rss_bytes` and `peak_rss_mib`.

## Comparing Ways to Split a Study

`tools/benchmark_split.py` runs one study for each executor family, whole and split by cohorts
and by each parameter. It checks that the results are equal, and reports time, peak memory,
repeated work, and the fixed cost of a worker. All cases take about 4 minutes with 60 cohorts:

```bash
.venv/bin/python tools/benchmark_split.py --cohorts 60
.venv/bin/python tools/benchmark_split.py --case part52 --cohorts 20 --repeat 1
```

Do not run it next to another heavy process. The conclusions are in
[D045](DECISIONS.md#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations).

## Comparing the Memory Estimate with the Real Peak

`tools/measure_memory.py` runs one batch of each shipped study in its own process, without and with
monthly values, and prints the estimate, the measured peak, and the error. It needs Linux and takes
about 2.5 minutes. With `--whole` it runs the complete studies instead, which takes about 14 minutes and up to 9.3 GB:

```bash
.venv/bin/python tools/measure_memory.py
.venv/bin/python tools/measure_memory.py --study ern_part49.yaml --units 2000
.venv/bin/python tools/measure_memory.py --whole
```

The results and how to read them are in
[D046](DECISIONS.md#d046-estimate-memory-from-fitted-costs).

## Output Formats

`profiler.get_report()` returns a flat `ProfileReport`, and
`get_enhanced_report()` of a `CompositeProfiler` a tree, `EnhancedProfileReport`.
Both have `format()`, and the second one `to_dict()` for JSON. This is the tree and
the metrics of `ern_part2.yaml` limited to the cohorts of 1966 (5,400 simulations,
kernels already compiled), without the header and the environment:

```text
Phase Tree:
total                                   0.0974s (100.0%)
  ├── context_translation                     0.0151s ( 15.5%)
  ├── executor_selection                      0.0074s (  7.6%)
  ├── execution_dispatch                      0.0749s ( 76.9%)
    ├── execution_setup                         0.0000s (  0.0%)
    ├── execution                               0.0749s (100.0%)
      ├── engine_execution                        0.0744s ( 99.3%)
        ├── numba_grouping                          0.0357s ( 48.1%)
        ├── numba_growth_factors_static             0.0054s (  7.3%)
        ├── numba_growth_factors_glidepath          0.0000s (  0.0%)
        ├── numba_kernel_execution                  0.0304s ( 40.8%)
        ├── numba_assembly                          0.0004s (  0.5%)

  TOTAL                                    0.0974s

Metrics:
  numba_groups                  540
  numba_derived               5,400
  numba_month_work          389,340
  numba_gf_cache_hits           480
  numba_gf_cache_misses          60
  execution_units             5,400
  total_units                 5,400
```

Each share is of the parent phase.

## Limitations

1. **Wall-clock timing includes OS scheduling delays** — a phase may
   appear slower than actual computation due to context switches.

2. **CPU profiling (`cProfile`) adds overhead** — use only for
   diagnostic profiling, not production monitoring.

3. **Memory profiling captures peak RSS** — it does not track individual
   allocations or per-object sizes. Use `tracemalloc` or external tools
   for allocation profiling.
