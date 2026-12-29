"""The repository credits the articles and never names the author's working files (D015)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]

# Written in pieces so that this file passes its own check.
_FORBIDDEN = re.compile(
    "|".join(
        (
            "swr[-_ ]" + "toolbox",
            "timing[-_ ]" + "leverage[-_ ]" + "calc",
            "d393e898a918e179d381768b187c8d5b" + "54f58050500190b9e69403321acdf2c6",
            "e0a0dbea11543809b2f2e8544cc84e21" + "a19e0ca864d8ef3664135b945bbcda38",
            "scr time " + "series",
            "asset " + "returns!",
            "return " + "data!",
            r"\bcalc" + "!",
        )
    ),
    re.IGNORECASE,
)


def _tracked_files() -> list[str]:
    try:
        result = subprocess.run(
            ["git", "ls-files", "-z"], cwd=_REPO_ROOT, check=True, capture_output=True
        )
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a Git checkout")
    return [name for name in result.stdout.decode().split("\0") if name]


def test_no_tracked_file_names_the_working_files() -> None:
    found: list[str] = []
    for name in _tracked_files():
        if _FORBIDDEN.search(name):
            found.append(name)
        path = _REPO_ROOT / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        found += [
            f"{name}:{number}"
            for number, line in enumerate(text.splitlines(), start=1)
            if _FORBIDDEN.search(line)
        ]
    assert not found, "\n".join(found)


@pytest.mark.parametrize(
    "text",
    ["SWR_" + "Toolbox_v2.0.xlsx", "Timing-" + "Leverage-Calc.xlsx", "Asset " + "Returns!Q"],
)
def test_the_check_recognizes_the_names(text: str) -> None:
    assert _FORBIDDEN.search(text)
