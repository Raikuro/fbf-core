#!/usr/bin/env python3
"""Compare estimated and measured peak memory for one cohort batch."""

from __future__ import annotations

import argparse
import base64
import json
import os
import pickle
import subprocess
import sys
import tempfile
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

_REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(_REPO_ROOT), str(_REPO_ROOT / "src")]
_STUDIES = _REPO_ROOT / "examples" / "studies"
_DATA_DIR = _REPO_ROOT / "data" / "inputs" / "ern"


def _config_payload(config: str | dict[str, Any]) -> dict[str, Any]:
    if isinstance(config, str):
        return {"study": config}
    if "study" not in config:
        raise ValueError("config must include a study name")
    return config


def _study_file(name: str) -> Path:
    filename = name if name.endswith(".yaml") else f"{name}.yaml"
    path = _STUDIES / filename
    if path.parent != _STUDIES or not path.is_file():
        raise ValueError(f"unknown shipped study: {name!r}")
    return path


def _peak_bytes() -> int:
    for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) * 1024
    raise RuntimeError("VmHWM was not present in /proc/self/status")


def _measure_here(config: dict[str, Any], mode: str, units: int) -> dict[str, Any]:
    from fbf.core.application.cohort_batches import (
        open_study,
        run_cohort_batch,
        split_cohorts,
    )
    from fbf.core.application.memory_estimate import OutputMode, estimate_memory
    from fbf.core.domain.model.money import Currency, Money
    from fbf.core.execution import ExecutionOptions, execute_study_plan
    from fbf.core.study.builder import build_cohort_plan
    from fbf.core.study.configuration import StudyConfiguration
    from fbf.core.study.definition import StudyDefinition

    study_path = _study_file(config["study"])
    study_config = StudyConfiguration.from_mapping(
        yaml.safe_load(study_path.read_text(encoding="utf-8"))
    )
    overrides = {key: value for key, value in config.items() if key != "study"}
    if overrides:
        study_config = replace(study_config, **overrides)
    definition = StudyDefinition(
        config=study_config,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
    )
    study = open_study(definition, str(_DATA_DIR))
    output_mode = OutputMode(mode)
    estimate = estimate_memory(study, output_mode, max_units=units)
    batch = split_cohorts(study, max_units=units)[0]
    result: object
    if output_mode is OutputMode.SUMMARY:
        result = run_cohort_batch(study, batch)
    else:
        plan = build_cohort_plan(
            study.definition, study.inputs, study.cohorts[batch.start : batch.stop]
        )
        result = execute_study_plan(
            plan,
            ExecutionOptions(materialize_timeline=True, max_materialized_units=None),
        )
    return {"estimate": asdict(estimate), "measured_bytes": _peak_bytes(), "result": result}


def measure(
    config: str | dict[str, Any], mode: str, units: int
) -> tuple[Any, int]:
    """Run one measured batch in a new process with an empty Numba cache.

    The empty cache ensures every measurement includes compiling the kernels
    covered by the estimate.
    """
    # Pickle, because the overrides may hold decimals and other values of the configuration.
    payload = pickle.dumps({"config": _config_payload(config), "mode": mode, "units": units})
    with tempfile.TemporaryDirectory() as cache_dir:
        environment = {**os.environ, "NUMBA_CACHE_DIR": cache_dir}
        completed = subprocess.run(
            [sys.executable, __file__, "--probe", base64.b64encode(payload).decode()],
            check=True,
            stdout=subprocess.PIPE,
            text=True,
            env=environment,
        )
    from fbf.core.application.memory_estimate import MemoryEstimate

    report = json.loads(completed.stdout)
    return MemoryEstimate(**report["estimate"]), report["measured_bytes"]


def _format_table(rows: list[tuple[str, str, int, float, float, float]]) -> str:
    lines = [
        "| Study | Mode | Simulations | Estimated MiB | Measured MiB | Error % |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    lines.extend(
        f"| {study} | {mode} | {units} | {estimate:.1f} | {measured:.1f} | {error:+.1f}% |"
        for study, mode, units, estimate, measured, error in rows
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", action="append", help="study name; defaults to all shipped")
    parser.add_argument("--units", type=int, help="target simulations per batch")
    parser.add_argument("--whole", action="store_true", help="run all cohorts in SUMMARY mode")
    parser.add_argument("--probe", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.probe:
        request = pickle.loads(base64.b64decode(args.probe))
        report = _measure_here(request["config"], request["mode"], request["units"])
        print(json.dumps({key: value for key, value in report.items() if key != "result"}))
        return 0
    if args.units is not None and args.units <= 0:
        parser.error("--units must be positive")
    names = args.study or [path.name for path in sorted(_STUDIES.glob("*.yaml"))]
    modes = ("summary",) if args.whole else ("summary", "monthly")
    rows = []
    for name in names:
        for mode in modes:
            default_units = 20_000 if mode == "summary" else 500
            target = sys.maxsize if args.whole else args.units or default_units
            estimate, measured = measure(name, mode, target)
            rows.append(
                (
                    name,
                    mode,
                    estimate.batch_units,
                    estimate.batch_bytes / 2**20,
                    measured / 2**20,
                    (estimate.batch_bytes / measured - 1) * 100,
                )
            )
    print(_format_table(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
