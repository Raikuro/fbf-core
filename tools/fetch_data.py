"""Fetch the research data version pinned by this checkout."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zlib
from pathlib import Path
from typing import IO

_REPOSITORY = "https://github.com/Raikuro/fbf-data"
_ARCHIVE_URL = f"{_REPOSITORY}/archive/refs/tags/{{version}}.tar.gz"
_VERSION_PATTERN = re.compile(r"v([1-9][0-9]*)\Z")
_HASH_LINE_PATTERN = re.compile(r"([0-9a-f]{64})  (.+)\Z")


class DataArchiveError(ValueError):
    """The downloaded archive does not match the pinned research data."""


class VersionLookupError(RuntimeError):
    """The published data tags could not be checked."""


def pinned_version(root: Path) -> str:
    """Return the single version pin in ``data/VERSION``."""
    lines = (root / "data" / "VERSION").read_text(encoding="utf-8").splitlines()
    if len(lines) != 1 or _VERSION_PATTERN.fullmatch(lines[0]) is None:
        raise ValueError("data/VERSION must contain one version such as v1")
    return lines[0]


def pinned_hashes(root: Path) -> dict[str, str]:
    """Read the SHA-256 pins, keyed by their repository-relative paths."""
    result: dict[str, str] = {}
    sums_path = root / "data" / "SHA256SUMS"
    for number, line in enumerate(sums_path.read_text(encoding="utf-8").splitlines(), 1):
        match = _HASH_LINE_PATTERN.fullmatch(line)
        if match is None:
            raise ValueError(f"{sums_path}: malformed sha256sum line {number}")
        digest, name = match.groups()
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or name in result:
            raise ValueError(f"{sums_path}: invalid or duplicate path on line {number}")
        result[name] = digest
    return result


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def data_problems(root: Path) -> list[str]:
    """List pinned files that are missing or differ from their expected hash."""
    problems: list[str] = []
    for name, expected in pinned_hashes(root).items():
        path = root / name
        if not path.is_file():
            problems.append(f"missing: {name}")
        elif _file_hash(path) != expected:
            problems.append(f"different: {name}")
    return problems


def _archive_files(archive: bytes, hashes: dict[str, str]) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as tar:
        for member in tar.getmembers():
            parts = member.name.split("/")
            if (
                len(parts) < 2
                or not parts[0]
                or any(part in ("", ".", "..") for part in parts)
                or not member.isfile()
            ):
                continue
            name = "/".join(parts[1:])
            if name not in hashes:
                continue
            if name in files:
                raise DataArchiveError(f"duplicate archive member: {name}")
            source: IO[bytes] | None = tar.extractfile(member)
            if source is None:
                raise DataArchiveError(f"could not read archive member: {name}")
            with source:
                files[name] = source.read()

    for name, expected in hashes.items():
        if name not in files:
            raise DataArchiveError(f"archive is missing pinned file: {name}")
        actual = hashlib.sha256(files[name]).hexdigest()
        if actual != expected:
            raise DataArchiveError(f"archive hash differs for pinned file: {name}")
    return files


def _replace_file(path: Path, contents: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}."
    )
    try:
        with os.fdopen(descriptor, "wb") as temporary_file:
            temporary_file.write(contents)
        os.chmod(temporary_name, 0o644)  # mkstemp gives 0600
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def fetch(root: Path, archive_url: str) -> list[tuple[str, str]]:
    """Verify an archive in memory, then replace only files that need repair."""
    hashes = pinned_hashes(root)
    with urllib.request.urlopen(archive_url, timeout=30) as response:
        archive = response.read()
    files = _archive_files(archive, hashes)

    changed: list[tuple[str, str]] = []
    for name in files:
        path = root / name
        if path.is_file() and _file_hash(path) == hashes[name]:
            continue
        status = "missing" if not path.is_file() else "different"
        changed.append((name, status))

    for name, _status in changed:
        _replace_file(root / name, files[name])
    return changed


def newer_version(current_version: str) -> str | None:
    """Return the newest published integer tag if it is newer than the pin."""
    match = _VERSION_PATTERN.fullmatch(current_version)
    if match is None:
        raise ValueError(f"invalid pinned version: {current_version}")
    current_number = int(match.group(1))
    try:
        result = subprocess.run(
            ["git", "ls-remote", "--tags", "--refs", _REPOSITORY],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise VersionLookupError from error

    published: list[tuple[int, str]] = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) != 2 or not fields[1].startswith("refs/tags/"):
            continue
        tag = fields[1].removeprefix("refs/tags/")
        tag_match = _VERSION_PATTERN.fullmatch(tag)
        if tag_match is not None:
            published.append((int(tag_match.group(1)), tag))
    if not published:
        return None
    latest_number, latest_tag = max(published)
    return latest_tag if latest_number > current_number else None


def _announce_newer_version(version: str) -> None:
    print(
        f"Research data {version} exists; this checkout is pinned to "
        f"{pinned_version(_ROOT)} in data/VERSION. Update the pin and hashes "
        "together with the expected test values."
    )


_ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    """Run the fetch or offline integrity check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check files without network access")
    arguments = parser.parse_args(argv)
    try:
        problems = data_problems(_ROOT)
        if arguments.check:
            if problems:
                print("\n".join(problems))
                return 1
            print(f"All pinned research data is correct at {pinned_version(_ROOT)}.")
            return 0

        version = pinned_version(_ROOT)
        if problems:
            changed = fetch(_ROOT, _ARCHIVE_URL.format(version=version))
            for name, status in changed:
                action = "Downloaded" if status == "missing" else "Replaced"
                print(f"{action} {status} file: {name}")
        else:
            print(f"Research data is up to date at {version}.")

        try:
            newer = newer_version(version)
        except VersionLookupError:
            print("Could not check for a newer research data version.")
        else:
            if newer is not None:
                _announce_newer_version(newer)
        return 0
    except (
        OSError, EOFError, zlib.error, http.client.HTTPException, tarfile.TarError, DataArchiveError
    ) as error:
        print(f"Unable to fetch research data: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
