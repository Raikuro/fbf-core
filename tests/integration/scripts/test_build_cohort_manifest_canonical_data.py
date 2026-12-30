"""Canonical-data deterministic manifest regression test."""

from pathlib import Path

from tools.ern import build_cohort_manifest as manifest_builder


def test_manifest_output_is_deterministic() -> None:
    first = manifest_builder.build_manifest_file(Path("data/inputs/ern"))
    assert first == manifest_builder.build_manifest_file(Path("data/inputs/ern"))
