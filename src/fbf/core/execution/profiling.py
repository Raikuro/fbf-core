"""Execution profiling infrastructure.

Provides a ``Profiler`` protocol and several implementations:

- ``NoOpProfiler``: zero overhead, used by default.
- ``ExecutionProfiler``: collects wall-clock timings and execution statistics.

Architecture::

    CLI / Consumer
         │
         └── ExecutionOptions(profiler=...)
               │
               ▼
         execute_study_plan / execute_plan
               │
               ▼
         ResearchExecutor / SimulationExecutor
               │
               ├── NoOpProfiler → no-op (zero overhead)
               │
               └── ExecutionProfiler → collects timings

Nested Phases
-------------
The ``ExecutionProfiler`` supports nested phase timing via a stack-based
approach.  When ``start("A")`` is called, then ``start("B")``, ``stop("B")``
finishes the inner phase before ``stop("A")`` finishes the outer phase.
The ``phase_timings`` property returns the flat ordered list (backward
compatible), while ``nested_report`` returns the full tree.
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Profiler(Protocol):
    """Protocol for execution profilers.

    A profiler records timing and metadata at well-defined execution phases.
    The ``NoOpProfiler`` satisfies this protocol with zero overhead.
    """

    def start(self, phase: str) -> None:
        """Begin timing a named phase."""
        ...

    def stop(self, phase: str) -> None:
        """End timing a named phase."""
        ...

    def record(self, key: str, value: int | float) -> None:
        """Record a scalar metric (e.g., group count, cache hits)."""
        ...

    def get_report(self) -> ProfileReport:
        """Return the collected profiling report."""
        ...


class NoOpProfiler:
    """Profiler with zero overhead for normal execution.

    All methods are no-ops.  The Python interpreter can inline these,
    making the overhead negligible (a single method dispatch per call).
    """

    __slots__ = ()

    def start(self, phase: str) -> None:
        pass

    def stop(self, phase: str) -> None:
        pass

    def record(self, key: str, value: int | float) -> None:
        pass

    def get_report(self) -> ProfileReport:
        return ProfileReport()


@dataclass(frozen=True)
class PhaseTiming:
    """Wall-clock timing for a single execution phase.

    ``depth`` is the number of phases that contain this one.
    """

    phase: str
    elapsed_seconds: float
    depth: int = 0


@dataclass(frozen=True)
class NestedPhaseTiming:
    """Hierarchical timing for a single execution phase with optional children.

    Attributes
    ----------
    phase:
        The phase name.
    elapsed_seconds:
        Wall-clock seconds for this phase (inclusive of children).
    children:
        Ordered child phases nested within this phase.
    """

    phase: str
    elapsed_seconds: float
    children: tuple[NestedPhaseTiming, ...] = ()


@dataclass
class ProfileReport:
    """Collected profiling data from an execution run.

    Attributes
    ----------
    phase_timings:
        Ordered list of phase timings (wall-clock seconds).
    metrics:
        Scalar metrics keyed by name (e.g., ``"groups"``, ``"gf_cache_hits"``).
    """

    phase_timings: list[PhaseTiming] = field(default_factory=list)
    metrics: dict[str, int | float] = field(default_factory=dict)

    @property
    def total_seconds(self) -> float:
        """Total wall-clock time, in which a phase already includes those inside it."""
        return sum(t.elapsed_seconds for t in self.phase_timings if t.depth == 0)

    def phase_seconds(self, phase: str) -> float:
        """Return wall-clock seconds for a specific phase, or 0.0 if not found."""
        for t in self.phase_timings:
            if t.phase == phase:
                return t.elapsed_seconds
        return 0.0

    def format(self) -> str:
        """Format the report as human-readable text."""
        lines: list[str] = []
        lines.append("=" * 60)
        lines.append("EXECUTION PROFILE")
        lines.append("=" * 60)

        if self.phase_timings:
            lines.append("\nPhase Timings:")
            max_label = max(len(t.phase) for t in self.phase_timings)
            for t in self.phase_timings:
                lines.append(f"  {t.phase:<{max_label}}  {t.elapsed_seconds:>10.4f}s")
            lines.append(f"  {'TOTAL':<{max_label}}  {self.total_seconds:>10.4f}s")

        if self.metrics:
            lines.append("\nMetrics:")
            max_key = max(len(k) for k in self.metrics)
            for key, value in self.metrics.items():
                if isinstance(value, float):
                    lines.append(f"  {key:<{max_key}}  {value:>10.4f}")
                else:
                    lines.append(f"  {key:<{max_key}}  {value:>10,}")

        lines.append("=" * 60)
        return "\n".join(lines)


def _format_nested_tree(
    timings: tuple[NestedPhaseTiming, ...],
    lines: list[str],
    parent_seconds: float,
    indent: int = 0,
) -> None:
    """Recursively format nested phase timings as an indented tree, with shares of the parent."""
    prefix = "  " * indent
    connector = "├── " if indent > 0 else ""
    for t in timings:
        fraction = (t.elapsed_seconds / parent_seconds * 100) if parent_seconds > 0 else 0
        lines.append(
            f"{prefix}{connector}{t.phase:<35s} "
            f"{t.elapsed_seconds:>10.4f}s "
            f"({fraction:>5.1f}%)"
        )
        if t.children:
            _format_nested_tree(t.children, lines, t.elapsed_seconds, indent + 1)


@dataclass
class EnhancedProfileReport:
    """Enhanced profiling report with hierarchical phase tree and metadata.

    Attributes
    ----------
    root_phases:
        Top-level phases forming the root of the timing tree.
    metrics:
        Scalar metrics keyed by name.
    environment:
        Metadata about the profiling environment (Python version, platform, etc.).
    """

    root_phases: tuple[NestedPhaseTiming, ...] = ()
    metrics: dict[str, int | float] = field(default_factory=dict)
    environment: dict[str, str] = field(default_factory=dict)

    @property
    def total_seconds(self) -> float:
        """Total wall-clock time across all root phases."""
        return sum(t.elapsed_seconds for t in self.root_phases)

    def format(self) -> str:
        """Format the report as a hierarchical human-readable tree."""
        lines: list[str] = []
        lines.append("=" * 72)
        lines.append("EXECUTION PROFILE (HIERARCHICAL)")
        lines.append("=" * 72)

        if self.environment:
            lines.append("\nEnvironment:")
            for key, value in self.environment.items():
                lines.append(f"  {key}: {value}")

        if self.root_phases:
            lines.append("\nPhase Tree:")
            _format_nested_tree(self.root_phases, lines, self.total_seconds)
            lines.append(f"\n  {'TOTAL':<35s}  {self.total_seconds:>10.4f}s")

        if self.metrics:
            lines.append("\nMetrics:")
            max_key = max(len(k) for k in self.metrics)
            for metric_name, metric_value in self.metrics.items():
                if isinstance(metric_value, float):
                    lines.append(f"  {metric_name:<{max_key}}  {metric_value:>10.4f}")
                else:
                    lines.append(f"  {metric_name:<{max_key}}  {metric_value:>10,}")

        lines.append("=" * 72)
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report to a JSON-compatible dictionary."""
        return {
            "total_seconds": self.total_seconds,
            "environment": self.environment,
            "metrics": self.metrics,
            "phases": [_nested_to_dict(t) for t in self.root_phases],
        }


def _nested_to_dict(t: NestedPhaseTiming) -> dict[str, Any]:
    """Convert a NestedPhaseTiming to a JSON-compatible dict."""
    d: dict[str, Any] = {
        "phase": t.phase,
        "elapsed_seconds": t.elapsed_seconds,
    }
    if t.children:
        d["children"] = [_nested_to_dict(c) for c in t.children]
    return d


def _forget_unfinished(open_phases: list[str], phase: str) -> list[str]:
    """Remove the phases that an error left open, and return them, when *phase* starts again.

    A phase never contains itself.
    """
    if phase not in open_phases:
        return []
    first = open_phases.index(phase)
    unfinished = open_phases[first:]
    del open_phases[first:]
    return unfinished


class ExecutionProfiler:
    """Profiler that collects wall-clock timings, nested phases, and scalar metrics.

    Supports nested phase timing: ``start("A")`` followed by ``start("B")``
    creates a parent-child relationship.  ``stop("B")`` finishes the inner
    phase, then ``stop("A")`` finishes the outer phase.

    Usage::

        profiler = ExecutionProfiler()
        profiler.start("total")
        profiler.start("planning")
        # ... planning ...
        profiler.stop("planning")
        profiler.start("execution")
        # ... execution ...
        profiler.stop("execution")
        profiler.stop("total")
        profiler.record("groups", 42)
        report = profiler.get_report()
    """

    __slots__ = (
        "_children_map",
        "_metrics",
        "_open_phases",
        "_root_children",
        "_starts",
        "_timings",
    )

    def __init__(self) -> None:
        self._starts: dict[str, float] = {}
        self._timings: list[PhaseTiming] = []
        self._metrics: dict[str, int | float] = {}
        # Names of currently open phases in start order (LIFO stack)
        self._open_phases: list[str] = []
        # Children collected for each phase name (id -> children)
        self._children_map: dict[str, list[NestedPhaseTiming]] = {}
        # Children collected for root-level phases
        self._root_children: list[NestedPhaseTiming] = []

    def start(self, phase: str) -> None:
        """Begin timing a named phase."""
        for unfinished in _forget_unfinished(self._open_phases, phase):
            self._starts.pop(unfinished, None)
            self._children_map.pop(unfinished, None)
        self._starts[phase] = time.perf_counter()
        self._open_phases.append(phase)

    def stop(self, phase: str) -> None:
        """End timing a named phase and record the elapsed time."""
        start = self._starts.pop(phase, None)
        if start is not None:
            elapsed = time.perf_counter() - start

            # Remove phase from the open stack
            for i in range(len(self._open_phases) - 1, -1, -1):
                if self._open_phases[i] == phase:
                    self._open_phases.pop(i)
                    break
            self._timings.append(PhaseTiming(phase, elapsed, depth=len(self._open_phases)))

            # Collect any children that were completed between this phase's
            # start and stop.  Children are phases that were opened and closed
            # while this phase was the topmost open phase.
            children = self._children_map.pop(phase, [])
            node = NestedPhaseTiming(
                phase=phase,
                elapsed_seconds=elapsed,
                children=tuple(children),
            )

            # Attach to parent or root
            if self._open_phases:
                parent_name = self._open_phases[-1]
                if parent_name not in self._children_map:
                    self._children_map[parent_name] = []
                self._children_map[parent_name].append(node)
            else:
                self._root_children.append(node)

    def record(self, key: str, value: int | float) -> None:
        """Record a scalar metric."""
        self._metrics[key] = value

    @property
    def phase_timings(self) -> list[PhaseTiming]:
        """Flat ordered list of phase timings (backward compatible)."""
        return list(self._timings)

    @property
    def nested_report(self) -> EnhancedProfileReport:
        """Hierarchical phase tree report."""
        import platform

        return EnhancedProfileReport(
            root_phases=tuple(self._root_children),
            metrics=dict(self._metrics),
            environment={
                "python": sys.version.split()[0],
                "platform": platform.platform(),
                "implementation": platform.python_implementation(),
            },
        )

    def get_report(self) -> ProfileReport:
        """Return the collected profiling report (backward compatible)."""
        return ProfileReport(
            phase_timings=list(self._timings),
            metrics=dict(self._metrics),
        )
