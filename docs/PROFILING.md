# Profiling Infrastructure

This document describes the profiling and timing instrumentation available
in `fbf-core`. All profiling is **opt-in** and has zero overhead when
disabled.

## Quick Start

### Enable execution profiling

```python
from fbf.core import ExecutionOptions, ExecutionProfiler, execute_study_plan

options = ExecutionOptions.with_profiling()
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

## Architecture

### Design Principles

1. **Zero overhead when disabled**: `NoOpProfiler` is the default; all
   method calls are no-ops that the Python interpreter inlines.

2. **Opt-in**: Profiling is activated only when an `ExecutionProfiler` or
   `CompositeProfiler` is explicitly passed via `ExecutionOptions`.

3. **No invasive conditionals**: The production code never contains
   `if profiling_enabled:` checks. The profiler is injected once at the
   execution boundary and propagated through the call chain.

4. **Hierarchical**: Nested `start`/`stop` calls automatically produce a
   timing tree.

### Class Hierarchy

```
Profiler (Protocol)
├── NoOpProfiler          # Zero overhead (default)
├── ExecutionProfiler     # Wall-clock timing with nested phases
└── CompositeProfiler     # Orchestrates ExecutionProfiler + CpuProfiler + MemoryProfiler
    ├── CpuProfiler       # Optional cProfile integration
    └── MemoryProfiler    # Optional RSS tracking via resource.getrusage()
```

### Data Flow

```
CLI / Consumer
     │
     └── ExecutionOptions(profiler=...)
           │
           ▼
     execute_study_plan()
           │
           ├── executor_selection
           └── execution_dispatch
                 │
                 └── execute_plan()
                       ├── execution_setup
                       ├── execution
                       │     └── ResearchExecutor
                       │           ├── context_translation
                       │           └── engine_execution
                       │                 └── Numba executor
                       │                       ├── *_grouping
                       │                       ├── *_growth_factors
                       │                       ├── *_kernel_execution
                       │                       └── *_assembly
                       └── execution_strip_timelines
```

## What Is Measured

### Execution Layer

| Phase | Granularity | Source |
|-------|-------------|--------|
| `total` | Full execution | `execute_study_plan()` |
| `executor_selection` | Numba executor selection | `execute_study_plan()` |
| `execution_dispatch` | Full execution dispatch | `execute_study_plan()` |
| `execution_setup` | Executor setup | `execute_plan()` |
| `execution` | Research executor | `execute_plan()` |
| `execution_strip_timelines` | Summary-only result filtering | `execute_plan()` |
| `context_translation` | Unit→Context | `ResearchExecutor` |
| `engine_execution` | Executor dispatch | `ResearchExecutor` |
| `numba_grouping` | Generic Numba grouping | `NumbaSimulationExecutor` |
| `numba_growth_factors_static` | Static GF computation | `NumbaSimulationExecutor` |
| `numba_growth_factors_glidepath` | Glidepath GF computation | `NumbaSimulationExecutor` |
| `numba_kernel_execution` | Numba kernels | `NumbaSimulationExecutor` |
| `numba_assembly` | Numba assembly | `NumbaSimulationExecutor` |
| `part52_grouping`, `part52_growth_factors`, `part52_kernel_execution`, `part52_assembly` | Part 52 phases | `Part52NumbaExecutor` |
| `part49_grouping` | Part 49 grouping phase | `Part49NumbaExecutor` |
| `part49_bh_grouping` | Part 49 buy-and-hold grouping phase | `Part49BuyAndHoldNumbaExecutor` |

### Scalar Metrics

| Key | Description |
|-----|-------------|
| `total_units` | Total simulation units |
| `numba_groups`, `part49_groups`, `part49_bh_groups`, `part52_groups` | Executor context groups |
| `numba_derived`, `part49_derived`, `part49_bh_derived`, `part52_derived` | Derived results (horizon-prefix shortcut) |
| `numba_independent`, `part49_independent`, `part49_bh_independent`, `part52_independent` | Independent evaluations |
| `numba_month_work`, `part49_month_work`, `part49_bh_month_work`, `part52_month_work` | Total month-work units |
| `numba_gf_cache_hits`, `part49_gf_cache_hits`, `part49_bh_gf_cache_hits`, `part52_gf_cache_hits` | Growth-factor cache hits |
| `numba_gf_cache_misses`, `part49_gf_cache_misses`, `part49_bh_gf_cache_misses`, `part52_gf_cache_misses` | Growth-factor cache misses |

### Per-Unit Timing

`execution_time_seconds` is set for every `SimulationResult` by the production
executors. This field is excluded from dataclass equality comparisons
(`compare=False`) to avoid flaky test comparisons.

### CPU Profiling

`CpuProfiler` wraps Python's `cProfile.Profile`. When enabled via
`CompositeProfiler(cpu_profiling=True)`, it profiles the entire execution
and produces a top-N hotspot report.

### Memory Profiling

`MemoryProfiler` uses `resource.getrusage(RUSAGE_SELF)` for peak RSS
and `/proc/self/status` for current RSS (Linux). When enabled via
`CompositeProfiler(memory_profiling=True)`, it captures RSS at phase
start/end boundaries.

## Comparing Ways to Split a Study

`tools/benchmark_split.py` runs one study for each executor family, whole and split by cohorts
and by each parameter. It checks that the results are equal, and reports time, peak memory,
repeated work, and the fixed cost of a worker. All cases take about 8 minutes with 60 cohorts:

```bash
.venv/bin/python tools/benchmark_split.py --cohorts 60
.venv/bin/python tools/benchmark_split.py --case part52 --cohorts 20 --repeat 1
```

Do not run it next to another heavy process. The conclusions are in
[D045](DECISIONS.md#d045-split-a-study-by-cohorts-in-batches-of-20000-simulations).

## Comparing the Memory Estimate with the Real Peak

`tools/measure_memory.py` runs one batch of each shipped study in its own process, without and with
monthly values, and prints the estimate, the measured peak, and the error. It needs Linux and takes
about 3 minutes, and as long again with `--whole`, which runs the complete studies:

```bash
.venv/bin/python tools/measure_memory.py
.venv/bin/python tools/measure_memory.py --study ern_part49.yaml --units 2000
.venv/bin/python tools/measure_memory.py --whole
```

The results and how to read them are in
[D046](DECISIONS.md#d046-estimate-memory-from-fitted-costs).

## Output Formats

### Flat Report

```python
report = profiler.get_report()  # ProfileReport
print(report.format())
#EXECUTION PROFILE
#============================================================
#Phase Timings:
#  total               155.1234s
#  context_translation   0.0234s
#  engine_execution    154.8000s
#  TOTAL               155.1234s
#
#Metrics:
#  total_units            1,000
#============================================================
```

### Hierarchical Report

```python
enhanced = profiler.get_enhanced_report()  # EnhancedProfileReport
print(enhanced.format())
#EXECUTION PROFILE (HIERARCHICAL)
#========================================================================
#
#Environment:
#  python: 3.13.0
#  platform: Linux-...
#
#Phase Tree:
#  total                                 155.1234s (100.0%)
#  ├── executor_selection                  0.0012s   (0.0%)
#  └── execution_dispatch                155.1200s  (99.9%)
#      ├── execution_setup                0.0005s   (0.0%)
#      └── execution                    155.1195s  (99.9%)
#          ├── context_translation         0.0234s   (0.0%)
#          └── engine_execution           154.8000s  (99.7%)
#              └── numba_kernel_execution 154.5000s  (99.5%)
#
#  TOTAL                                 155.1234s
#
#Metrics:
#  total_units            1,000
#  numba_groups             100
#  numba_derived            900
#========================================================================
```

### JSON Serialization

```python
import json
d = enhanced.to_dict()
print(json.dumps(d, indent=2))
```

## Limitations

1. **Wall-clock timing includes OS scheduling delays** — a phase may
   appear slower than actual computation due to context switches.

2. **CPU profiling (`cProfile`) adds ~10-20% overhead** — use only for
   diagnostic profiling, not production monitoring.

3. **Memory profiling captures peak RSS** — it does not track individual
   allocations or per-object sizes. Use `tracemalloc` or external tools
   for allocation profiling.

4. **`execution_time_seconds` is excluded from equality** — this field
   is a runtime measurement and does not affect simulation semantics.
