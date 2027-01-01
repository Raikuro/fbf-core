"""What is stored of a study is what Core gave."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from fbf.api.queue import claim_batch, save_batch
from fbf.api.runs import (
    create_run,
    get_cohorts,
    get_configurations,
    get_definition,
    get_run,
    open_run_study,
)
from fbf.api.settings import Settings
from fbf.core import estimate_memory, run_cohort_batch
from fbf.core.domain import Currency, Money
from tests.api.support import (
    STUDIES,
    expected_outcomes,
    saved_outcomes,
    small_study,
    store_study_files,
)


@pytest.mark.parametrize("name", sorted(path.name for path in STUDIES.glob("*.yaml")))
def test_every_shipped_study_is_read_as_it_was_stored(
    connection: psycopg.Connection, settings: Settings, name: str
) -> None:
    study = small_study(name, last=date(1929, 2, 1))
    store_study_files(connection, study)
    run = create_run(connection, study, settings)
    batch = claim_batch(connection, run.uuid, run.uuid)
    assert batch is not None
    save_batch(connection, batch, run_cohort_batch(study, batch.cohorts))

    assert get_run(connection, run.uuid).state == "completed"
    assert saved_outcomes(connection, run) == expected_outcomes(study)

    assert run.estimate == estimate_memory(study)
    assert run.study_name == study.definition.config.name
    assert (run.definition_hash, run.data_hash, run.core_version) == (
        study.provenance.definition_hash,
        study.provenance.data_hash,
        study.provenance.core_version,
    )
    assert get_definition(connection, run.uuid) == study.definition
    assert open_run_study(connection, run.uuid, settings.data_dir).provenance == study.provenance
    assert get_cohorts(connection, run.uuid) == tuple(
        cohort.start_date for cohort in study.cohorts
    )
    assert get_configurations(connection, run.uuid) == tuple(
        {
            parameter: str(value) if isinstance(value, float) else value
            for parameter, value in configuration.items()
        }
        for configuration in study.param_configs
    )


def test_values_that_no_shipped_study_gives_are_stored_too(
    connection: psycopg.Connection, settings: Settings
) -> None:
    study = small_study(last=date(1928, 12, 1))
    run = create_run(connection, study, settings)
    batch = claim_batch(connection, run.uuid, run.uuid)
    assert batch is not None
    result = run_cohort_batch(study, batch.cohorts)
    first = replace(
        result.outcomes[0],
        success=False,
        failure_month=359,
        max_drawdown=None,
        final_wealth=Money(Decimal("-1234567890123456.7890123456789012345"), Currency.EUR),
    )
    outcomes = (first, *result.outcomes[1:])
    save_batch(connection, batch, replace(result, outcomes=outcomes))

    assert saved_outcomes(connection, run) == outcomes
