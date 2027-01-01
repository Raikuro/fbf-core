"""Architectural boundary contract tests for fbf-core.

These tests are the regression protection for the Phase 2 repository-
independence audit (closure item 2.9): they scan BOTH production ``src/`` and
the ``tests/`` surface so that historical test-level dependency defects cannot
silently return.

Core tests are repository-independent: neither production nor test code may
import a consumer package or refer to a consumer executable.
"""

import ast
import inspect
import os
from dataclasses import fields
from pathlib import Path

import pytest

import fbf.core
from fbf.core.datasets.ern import PreparedDatasetMetadata, prepare_ern_dataset

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_DIR = _REPO_ROOT / "src"
_TESTS_DIR = _REPO_ROOT / "tests"

_LEGACY_TOP_LEVEL = ("engine", "research", "infrastructure", "simulador_jubilacion")
_CLI_CONSUMER_MODULES = (
    "cli",
    "fbf.cli",
    "fbf_cli",
    "fbf.ui",
    "fbf_ui",
    "fbf.api",
    "fbf_api",
)
_CLI_CONSUMER_STRINGS = (
    "sim-retire",
    "SIM_RETIRE_BIN",
    "fbf-cli",
    "fbf-ui",
    "fbf-api",
)


def _iter_py_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py"))


def _import_targets(path: Path) -> list[str]:
    """Return every module name referenced by an import statement in *path*."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    targets: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            targets.append(node.module or "")
    return targets


def test_core_has_zero_cli_imports() -> None:
    """Asserts that fbf-core production code NEVER imports from CLI."""
    for p in _iter_py_files(_SRC_DIR):
        for mod in _import_targets(p):
            assert not mod.startswith(("cli", "fbf.cli")), (
                f"Forbidden CLI import in {p}: {mod}"
            )


def test_core_has_no_yaml_imports() -> None:
    """Core does not read study files; consumers own YAML parsing."""
    for p in _iter_py_files(_SRC_DIR):
        for mod in _import_targets(p):
            assert mod != "yaml", f"YAML import in Core source {p}: {mod}"
            assert not mod.startswith("yaml."), (
                f"YAML import in Core source {p}: {mod}"
            )


def test_core_has_no_cli_or_legacy_imports() -> None:
    """Asserts that neither the package nor its tests have CLI or legacy-namespace imports.

    The Phase 2 remediation removed the historical ``cli.*`` imports from
    ``tests/integration`` and the legacy ``research.orchestration.*`` patch
    targets.  This test makes those regressions structurally impossible: any
    future ``from cli.main import ...`` or ``patch("research.orchestration...")``
    in Core tests fails collection of the suite in the first place.
    """
    for p in [*_iter_py_files(_SRC_DIR), *_iter_py_files(_TESTS_DIR)]:
        for mod in _import_targets(p):
            assert not mod.startswith(("cli", "fbf.cli")), (
                f"Forbidden CLI import in {p}: {mod}"
            )
            assert mod.split(".")[0] not in _LEGACY_TOP_LEVEL, (
                f"Forbidden legacy import in {p}: {mod}"
            )


def _docstring_constants(tree: ast.AST) -> set[int]:
    """Return the identities of module, class, and function docstring literals."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
        ):
            value = node.body[0].value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                docstrings.add(id(value))
    return docstrings


def _consumer_references(path: Path) -> list[str]:
    """Find CLI consumer imports and executable-name literals in one Python file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            imports.append(module)
            imports.extend(f"{module}.{alias.name}" for alias in node.names)

    references = [
        f"import {module}"
        for module in imports
        if any(
            module == prefix or module.startswith(f"{prefix}.")
            for prefix in _CLI_CONSUMER_MODULES
        )
    ]
    docstrings = _docstring_constants(tree)
    references.extend(
        f"string literal {node.value!r} at line {node.lineno}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
        and any(fragment in node.value for fragment in _CLI_CONSUMER_STRINGS)
    )
    return references


def test_core_sources_and_tests_have_no_consumer_references() -> None:
    """Core source and tests must not import or refer to consumer packages or executables."""
    self_file = Path(__file__).resolve()
    offenders: list[str] = []
    for root in (_SRC_DIR, _TESTS_DIR):
        for path in _iter_py_files(root):
            if path.resolve() == self_file:
                continue
            offenders.extend(
                f"{path}: {reference}" for reference in _consumer_references(path)
            )
    assert offenders == [], f"Consumer references found in Core: {offenders}"


def test_consumer_reference_scan_detects_literal_in_temporary_copy(
    tmp_path: Path,
) -> None:
    """The source scanner catches a consumer literal added to a copied test file."""
    source = _TESTS_DIR / "integration" / "ern" / "test_part2_warmup.py"
    temporary_copy = tmp_path / source.name
    temporary_copy.write_text(
        source.read_text(encoding="utf-8") + '\nprobe = "SIM_RETIRE_BIN"\n',
        encoding="utf-8",
    )
    assert _consumer_references(temporary_copy)


def test_core_has_no_machine_specific_or_sibling_paths() -> None:
    """No hidden workspace, sibling-repository, or machine-specific assumptions.

    Production and test code must not reference absolute machine paths
    (``/tmp``, ``/home``, ``/Users``, ``C:\\``) or sibling repository trees.
    An installed-only deployment has none of these; any such reference is a
    hidden assumption that breaks the standalone guarantee.
    """
    banned_fragments = ("/tmp/", "/home/", "/Users/", "C:\\")
    offenders: list[str] = []
    self_file = Path(__file__).resolve()
    for root in (_SRC_DIR, _TESTS_DIR):
        for p in _iter_py_files(root):
            if p.resolve() == self_file:
                continue
            for line_no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if any(fragment in line for fragment in banned_fragments):
                    offenders.append(f"{p}:{line_no}: {line.strip()}")
    assert offenders == [], (
        f"Machine-specific path(s) found in Core: {offenders}. "
        f"Tests should use tmp_path; production must never hardcode paths."
    )


def test_domain_downward_layering() -> None:
    """Asserts that domain layer does not import execution, study, or optimization."""
    domain_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../../src/fbf/core/domain")
    )
    forbidden_prefixes = (
        "fbf.core.execution",
        "fbf.core.study",
        "fbf.core.optimization",
        "cli",
        "fbf.cli",
    )
    for root, _, files in os.walk(domain_dir):
        for f in files:
            if f.endswith(".py"):
                p = os.path.join(root, f)
                with open(p, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=p)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            has_forbidden = any(
                                alias.name.startswith(pre) for pre in forbidden_prefixes
                            )
                            assert not has_forbidden, (
                                f"Domain layer upward import in {p}:{node.lineno}: {alias.name}"
                            )
                    elif isinstance(node, ast.ImportFrom):
                        mod = node.module or ""
                        assert not any(mod.startswith(pre) for pre in forbidden_prefixes), (
                            f"Domain layer upward import in {p}:{node.lineno}: {mod}"
                        )


def test_study_does_not_import_execution() -> None:
    """Execution runs what a study plans, so the opposite import would be a cycle."""
    for p in _iter_py_files(_SRC_DIR / "fbf" / "core" / "study"):
        for mod in _import_targets(p):
            assert not mod.startswith("fbf.core.execution"), f"{p}: {mod}"


def test_execution_optimization_isolation() -> None:
    """Asserts that execution layer never imports optimization."""
    exec_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../../src/fbf/core/execution")
    )
    for root, _, files in os.walk(exec_dir):
        for f in files:
            if f.endswith(".py"):
                p = os.path.join(root, f)
                with open(p, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read(), filename=p)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            assert not alias.name.startswith("fbf.core.optimization"), (
                                f"Execution imports optimization in {p}:{node.lineno}: {alias.name}"
                            )
                    elif isinstance(node, ast.ImportFrom):
                        mod = node.module or ""
                        assert not mod.startswith("fbf.core.optimization"), (
                            f"Execution imports optimization in {p}:{node.lineno}: {mod}"
                        )


def test_public_facade_symbols() -> None:
    """Validates public facade symbols exposed by fbf.core."""
    expected_symbols = {
        "AllocationPolicyType",
        "WithdrawalPolicyType",
        "GlidepathAllocationPolicy",
        "GlidepathCadence",
        "StudyConfiguration",
        "StudyDefinition",
        "StudyProvenance",
        "OpenStudy",
        "UnitOutcome",
        "CohortBatchResult",
        "CohortTrajectory",
        "CohortStartState",
        "cohort_start_states",
        "open_study",
        "split_cohorts",
        "run_cohort_batch",
        "run_trajectories",
        "combine_cohort_batches",
        "OutputMode",
        "MemoryEstimate",
        "WorkerPlan",
        "estimate_memory",
        "plan_workers",
        "build_study_plan",
        "count_configurations",
        "ExecutionOptions",
        "execute_study_plan",
        "execute_deterministic_trajectory",
        "ResearchExecutionResult",
        "run_study",
        "HighestRate",
        "highest_withdrawal_rates",
        "load_canonical_dataset",
        "build_prescribed_dataset",
        "CoreError",
        "__version__",
        "BuiltStudy",
        "CohortGenerator",
        "CohortSpecification",
        "ExperimentDefinition",
        "ParameterAxis",
        "ParameterConfiguration",
        "ParameterSweepEngine",
        "PlannedSimulationUnit",
        "ResearchPlan",
        "Profiler",
        "NoOpProfiler",
        "ExecutionProfiler",
        "ProfileReport",
        "NestedPhaseTiming",
        "EnhancedProfileReport",
        "CpuProfiler",
        "MemoryProfiler",
        "CompositeProfiler",
        "DeterministicTrajectory",
        "DeterministicResult",
    }
    actual_symbols = set(fbf.core.__all__)
    assert expected_symbols == actual_symbols, (
        f"Facade mismatch. Missing: {expected_symbols - actual_symbols}, "
        f"Unexpected: {actual_symbols - expected_symbols}"
    )


def test_legacy_mode_removed_from_public_api() -> None:
    """The obsolete global compatibility switch must not remain public."""
    for function in (fbf.core.load_canonical_dataset, prepare_ern_dataset):
        assert "legacy_mode" not in inspect.signature(function).parameters
    assert "legacy_mode" not in {
        field.name for field in fields(fbf.core.StudyConfiguration)
    }
    assert "legacy_mode" not in {
        field.name for field in fields(PreparedDatasetMetadata)
    }
    assert "legacy_mode" not in fbf.core.__all__


def test_execution_backend_selectors_removed() -> None:
    """Execution backend and strategy selectors are no longer public."""
    from fbf.core import execution

    for name in ("ExecutionBackend", "ExecutionStrategy"):
        assert name not in execution.__all__
        assert not hasattr(execution, name)


def test_legacy_reference_exports_removed_from_public_facade() -> None:
    """Legacy reference helpers are no longer part of the public execution API."""
    from fbf.core import execution

    for name in (
        "execute_reference",
        "expected_reference_report",
        "reference_month_work",
    ):
        assert name not in execution.__all__
        assert not hasattr(execution, name)


def test_legacy_reference_implementations_removed() -> None:
    """The Decimal reference engine and reporting are no longer importable."""
    import importlib

    for module in (
        "fbf.core.execution.reporting",
        "fbf.core.execution.strategies.reference",
        "fbf.core.execution.strategies.fast_path",
    ):
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module(module)


def test_simulation_executor_has_no_financial_domain_imports() -> None:
    """SimulationExecutor must not import financial-domain details.

    The executor is orchestration-only: it delegates to injected policies and
    must never import financial-domain implementation details (asset classes,
    market data, portfolio construction, policy implementations).
    """
    import fbf.core.execution.pipeline.executor as executor_mod

    forbidden_prefixes = (
        "fbf.core.domain.model",
        "fbf.core.domain.policies",
        "fbf.core.study",
    )

    for mod in (executor_mod,):
        assert mod.__file__ is not None
        source = Path(mod.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(mod.__file__))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not any(alias.name.startswith(p) for p in forbidden_prefixes), (
                        f"Financial-domain import in {mod.__name__}:{node.lineno}: {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert not any(module.startswith(p) for p in forbidden_prefixes), (
                    f"Financial-domain import in {mod.__name__}:{node.lineno}: {module}"
                )
