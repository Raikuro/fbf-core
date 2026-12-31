#!/usr/bin/env python3
"""Regenerate or verify the Part 20 market-first counterfactual artifact.

The experiment is sensitivity evidence only.  It evaluates the 46 historical
Part 19/20 Experiments A-D anchors under the withdrawal-first recurrence
``V <- (V - C) * g`` and the market-first recurrence ``V <- V * g - C``.

The committed artifact consists of:

* a JSON metadata/per-anchor result file, and
* a deterministic gzip CSV with one raw row per anchor/cohort pair.

``--write`` regenerates both files.  ``--check`` recomputes them and compares
the bytes without modifying the repository.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

_TOOL_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TOOL_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from fbf.core.datasets import load_canonical_dataset  # noqa: E402
from fbf.core.research.part20_audit_spec import (  # noqa: E402
    load_part20_audit_spec,
)
from fbf.core.research.part20_planner import (  # noqa: E402
    Part20ExecutionContext,
)
from tests.support.ern.part20_market_first_counterfactual import (  # noqa: E402
    CounterfactualArtifact,
    artifact_to_dict,
    build_artifact,
    compute_provenance,
    load_selectors,
    serialize_cohorts_csv,
)
from tests.support.ern.verified_manifest import (  # noqa: E402
    verified_manifest_path,
)

_DEFAULT_DATA_DIR = _REPO_ROOT / "data" / "inputs" / "ern"
_DEFAULT_CANONICAL_FIXTURE = (
    _REPO_ROOT / "tests" / "fixtures" / "ern_part20_e2e_audit.yaml"
)
_DEFAULT_SELECTORS = (
    _REPO_ROOT
    / "tests"
    / "fixtures"
    / "ern"
    / "part20_market_first_counterfactual_anchors.yaml"
)
_DEFAULT_JSON = (
    _REPO_ROOT
    / "tests"
    / "fixtures"
    / "ern"
    / "part20_market_first_counterfactual.json"
)
_DEFAULT_COHORTS = (
    _REPO_ROOT
    / "tests"
    / "fixtures"
    / "ern"
    / "part20_market_first_counterfactual_cohorts.csv.gz"
)


def _json_bytes(artifact: CounterfactualArtifact, cohorts_sha256: str) -> bytes:
    payload = artifact_to_dict(artifact, cohorts_sha256)
    return (
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _run(
    *,
    data_dir: Path,
    manifest_path: Path,
    canonical_fixture_path: Path,
    selector_fixture_path: Path,
) -> tuple[CounterfactualArtifact, bytes, bytes]:
    trajectory = load_canonical_dataset(data_dir)
    ctx = Part20ExecutionContext.create(manifest_path, trajectory)
    spec = load_part20_audit_spec(
        yaml.safe_load(canonical_fixture_path.read_text(encoding="utf-8"))
    )
    selectors = load_selectors(selector_fixture_path)
    try:
        dataset_label = str(data_dir.resolve().relative_to(_REPO_ROOT))
    except ValueError:
        dataset_label = data_dir.name
    provenance = compute_provenance(
        data_dir=data_dir,
        dataset_label=dataset_label,
        manifest_path=manifest_path,
        canonical_fixture_path=canonical_fixture_path,
        selector_fixture_path=selector_fixture_path,
        ctx=ctx,
    )
    artifact = build_artifact(ctx, selectors, spec, provenance)
    cohorts_bytes = serialize_cohorts_csv(artifact.anchors)
    cohorts_sha256 = hashlib.sha256(cohorts_bytes).hexdigest()
    return artifact, _json_bytes(artifact, cohorts_sha256), cohorts_bytes


def _print_summary(artifact: CounterfactualArtifact) -> None:
    summary = artifact.summary
    baseline = "/".join(
        str(summary.baseline_counts[kind])
        for kind in ("REPRODUCED", "EXPLAINED DIFFERENCE", "UNEXPLAINED DIFFERENCE")
    )
    market = "/".join(
        str(summary.market_first_counts[kind])
        for kind in ("REPRODUCED", "EXPLAINED DIFFERENCE", "UNEXPLAINED DIFFERENCE")
    )
    print(
        f"anchors={summary.total_anchors} "
        f"baseline={baseline} market_first={market} "
        f"changed={summary.changed_anchors} "
        f"improvements={summary.improvements} "
        f"worsenings={summary.worsenings}"
    )
    print(
        "experiment_c_abs_error="
        f"{summary.experiment_c_abs_error['baseline']} -> "
        f"{summary.experiment_c_abs_error['market_first']} "
        f"changes={summary.experiment_c_changes}"
    )


def _compare(path: Path, expected: bytes, label: str) -> bool:
    if not path.is_file():
        print(f"MISSING {label}: {path}")
        return False
    actual = path.read_bytes()
    if actual == expected:
        print(f"OK {label}: {path}")
        return True
    print(
        f"MISMATCH {label}: {path} "
        f"(committed={len(actual)} bytes, generated={len(expected)} bytes)"
    )
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=_DEFAULT_DATA_DIR)
    parser.add_argument(
        "--manifest",
        type=Path,
        help="Use this manifest instead of the verified temporary manifest",
    )
    parser.add_argument(
        "--canonical-fixture",
        type=Path,
        default=_DEFAULT_CANONICAL_FIXTURE,
    )
    parser.add_argument("--selectors", type=Path, default=_DEFAULT_SELECTORS)
    parser.add_argument("--json", type=Path, default=_DEFAULT_JSON)
    parser.add_argument("--cohorts", type=Path, default=_DEFAULT_COHORTS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    manifest_path = args.manifest or verified_manifest_path()
    artifact, json_bytes, cohorts_bytes = _run(
        data_dir=args.data_dir,
        manifest_path=manifest_path,
        canonical_fixture_path=args.canonical_fixture,
        selector_fixture_path=args.selectors,
    )
    _print_summary(artifact)

    if args.write:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_bytes(json_bytes)
        args.cohorts.parent.mkdir(parents=True, exist_ok=True)
        args.cohorts.write_bytes(cohorts_bytes)
        print(f"WROTE {args.json}")
        print(f"WROTE {args.cohorts}")
        return 0

    checks = [
        _compare(args.json, json_bytes, "json"),
        _compare(args.cohorts, cohorts_bytes, "cohorts"),
    ]
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
