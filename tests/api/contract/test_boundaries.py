"""fbf-api uses only the public API of Core and never a client."""

import ast
from pathlib import Path

_SRC = Path(__file__).resolve().parents[3] / "src" / "fbf" / "api"
_ALLOWED_CORE = {
    "fbf.core",
    "fbf.core.domain",
    "fbf.core.domain.model",
    "fbf.core.domain.policies",
    "fbf.core.study",
    "fbf.core.execution",
}


def _imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: use absolute imports"
            modules.add(node.module or "")
    return modules


def test_only_public_core_modules_are_imported() -> None:
    sources = sorted(_SRC.rglob("*.py"))
    assert sources
    offenders = {
        f"{path.name}: {module}"
        for path in sources
        for module in _imported_modules(path)
        if module.startswith("fbf.")
        and not module.startswith("fbf.api")
        and module not in _ALLOWED_CORE
    }
    assert offenders == set()
