"""Tests for the profiling infrastructure.

Covers:
1. NoOpProfiler zero-overhead default path
2. ExecutionProfiler basic timing
3. ExecutionProfiler nested phases
4. ExecutionProfiler nested phase tree structure
5. EnhancedProfileReport formatting and serialization
6. ProfileReport backward compatibility
7. Profiler protocol conformance
8. Exception handling in profiling
9. Integration with execution flow
"""

from __future__ import annotations

import time

import pytest

from fbf.core.execution.profiling import (
    EnhancedProfileReport,
    ExecutionProfiler,
    NestedPhaseTiming,
    NoOpProfiler,
    PhaseTiming,
    Profiler,
    ProfileReport,
)

# ---------------------------------------------------------------------------
# NoOpProfiler
# ---------------------------------------------------------------------------


class TestNoOpProfiler:
    """NoOpProfiler must satisfy the Profiler protocol with zero overhead."""

    def test_satisfies_profiler_protocol(self) -> None:
        profiler = NoOpProfiler()
        assert isinstance(profiler, Profiler)

    def test_start_stop_no_op(self) -> None:
        profiler = NoOpProfiler()
        profiler.start("phase")
        profiler.stop("phase")
        report = profiler.get_report()
        assert report.phase_timings == []
        assert report.metrics == {}

    def test_record_no_op(self) -> None:
        profiler = NoOpProfiler()
        profiler.record("key", 42)
        report = profiler.get_report()
        assert report.metrics == {}

    def test_get_report_returns_empty(self) -> None:
        profiler = NoOpProfiler()
        report = profiler.get_report()
        assert isinstance(report, ProfileReport)
        assert report.total_seconds == 0.0

    def test_repeated_start_stop(self) -> None:
        profiler = NoOpProfiler()
        for i in range(100):
            profiler.start(f"phase_{i}")
            profiler.stop("phase_")


class TestNoOpProfilerOverhead:
    """Verify NoOpProfiler overhead is negligible."""

    def test_overhead_is_negligible(self) -> None:
        profiler = NoOpProfiler()
        n = 10_000
        start = time.perf_counter()
        for _ in range(n):
            profiler.start("x")
            profiler.stop("x")
            profiler.record("k", 1)
        elapsed = time.perf_counter() - start
        # 10k start/stop/record calls should complete well under 1 second
        assert elapsed < 1.0


# ---------------------------------------------------------------------------
# ExecutionProfiler
# ---------------------------------------------------------------------------


class TestExecutionProfiler:
    """ExecutionProfiler must collect wall-clock timings and metrics."""

    def test_satisfies_profiler_protocol(self) -> None:
        profiler = ExecutionProfiler()
        assert isinstance(profiler, Profiler)

    def test_single_phase_timing(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("total")
        time.sleep(0.01)
        profiler.stop("total")
        report = profiler.get_report()
        assert len(report.phase_timings) == 1
        assert report.phase_timings[0].phase == "total"
        assert report.phase_timings[0].elapsed_seconds >= 0.005

    def test_multiple_sequential_phases(self) -> None:
        profiler = ExecutionProfiler()
        for name in ["a", "b", "c"]:
            profiler.start(name)
            time.sleep(0.005)
            profiler.stop(name)
        report = profiler.get_report()
        assert len(report.phase_timings) == 3
        names = [t.phase for t in report.phase_timings]
        assert names == ["a", "b", "c"]

    def test_record_metrics(self) -> None:
        profiler = ExecutionProfiler()
        profiler.record("groups", 42)
        profiler.record("cache_hits", 0.85)
        report = profiler.get_report()
        assert report.metrics["groups"] == 42
        assert report.metrics["cache_hits"] == 0.85

    def test_total_seconds(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("a")
        profiler.stop("a")
        profiler.start("b")
        profiler.stop("b")
        report = profiler.get_report()
        assert report.total_seconds >= 0

    def test_phase_seconds_lookup(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("x")
        profiler.stop("x")
        report = profiler.get_report()
        assert report.phase_seconds("x") >= 0
        assert report.phase_seconds("nonexistent") == 0.0


class TestExecutionProfilerNested:
    """ExecutionProfiler must support nested phase timing."""

    def test_nested_phases_produce_tree(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("total")
        profiler.start("phase_a")
        profiler.stop("phase_a")
        profiler.start("phase_b")
        profiler.stop("phase_b")
        profiler.stop("total")
        nested = profiler.nested_report
        assert len(nested.root_phases) == 1
        root = nested.root_phases[0]
        assert root.phase == "total"
        assert len(root.children) == 2
        assert root.children[0].phase == "phase_a"
        assert root.children[1].phase == "phase_b"

    def test_deeply_nested_phases(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("root")
        profiler.start("level1")
        profiler.start("level2")
        profiler.stop("level2")
        profiler.stop("level1")
        profiler.stop("root")
        nested = profiler.nested_report
        root = nested.root_phases[0]
        assert root.phase == "root"
        assert len(root.children) == 1
        level1 = root.children[0]
        assert level1.phase == "level1"
        assert len(level1.children) == 1
        assert level1.children[0].phase == "level2"

    def test_flat_timings_still_available(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("total")
        profiler.start("inner")
        profiler.stop("inner")
        profiler.stop("total")
        flat = profiler.phase_timings
        assert len(flat) == 2
        assert flat[0].phase == "inner"
        assert flat[1].phase == "total"

    def test_nested_elapsed_includes_children(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("parent")
        time.sleep(0.01)
        profiler.start("child")
        time.sleep(0.01)
        profiler.stop("child")
        profiler.stop("parent")
        nested = profiler.nested_report
        parent = nested.root_phases[0]
        child = parent.children[0]
        # Parent elapsed should be >= child elapsed
        assert parent.elapsed_seconds >= child.elapsed_seconds

    def test_a_run_after_one_that_failed_has_its_own_total(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("total")
        profiler.start("inner")  # an error leaves both open
        for phase in ("total", "inner"):
            profiler.start(phase)
        time.sleep(0.01)
        for phase in ("inner", "total"):
            profiler.stop(phase)

        flat, tree = profiler.get_report(), profiler.nested_report
        assert flat.total_seconds == tree.total_seconds >= 0.01
        assert [phase.phase for phase in tree.root_phases] == ["total"]

    def test_a_nested_phase_counts_once_and_the_root_is_the_whole(self) -> None:
        profiler = ExecutionProfiler()
        profiler.start("total")
        profiler.start("inner")
        time.sleep(0.01)
        profiler.stop("inner")
        profiler.stop("total")

        flat, tree = profiler.get_report(), profiler.nested_report
        assert flat.total_seconds == flat.phase_seconds("total") == tree.total_seconds
        (root,) = [line for line in tree.format().splitlines() if line.startswith("total ")]
        assert root.endswith("(100.0%)")


# ---------------------------------------------------------------------------
# EnhancedProfileReport
# ---------------------------------------------------------------------------


class TestEnhancedProfileReport:
    """EnhancedProfileReport must format and serialize correctly."""

    def test_format_empty(self) -> None:
        report = EnhancedProfileReport()
        output = report.format()
        assert "EXECUTION PROFILE" in output

    def test_format_with_phases(self) -> None:
        report = EnhancedProfileReport(
            root_phases=(
                NestedPhaseTiming(phase="total", elapsed_seconds=1.5, children=(
                    NestedPhaseTiming(phase="inner", elapsed_seconds=0.8),
                )),
            ),
            metrics={"units": 100},
        )
        output = report.format()
        assert "total" in output
        assert "inner" in output
        assert "units" in output

    def test_to_dict(self) -> None:
        report = EnhancedProfileReport(
            root_phases=(
                NestedPhaseTiming(phase="total", elapsed_seconds=1.0),
            ),
            metrics={"count": 42},
            environment={"python": "3.13"},
        )
        d = report.to_dict()
        assert d["total_seconds"] == 1.0
        assert d["metrics"]["count"] == 42
        assert d["environment"]["python"] == "3.13"
        assert len(d["phases"]) == 1
        assert d["phases"][0]["phase"] == "total"


# ---------------------------------------------------------------------------
# ProfileReport backward compatibility
# ---------------------------------------------------------------------------


class TestProfileReport:
    """ProfileReport must maintain backward compatibility."""

    def test_format_empty(self) -> None:
        report = ProfileReport()
        output = report.format()
        assert "EXECUTION PROFILE" in output

    def test_format_with_data(self) -> None:
        report = ProfileReport(
            phase_timings=[
                PhaseTiming(phase="a", elapsed_seconds=0.5),
                PhaseTiming(phase="b", elapsed_seconds=1.0),
            ],
            metrics={"x": 1},
        )
        output = report.format()
        assert "a" in output
        assert "b" in output
        assert "TOTAL" in output

    def test_total_seconds(self) -> None:
        report = ProfileReport(
            phase_timings=[
                PhaseTiming(phase="a", elapsed_seconds=0.5),
                PhaseTiming(phase="b", elapsed_seconds=1.0),
            ],
        )
        assert report.total_seconds == pytest.approx(1.5)

    def test_phase_seconds(self) -> None:
        report = ProfileReport(
            phase_timings=[
                PhaseTiming(phase="a", elapsed_seconds=0.5),
            ],
        )
        assert report.phase_seconds("a") == 0.5
        assert report.phase_seconds("missing") == 0.0

