#!/usr/bin/env python3
"""Build or verify the Part 19/20 residual closure-evidence ledger.

The output consolidates the frozen validation evidence, primary-source
methodology review, independent recomputation, and accepted disposition of all
twenty residual anchors as unattributed unresolved limitations. It is
research-only and records that the completed TODO item was removed.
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

from tests.support.ern.part1920_residual_closure import (  # noqa: E402
    build_closure,
)

_DEFAULT_JSON = (
    _REPO_ROOT
    / "tests"
    / "fixtures"
    / "ern"
    / "part1920_residual_closure_ledger.json"
)


def _json_bytes(payload: dict[str, Any]) -> bytes:
    return (
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _print_summary(payload: dict[str, Any]) -> None:
    summary = cast(dict[str, Any], payload["closure_summary"])
    categories = cast(dict[str, int], summary["category_counts"])
    print(
        "closure="
        f"anchors:{summary['residual_anchor_count']} "
        f"full:{summary['full_attribution_count']} "
        f"limitations:{summary['accepted_unresolved_limitation_count']} "
        f"categories:{categories}"
    )
    todo_review = cast(dict[str, Any], payload["todo_acceptance_review"])
    print(
        "todo="
        f"status:{todo_review['repository_status']} "
        f"retained:{todo_review['todo_item_retained']} "
        f"decision:{todo_review['decision_record']}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=_DEFAULT_JSON)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    payload = build_closure()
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
