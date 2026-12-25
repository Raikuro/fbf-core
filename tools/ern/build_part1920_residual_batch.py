#!/usr/bin/env python3
"""Build or verify the Part 19/20 residual-attribution comparison batch.

The output is a research-only evidence ledger.  It evaluates controlled
historical-cutoff, population, aggregation, projection, and return/CPI-vintage
coverage comparisons across all 46 historical Experiments A-D anchors while
leaving canonical data, production behaviour, anchors, thresholds, and
tolerances unchanged.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, cast

_TOOL_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TOOL_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from tests.support.ern.part1920_residual_batch import build_batch  # noqa: E402

_DEFAULT_JSON = (
    _REPO_ROOT
    / "tests"
    / "fixtures"
    / "ern"
    / "part1920_residual_attribution_batch.json"
)


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return (
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _print_summary(payload: dict[str, Any]) -> None:
    meta = cast(dict[str, Any], payload["meta"])
    controls = cast(dict[str, dict[str, Any]], payload["aggregate_controls"])
    print(
        f"baseline_counts={meta['baseline_counts']} "
        f"residual_anchors={len(cast(list[str], meta['residual_anchor_ids']))}"
    )
    for variant_id, control in controls.items():
        all_46 = cast(dict[str, Any], control["all_46"])
        residual_20 = cast(dict[str, Any], control["residual_20"])
        other_26 = cast(dict[str, Any], control["other_26"])
        print(
            f"{variant_id}: all46={all_46['classification_counts']} "
            f"changed={all_46['changed_anchors']} "
            f"residual20={residual_20['classification_counts']} "
            f"other26_changed={other_26['changed_anchors']}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=_DEFAULT_JSON)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    payload = build_batch()
    expected = _json_bytes(payload)
    _print_summary(payload)
    if args.write:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_bytes(expected)
        print(f"WROTE {args.json}")
        return 0
    if not args.json.is_file():
        print(f"MISSING json: {args.json}")
        return 1
    actual = args.json.read_bytes()
    if actual != expected:
        print(
            f"MISMATCH json: {args.json} "
            f"(committed={len(actual)} bytes, generated={len(expected)} bytes)"
        )
        return 1
    print(f"OK json: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
