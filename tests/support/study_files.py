"""The data files that the studies of the articles name."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from tools import fetch_data

_ROOT = Path(__file__).resolve().parents[2]
_ARTICLES = "data/inputs/articles/"


@lru_cache
def _hashes() -> dict[str, str]:
    return fetch_data.pinned_hashes(_ROOT)


def file_hash(path: Path) -> str:
    """Return the pinned hash of a data file, which needs no data."""
    return _hashes()[path.resolve().relative_to(_ROOT).as_posix()]


@lru_cache
def article_files() -> dict[str, bytes]:
    """Return the files of every article by their hashes, as a caller of the engine gives them."""
    return {
        digest: (_ROOT / name).read_bytes()
        for name, digest in _hashes().items()
        if name.startswith(_ARTICLES) and name.endswith(".csv")
    }
