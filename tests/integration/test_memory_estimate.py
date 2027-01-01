from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core.application.cohort_batches import open_study
from fbf.core.application.memory_estimate import OutputMode, estimate_memory
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.study.builder import StudyConfiguration
from fbf.core.study.definition import StudyDefinition
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml
from tools import measure_memory

_STUDIES = Path("examples/studies")
_DATA_DIR = "data/inputs/ern"
_WEALTH = Money(Decimal(1000000), Currency.EUR)
_ON_TRACK = OnTrackRule(Decimal("0.04"), Decimal("0.01"), Decimal("0.25"))
_FAMILIES: tuple[tuple[str, int, dict[str, Any]], ...] = (
    ("ern_part19.yaml", 20_000, {}),
    ("ern_part49.yaml", 10_000, {}),
    (
        "ern_part49.yaml",
        10_000,
        {"allocation_policy_type": "BuyAndHoldAllocationPolicy"},
    ),
    ("ern_part52.yaml", 10_000, {}),
    ("ern_part42.yaml", 20_000, {}),
    # Combinations that no shipped study has, and that hold other monthly series.
    (
        "ern_part2.yaml",
        20_000,
        {
            "withdrawal_policy_type": "Part52WithdrawalPolicy",
            "ffr_spread": Decimal("0.005"),
            "horizon_years": (60,),
            "allocation_policy_values": (Decimal("0.75"),),
            "withdrawal_policy_values": (Decimal("0.04"),),
            "final_value_target_values": None,
        },
    ),
    (
        "ern_part52.yaml",
        10_000,
        {
            "ffr_spread": None,
            "debt_interest_rate_values": (Decimal(0), Decimal("0.015"), Decimal("0.03")),
        },
    ),
    (
        "ern_part52.yaml",
        5_000,
        {
            "debt_on_track": _ON_TRACK,
            "debt_drawdown_threshold_values": None,
            "horizon_years": (30, 40, 50, 60),
            "allocation_policy_values": tuple(Decimal(i) / 10 for i in range(11)),
        },
    ),
)


@pytest.mark.skipif(
    not Path("/proc/self/status").exists(),
    reason="peak resident memory is measured with VmHWM from procfs",
)
@pytest.mark.parametrize(("study_name", "summary_units", "overrides"), _FAMILIES)
@pytest.mark.parametrize(
    ("mode", "units"),
    [(OutputMode.SUMMARY.value, None), (OutputMode.MONTHLY.value, 300)],
)
def test_measured_batch_is_within_its_memory_estimate(
    study_name: str,
    summary_units: int,
    overrides: dict[str, Any],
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
        config = StudyConfiguration.from_mapping(load_yaml(path))
        study = open_study(
            StudyDefinition(config, _WEALTH), _DATA_DIR, files=article_files()
        )

        summary = estimate_memory(study, OutputMode.SUMMARY)
        monthly = estimate_memory(study, OutputMode.MONTHLY)

        assert summary.units == monthly.units == (
            len(study.cohorts) * len(study.param_configs)
        )
        assert summary.batch_bytes > 0
        assert monthly.batch_bytes >= summary.batch_bytes
