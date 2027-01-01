"""The hash that identifies the code of Core."""

from __future__ import annotations

from pathlib import Path

import fbf.core
from fbf.api.core_source import CORE_SOURCE_HASH, source_hash


def test_the_hash_changes_with_the_code_and_not_with_other_files(tmp_path: Path) -> None:
    (tmp_path / "inner").mkdir()
    module = tmp_path / "inner" / "kernel.py"
    module.write_text("RATE = 1\n")
    first = source_hash(tmp_path)

    (tmp_path / "inner" / "kernel.cpython-314.pyc").write_bytes(b"compiled")
    assert source_hash(tmp_path) == first

    module.write_text("RATE = 2\n")
    changed = source_hash(tmp_path)
    assert changed != first

    module.rename(tmp_path / "kernel.py")
    assert source_hash(tmp_path) not in (first, changed)


def test_the_hash_of_a_run_is_that_of_the_engine() -> None:
    package = Path(fbf.core.__file__).parent
    assert (package / "execution" / "strategies" / "numba_kernel.py").is_file()
    assert source_hash(package) == CORE_SOURCE_HASH
