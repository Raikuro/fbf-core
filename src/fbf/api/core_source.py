"""Identity of the code of Core that this process runs.

The version does not change during development, so it does not say whether two processes run the
same code (D057).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import fbf.core


def source_hash(package: Path) -> str:
    """Return the SHA-256 of the names and contents of the Python files of a package."""
    digest = hashlib.sha256()
    for path in sorted(package.rglob("*.py")):
        name = path.relative_to(package).as_posix()
        content = hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(f"{name}\0{content}\n".encode())
    return digest.hexdigest()


# Calculated when the process starts, because a later change of the files does not change the code
# that it has already imported.
CORE_SOURCE_HASH = source_hash(Path(fbf.core.__file__).parent)
