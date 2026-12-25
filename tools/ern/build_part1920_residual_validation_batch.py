#!/usr/bin/env python3
"""Build or verify the Part 19/20 evidence-validation batch ledger.

The output is a research-only evidence record covering recovered CAPE
provenance, exact cohort membership counts, full/partial/non-responsive
residual-anchor reassessments, cohort-level decompositions, and unchanged
canonical constraints.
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

from tests.support.ern.part1920_residual_validation import (  # noqa: E402
    build_validation,
)

_DEFAULT_JSON = (
    _REPO_ROOT
    / "tests"
    / "fixtures"
    / "ern"
    / "part1920_residual_validation_batch.json"
)


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return (
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _print_summary(payload: dict[str, Any]) -> None:
    membership = cast(dict[str, Any], payload["membership_audit"])
    full = cast(list[dict[str, Any]], payload["full_anchor_reassessments"])
    partial = cast(list[dict[str, Any]], payload["partial_anchor_reassessments"])
    nonresponsive = cast(
        list[dict[str, Any]],
        payload["nonresponsive_anchor_reassessments"],
    )
    canonical = cast(dict[str, Any], membership["canonical"])
    recovered = cast(dict[str, Any], membership["recovered"])
    comparison = cast(dict[str, Any], membership["comparison"])
    print(
        "membership="
        f"window:{membership['cohort_window_count']} "
        f"canonical_high:{canonical['high_count']} "
        f"recovered_high:{recovered['high_count']} "
        f"canonical_only:{comparison['canonical_only_count']} "
        f"vintage_only:{comparison['vintage_only_count']} "
        f"symmetric_diff:{comparison['symmetric_difference_count']}"
    )
    closure_state = cast(
        dict[str, Any], payload["accepted_closure_state"]
    )
    constraints = cast(
        dict[str, Any], payload["unchanged_constraints"]
    )
    print(
        "assessments="
        f"historical_downgraded:{len(full)} "
        f"partial_unattributed:{len(partial)} "
        f"nonresponsive_unattributed:{len(nonresponsive)}"
    )
    print(
        "closure="
        f"accepted:{closure_state['accepted_closure']} "
        f"full_attributions:{closure_state['full_attribution_count']} "
        "accepted_unresolved_limitations:"
        f"{closure_state['accepted_unresolved_limitation_count']} "
        "todo_pending:"
        f"{constraints['todo_residual_attribution_item_pending']}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=_DEFAULT_JSON)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    payload = build_validation()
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
