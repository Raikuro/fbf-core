"""The conditions on the market at the start, and the cohorts that they choose."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fbf.api.start_states import (
    MalformedCondition,
    NoCohortMatches,
    choose_cohorts,
    parse_condition,
    parse_conditions,
)

_CAPES = [Decimal("14.9"), Decimal(20), Decimal("20.000000000000000000000001"), None]
_DRAWDOWNS = [Decimal(0), Decimal("0.1"), Decimal("0.1000000000000000000000001"), Decimal("0.5")]


@pytest.mark.parametrize(
    ("conditions", "chosen"),
    [
        (["cape<20"], [0]),
        (["cape<=20"], [0, 1]),
        (["cape>20"], [2]),
        (["cape>=20"], [1, 2]),
        (["cape=20.0"], [1]),
        (["cape=none"], [3]),
        (["cape>=0"], [0, 1, 2]),
        (["drawdown=0"], [0]),
        (["drawdown<=0.1"], [0, 1]),
        (["drawdown>0.1"], [2, 3]),
        (["drawdown>=.5"], [3]),
        (["drawdown < 1e-1"], [0]),
        (["cape  >=  20", "drawdown<=0.1"], [1]),
        (["cape>10", "cape<=20"], [0, 1]),
    ],
)
def test_the_cohorts_that_meet_every_condition(
    conditions: list[str], chosen: list[int]
) -> None:
    assert choose_cohorts(parse_conditions(conditions), _CAPES, _DRAWDOWNS) == chosen


def test_no_cohort_matches_and_the_message_has_the_conditions() -> None:
    conditions = parse_conditions(["cape=none", "drawdown<0.1"])
    with pytest.raises(NoCohortMatches, match=r"matches cape=none and drawdown<0\.1"):
        choose_cohorts(conditions, _CAPES, _DRAWDOWNS)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "cape",
        "cape>",
        ">20",
        "CAPE>20",
        "pe>20",
        "cape>>20",
        "cape=>20",
        "cape==20",
        "cape!=20",
        "cape>-1",
        "cape>+1",
        "cape>-0",
        "cape>NaN",
        "cape>inf",
        "cape>Infinity",
        "cape>1_0",
        "cape>1,5",
        "cape>20%",
        "cape>\u0662\u0660",
        "cape>1e1000000000000000000000",
        "cape>20 ",
        " cape>20",
        "cape>none",
        "cape>=none",
        "cape=None",
        "drawdown=none",
        "cape>10 and cape<20",
        "cape>20\n",
    ],
)
def test_a_malformed_condition_is_refused(text: str) -> None:
    with pytest.raises(MalformedCondition, match="is not a condition"):
        parse_condition(text)
