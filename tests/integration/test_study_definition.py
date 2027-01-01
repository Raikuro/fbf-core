from __future__ import annotations

import shutil
from dataclasses import fields, is_dataclass, replace
from datetime import date
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any

import pytest

import fbf.core
from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import (
    ExecutionOptions,
    execute_study_plan,
    iter_execute_study_plan,
)
from fbf.core.study.builder import StudyConfiguration, build_study_plan
from fbf.core.study.definition import StudyDefinition
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml

STUDY_FILES = tuple(sorted(Path("examples/studies").glob("*.yaml")))
DATA_DIR = Path("data/inputs/ern")
WEALTH = Money(Decimal(1000000), Currency.EUR)


def _same_value(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if is_dataclass(left):
        return all(
            _same_value(getattr(left, field.name), getattr(right, field.name))
            for field in fields(left)
        )
    if isinstance(left, Enum):
        return bool(left == right)
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            _same_value(left[key], right[key]) for key in left
        )
    if isinstance(left, (tuple, list)):
        return len(left) == len(right) and all(
            _same_value(a, b) for a, b in zip(left, right, strict=True)
        )
    if hasattr(left, "__dict__") or any(
        "__slots__" in base.__dict__ for base in type(left).__mro__
    ):
        left_parameters: dict[str, Any] = dict(getattr(left, "__dict__", {}))
        right_parameters: dict[str, Any] = dict(getattr(right, "__dict__", {}))
        for base in type(left).__mro__:
            slots = base.__dict__.get("__slots__", ())
            if isinstance(slots, str):
                slots = (slots,)
            for name in slots:
                if name not in {"__weakref__", "__dict__"} and hasattr(left, name):
                    left_parameters[name] = getattr(left, name)
                    right_parameters[name] = getattr(right, name)
        return left_parameters.keys() == right_parameters.keys() and all(
            _same_value(left_parameters[name], right_parameters[name])
            for name in left_parameters
        )
    return bool(left == right)


def _plans_match(original: Any, rebuilt: Any) -> bool:
    return (
        len(original.plan.units) == len(rebuilt.plan.units)
        and all(
            all(
                _same_value(getattr(left, field.name), getattr(right, field.name))
                for field in fields(left)
            )
            for left, right in zip(
                original.plan.units, rebuilt.plan.units, strict=True
            )
        )
        and _same_value(original.cohorts, rebuilt.cohorts)
        and _same_value(original.param_configs, rebuilt.param_configs)
        and all(
            _same_value(
                getattr(original.experiment_definition, field.name),
                getattr(rebuilt.experiment_definition, field.name),
            )
            for field in fields(original.experiment_definition)
        )
    )


def _bounded_config(config: StudyConfiguration) -> StudyConfiguration:
    return replace(
        config,
        cohort_start_date=date(1871, 1, 1),
        cohort_end_date=date(1871, 2, 1),
    )


def test_every_example_study_definition_round_trips_and_rebuilds() -> None:
    for path in STUDY_FILES:
        config = _bounded_config(StudyConfiguration.from_mapping(load_yaml(path)))
        definition = StudyDefinition(config, WEALTH)
        restored = StudyDefinition.from_text(definition.to_text())
        original = build_study_plan(config, str(DATA_DIR), WEALTH, files=article_files())
        rebuilt = restored.build(str(DATA_DIR), files=article_files())

        assert len(original.cohorts) > 1, f"Too few cohorts for {path.name}"
        assert restored == definition, f"Definition round-trip failed for {path.name}"
        assert original.definition == definition, (
            f"Builder omitted definition for {path.name}"
        )
        assert _plans_match(original, rebuilt), (
            f"Rebuilt plan differs for {path.name}"
        )


def _copy_source_csvs(destination: Path) -> None:
    destination.mkdir()
    for path in DATA_DIR.glob("*.csv"):
        shutil.copy2(path, destination / path.name)


def test_a_study_with_a_dataset_of_the_caller_has_no_identity() -> None:
    config = _bounded_config(
        StudyConfiguration.from_mapping(load_yaml(Path("examples/studies/ern_part2.yaml")))
    )
    original = build_study_plan(config, str(DATA_DIR), WEALTH)
    injected = build_study_plan(
        config,
        str(DATA_DIR),
        WEALTH,
        dataset=original.plan.experiment_definition.dataset,
    )
    assert injected.definition is None
    assert injected.provenance is None


@pytest.mark.parametrize(
    ("study", "unread"), [("ern_part2.yaml", {"ffr.csv"}), ("ern_part52.yaml", set())]
)
def test_changes_of_the_files_that_a_study_reads_affect_only_data_hash(
    tmp_path: Path, study: str, unread: set[str]
) -> None:
    config = _bounded_config(
        StudyConfiguration.from_mapping(load_yaml(Path("examples/studies") / study))
    )
    definition = StudyDefinition(config, WEALTH)
    original = definition.build(str(DATA_DIR))
    assert original.provenance is not None
    assert original.dataset_metadata is not None
    assert original.provenance.core_version == fbf.core.__version__
    source_names = tuple(name for name, _ in original.dataset_metadata.source_sha256)

    for name in source_names:
        changed_dir = tmp_path / name.removesuffix(".csv")
        _copy_source_csvs(changed_dir)
        with (changed_dir / name).open("a", encoding="utf-8", newline="") as target:
            target.write("\n")
        changed = definition.build(str(changed_dir))
        assert changed.provenance is not None
        same = changed.provenance.data_hash == original.provenance.data_hash
        assert same is (name in unread), name
        assert changed.provenance.definition_hash == original.provenance.definition_hash


def test_execution_results_and_slices_carry_study_provenance() -> None:
    config = replace(
        StudyConfiguration.from_mapping(load_yaml(Path("examples/studies/ern_part2.yaml"))),
        horizon_years=(1,),
        cohort_horizon_years=1,
        cohort_start_date=date(1871, 1, 1),
        cohort_end_date=date(1871, 2, 1),
    )
    built = build_study_plan(config, str(DATA_DIR), WEALTH)
    assert built.provenance is not None

    full = execute_study_plan(built)
    summary = execute_study_plan(built, ExecutionOptions(summary_only=True))
    assert full.provenance == built.provenance
    assert summary.provenance == built.provenance
    chunks = tuple(
        iter_execute_study_plan(
            built,
            ExecutionOptions(summary_only=True),
            max_units_per_slice=1,
        )
    )
    assert len(chunks) > 1
    assert all(chunk.result.provenance == built.provenance for chunk in chunks)

    filtered = build_study_plan(
        config,
        str(DATA_DIR),
        WEALTH,
        cohort_filter=lambda cohort: cohort == built.cohorts[0],
    )
    assert filtered.definition is None
    assert filtered.provenance is None
