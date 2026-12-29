from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core.application.cohort_batches import open_study
from fbf.core.application.memory_estimate import OutputMode, estimate_memory
from fbf.core.domain.model.money import Currency, Money
from fbf.core.study.builder import StudyConfiguration, load_yaml
from fbf.core.study.definition import StudyDefinition
from tools import measure_memory

_STUDIES = Path("examples/studies")
_DATA_DIR = "data/inputs/ern"
_WEALTH = Money(Decimal("1000000"), Currency.EUR)
_FAMILIES: tuple[tuple[str, int, dict[str, str]], ...] = (
    ("ern_part19.yaml", 20_000, {}),
    ("ern_part49.yaml", 10_000, {}),
    (
        "ern_part49.yaml",
        10_000,
        {"allocation_policy_type": "BuyAndHoldAllocationPolicy"},
    ),
    ("ern_part52.yaml", 10_000, {}),
)


@pytest.mark.skipif(
    not Path("/proc/self/status").exists(),
    reason="peak resident memory is measured with VmHWM from procfs",
)
@pytest.mark.parametrize("study_name,summary_units,overrides", _FAMILIES)
@pytest.mark.parametrize(
    ("mode", "units"),
    ((OutputMode.SUMMARY.value, None), (OutputMode.MONTHLY.value, 300)),
)
def test_measured_batch_is_within_its_memory_estimate(
    study_name: str,
    summary_units: int,
    overrides: dict[str, str],
    mode: str,
    units: int | None,
) -> None:
    target_units = summary_units if units is None else units
    config = {"study": study_name, **overrides}
    estimate, measured = measure_memory.measure(config, mode, target_units)

    assert measured <= estimate.batch_bytes <= 1.5 * measured, (
        f"{study_name} {mode}: estimated {estimate.batch_bytes} bytes, "
        f"measured {measured} bytes"
    )


def test_every_shipped_study_can_be_estimated_in_both_modes() -> None:
    for path in sorted(_STUDIES.glob("*.yaml")):
        config = StudyConfiguration.from_yaml(load_yaml(path))
        study = open_study(StudyDefinition(config, _WEALTH), _DATA_DIR)

        summary = estimate_memory(study, OutputMode.SUMMARY)
        monthly = estimate_memory(study, OutputMode.MONTHLY)

        assert summary.units == monthly.units == (
            len(study.cohorts) * len(study.param_configs)
        )
        assert summary.batch_bytes > 0
        assert monthly.batch_bytes >= summary.batch_bytes
