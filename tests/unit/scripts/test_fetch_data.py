"""Tests for pinned research-data downloading without network access."""

from __future__ import annotations

import hashlib
import io
import subprocess
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import fetch_data


def _write_pins(root: Path, files: dict[str, bytes]) -> None:
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "VERSION").write_text("v1\n", encoding="utf-8")
    sums = "".join(
        f"{hashlib.sha256(contents).hexdigest()}  {name}\n"
        for name, contents in files.items()
    )
    (root / "data" / "SHA256SUMS").write_text(sums, encoding="utf-8")


def _archive(
    tmp_path: Path,
    files: dict[str, bytes],
    extra_members: tuple[tuple[str, bytes], ...] = (),
) -> Path:
    path = tmp_path / "research.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        members = [
            (f"fbf-data-1/{name}", contents) for name, contents in files.items()
        ]
        members.extend(extra_members)
        for name, contents in members:
            member = tarfile.TarInfo(name)
            member.size = len(contents)
            archive.addfile(member, io.BytesIO(contents))
    return path


def _pin_root(tmp_path: Path, files: dict[str, bytes]) -> Path:
    root = tmp_path / "checkout"
    root.mkdir()
    _write_pins(root, files)
    return root


def test_missing_files_are_downloaded_with_exact_bytes(tmp_path: Path) -> None:
    contents = b"exactly these bytes\n\x00"
    root = _pin_root(tmp_path, {"data/example.bin": contents})
    archive = _archive(tmp_path, {"data/example.bin": contents})

    changed = fetch_data.fetch(root, archive.as_uri())

    assert changed == [("data/example.bin", "missing")]
    assert (root / "data" / "example.bin").read_bytes() == contents
    assert (root / "data" / "example.bin").stat().st_mode & 0o777 == 0o644


def test_different_file_is_replaced_and_right_file_is_not_rewritten(
    tmp_path: Path,
) -> None:
    correct = b"correct"
    root = _pin_root(
        tmp_path, {"data/replace.bin": correct, "data/keep.bin": b"keep"}
    )
    (root / "data" / "replace.bin").write_bytes(b"wrong")
    keep = root / "data" / "keep.bin"
    keep.write_bytes(b"keep")
    original_time = keep.stat().st_mtime_ns
    archive = _archive(
        tmp_path, {"data/replace.bin": correct, "data/keep.bin": b"keep"}
    )

    changed = fetch_data.fetch(root, archive.as_uri())

    assert changed == [("data/replace.bin", "different")]
    assert (root / "data" / "replace.bin").read_bytes() == correct
    assert keep.stat().st_mtime_ns == original_time


def test_up_to_date_copy_does_not_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _pin_root(tmp_path, {"data/existing.bin": b"same"})
    (root / "data" / "existing.bin").write_bytes(b"same")
    monkeypatch.setattr(fetch_data, "_ROOT", root)
    monkeypatch.setattr(fetch_data, "_ARCHIVE_URL", "file:///missing/no-archive.tar.gz")
    monkeypatch.setattr(fetch_data, "newer_version", lambda _version: None)

    assert fetch_data.main([]) == 0


def test_wrong_archive_hash_writes_no_file_and_names_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _pin_root(tmp_path, {"data/right.bin": b"right", "data/missing.bin": b"expected"})
    archive = _archive(tmp_path, {"data/right.bin": b"right", "data/missing.bin": b"wrong"})
    monkeypatch.setattr(fetch_data, "_ROOT", root)
    monkeypatch.setattr(fetch_data, "_ARCHIVE_URL", archive.as_uri())

    assert fetch_data.main([]) == 1
    assert "data/missing.bin" in capsys.readouterr().err
    assert not (root / "data" / "missing.bin").exists()
    assert not (root / "data" / "right.bin").exists()


def test_archive_missing_pinned_file_writes_nothing_and_names_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _pin_root(tmp_path, {"data/right.bin": b"right", "data/missing.bin": b"expected"})
    archive = _archive(tmp_path, {"data/right.bin": b"right"})
    monkeypatch.setattr(fetch_data, "_ROOT", root)
    monkeypatch.setattr(fetch_data, "_ARCHIVE_URL", archive.as_uri())

    assert fetch_data.main([]) == 1
    assert "data/missing.bin" in capsys.readouterr().err
    assert not (root / "data" / "missing.bin").exists()
    assert not (root / "data" / "right.bin").exists()


def test_unpinned_and_traversal_archive_members_are_ignored(tmp_path: Path) -> None:
    correct = b"correct"
    root = _pin_root(tmp_path, {"data/pinned.bin": correct})
    archive_path = _archive(
        tmp_path,
        {"data/pinned.bin": correct},
        extra_members=(
            ("fbf-data-1/data/unpinned.bin", b"unwanted"),
            ("fbf-data-1/../escape.bin", b"unsafe"),
        ),
    )

    fetch_data.fetch(root, archive_path.as_uri())

    assert (root / "data" / "pinned.bin").read_bytes() == correct
    assert not (root / "data" / "unpinned.bin").exists()
    assert not (root.parent / "escape.bin").exists()


@pytest.mark.parametrize(
    ("contents", "existing", "expected_code", "expected_message"),
    [
        (b"right", None, 1, "missing: data/file.bin"),
        (b"right", b"wrong", 1, "different: data/file.bin"),
        (b"right", b"right", 0, "All pinned research data is correct at v1."),
    ],
)
def test_check_reports_missing_different_and_correct_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    contents: bytes,
    existing: bytes | None,
    expected_code: int,
    expected_message: str,
) -> None:
    root = _pin_root(tmp_path, {"data/file.bin": contents})
    if existing is not None:
        (root / "data" / "file.bin").write_bytes(existing)
    monkeypatch.setattr(fetch_data, "_ROOT", root)
    monkeypatch.setattr(
        fetch_data,
        "newer_version",
        lambda _version: pytest.fail("version lookup must not run in --check"),
    )

    assert fetch_data.main(["--check"]) == expected_code
    assert expected_message in capsys.readouterr().out


def test_newer_version_announcement_does_not_install_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _pin_root(tmp_path, {"data/file.bin": b"right"})
    (root / "data" / "file.bin").write_bytes(b"right")
    monkeypatch.setattr(fetch_data, "_ROOT", root)
    monkeypatch.setattr(fetch_data, "newer_version", lambda _version: "v2")

    assert fetch_data.main([]) == 0
    output = capsys.readouterr().out
    assert "v2 exists" in output
    assert "pinned to v1 in data/VERSION" in output
    assert (root / "data" / "VERSION").read_text(encoding="utf-8") == "v1\n"


def test_version_tags_are_compared_numerically_and_other_tags_ignored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result = SimpleNamespace(
        stdout=(
            "a refs/tags/v9\n"
            "b refs/tags/v10\n"
            "c refs/tags/v100-beta\n"
            "d refs/tags/latest\n"
        )
    )
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: result)

    assert fetch_data.newer_version("v9") == "v10"
    assert fetch_data.newer_version("v10") is None


def test_failed_version_lookup_does_not_fail_fetch_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _pin_root(tmp_path, {"data/file.bin": b"right"})
    (root / "data" / "file.bin").write_bytes(b"right")
    monkeypatch.setattr(fetch_data, "_ROOT", root)

    def fail_lookup(_version: str) -> str | None:
        raise fetch_data.VersionLookupError

    monkeypatch.setattr(fetch_data, "newer_version", fail_lookup)

    assert fetch_data.main([]) == 0
    assert "Could not check for a newer" in capsys.readouterr().out


def test_truncated_archive_exits_with_clear_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    contents = bytes(range(256)) * 200
    root = _pin_root(tmp_path, {"data/file.bin": contents})
    archive = _archive(tmp_path, {"data/file.bin": contents})
    archive.write_bytes(archive.read_bytes()[:-40])
    monkeypatch.setattr(fetch_data, "_ROOT", root)
    monkeypatch.setattr(fetch_data, "_ARCHIVE_URL", archive.as_uri())

    assert fetch_data.main([]) == 1
    assert "Unable to fetch research data" in capsys.readouterr().err
    assert not (root / "data" / "file.bin").exists()


def test_malformed_version_exits_with_clear_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _pin_root(tmp_path, {"data/file.bin": b"right"})
    (root / "data" / "file.bin").write_bytes(b"right")
    (root / "data" / "VERSION").write_text("bad\n", encoding="utf-8")
    monkeypatch.setattr(fetch_data, "_ROOT", root)

    assert fetch_data.main([]) == 1
    assert "data/VERSION must contain one version" in capsys.readouterr().err


def test_unreachable_archive_exits_with_clear_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _pin_root(tmp_path, {"data/file.bin": b"expected"})
    monkeypatch.setattr(fetch_data, "_ROOT", root)
    monkeypatch.setattr(
        fetch_data, "_ARCHIVE_URL", (tmp_path / "missing.tar.gz").as_uri()
    )

    assert fetch_data.main([]) == 1
    assert "Unable to fetch research data" in capsys.readouterr().err
