"""The built package runs in an isolated environment without the dev extra."""

from __future__ import annotations

import os
import shutil
import subprocess
import venv
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

_STUDY_SCRIPT = """
import importlib.metadata
import importlib.util
from datetime import date, timedelta
from decimal import Decimal

import fbf.core
import fbf.core.domain
import fbf.core.domain.model
import fbf.core.domain.policies
import fbf.core.execution
import fbf.core.optimization
import fbf.core.research
import fbf.core.study
from fbf.core.domain import (
    AssetClass,
    AllocationTarget,
    ConstantAllocationPolicy,
    Currency,
    Dataset,
    FixedRealWithdrawalPolicy,
    MarketSnapshot,
    Money,
)
from fbf.core.execution import DeterministicTrajectory, execute_deterministic_trajectory
from fbf.core.research import load_packaged_part3_configuration

assert importlib.util.find_spec("yaml") is None
requires = importlib.metadata.requires("fbf-core") or []
base_requires = [item for item in requires if 'extra ==' not in item]
assert any(item.startswith("numpy") for item in base_requires), base_requires
assert any(item.startswith("numba") for item in base_requires), base_requires
assert not any(item.startswith("pyyaml") for item in base_requires), base_requires
assert not any('extra == "numba"' in item for item in requires), requires

load_packaged_part3_configuration()
load_packaged_part3_configuration("part3_2016.json")

equity = AssetClass(id="equity", name="", description="")
bond = AssetClass(id="bond", name="", description="")
start = date(2020, 1, 1)
dataset = Dataset(
    snapshots=tuple(
        MarketSnapshot(
            date=start + timedelta(days=30 * month),
            index_levels={equity: Decimal(100), bond: Decimal(100)},
            inflation=Decimal(0),
            inflation_cumulative=Decimal(0),
            is_ath=True,
            is_underwater=False,
            running_ath=Decimal(100),
        )
        for month in range(13)
    ),
    frequency="monthly",
)
result = execute_deterministic_trajectory(
    DeterministicTrajectory(
        name="installed-package-smoke",
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        initial_allocation=AllocationTarget(
            weights={equity: Decimal("0.6"), bond: Decimal("0.4")}
        ),
        dataset=dataset,
        allocation_policy=ConstantAllocationPolicy(equity_allocation=Decimal("0.6")),
        withdrawal_policy=FixedRealWithdrawalPolicy(Decimal("0.04")),
        horizon_months=13,
        expense_ratio=Decimal(0),
    )
)
assert result.success
assert result.final_wealth.amount > 0
"""


def _isolated_env() -> dict[str, str]:
    env = os.environ.copy()
    for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        env.pop(name, None)
    return env


def _run(
    command: list[str], *, cwd: Path, env: dict[str, str], timeout: int = 600
) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    assert completed.returncode == 0, (
        f"Command failed: {command}\n"
        f"stdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}"
    )
    return completed


def test_built_package_runs_without_dev_extra(tmp_path: Path) -> None:
    """Install Core from a clean copy and run it in a fresh venv."""
    source = tmp_path / "source"
    source.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy2(_REPO_ROOT / name, source / name)
    shutil.copytree(_REPO_ROOT / "src", source / "src")

    venv_dir = tmp_path / "venv"
    venv.EnvBuilder(with_pip=True, system_site_packages=False).create(venv_dir)
    python = venv_dir / "bin" / "python"
    if not python.exists():
        python = venv_dir / "Scripts" / "python.exe"

    env = _isolated_env()
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    _run(
        [str(python), "-m", "pip", "install", "--no-input", str(source)],
        cwd=tmp_path,
        env=env,
    )
    script = tmp_path / "smoke.py"
    script.write_text(_STUDY_SCRIPT, encoding="utf-8")
    _run([str(python), "-I", str(script)], cwd=tmp_path, env=env)
