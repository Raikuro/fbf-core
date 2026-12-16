"""Deterministic optimizer tests for the recovered Part 52 workbook problem."""

from __future__ import annotations

import ast
import copy
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from tests.support.ern import (
    part52_workbook_formula as formula,
    part52_workbook_optimizer as optimizer,
)

_ACTIVE_WR_TOLERANCE = Decimal("1e-6")
_ACTIVE_BORROW_TOLERANCE = Decimal("1e-6")
_MONTHLY_CONSUMPTION_TOLERANCE = Decimal("1e-3")
_FEASIBILITY_TOLERANCE = Decimal("1e-2")
_LTV_TOLERANCE = Decimal("1e-9")
_DOMINANCE_TOLERANCE = Decimal("1e-6")


def _assert_decimal_close(
    actual: Decimal,
    expected: Decimal,
    tolerance: Decimal,
    label: str,
) -> None:
    assert abs(actual - expected) <= tolerance, (
        f"{label}: {actual} != {expected} (tolerance {tolerance})"
    )


def _growth_feasible(evaluation: formula.Part52WorkbookEvaluation) -> bool:
    return evaluation.min_net_worth_ok and evaluation.terminal_net_worth_ok


@lru_cache(maxsize=1)
def _optimizer() -> optimizer.Part52WorkbookOptimizer:
    return optimizer.Part52WorkbookOptimizer(
        formula.load_spec(),
        formula.load_input_rows(),
    )


@lru_cache(maxsize=1)
def _result() -> optimizer.Part52WorkbookOptimization:
    return _optimizer().optimize()


def _synthetic_evaluation(
    growth_ok: bool,
    ltv_ok: bool,
) -> formula.Part52WorkbookEvaluation:
    return cast(
        formula.Part52WorkbookEvaluation,
        SimpleNamespace(
            min_net_worth_ok=growth_ok,
            terminal_net_worth_ok=growth_ok,
            max_ltv_ok=ltv_ok,
            strictly_feasible=growth_ok and ltv_ok,
        ),
    )


class _SyntheticOptimizer(optimizer.Part52WorkbookOptimizer):
    """Optimizer with a deterministic synthetic growth/LTV predicate."""

    def __init__(
        self,
        predicate: Callable[[Decimal, Decimal], tuple[bool, bool]],
        *,
        withdrawal_rate_scan_steps: int = 12,
        borrow_pct_scan_steps: int = 20,
    ) -> None:
        config = optimizer.Part52WorkbookOptimizerConfig(
            withdrawal_rate_scan_steps=withdrawal_rate_scan_steps,
            borrow_pct_scan_steps=borrow_pct_scan_steps,
        )
        super().__init__(formula.load_spec(), formula.load_input_rows(), config)
        self._predicate = predicate

    def evaluate(
        self,
        withdrawal_rate: Decimal,
        borrow_pct: Decimal,
    ) -> formula.Part52WorkbookEvaluation:
        growth_ok, ltv_ok = self._predicate(withdrawal_rate, borrow_pct)
        return _synthetic_evaluation(growth_ok, ltv_ok)


def _max_growth_wr(borrow_pct: Decimal) -> Decimal:
    lower = Decimal("0")
    upper = Decimal("0.06")
    tolerance = Decimal("1e-8")
    while upper - lower > tolerance:
        midpoint = (lower + upper) / Decimal("2")
        if _growth_feasible(_optimizer().evaluate(midpoint, borrow_pct)):
            lower = midpoint
        else:
            upper = midpoint
    return lower


def _any_feasible_borrow_direct(withdrawal_rate: Decimal, steps: int = 100) -> bool:
    for index in range(steps + 1):
        borrow_pct = Decimal(index) / Decimal(steps)
        if _optimizer().evaluate(withdrawal_rate, borrow_pct).strictly_feasible:
            return True
    return False


def _boundary_evaluation() -> formula.Part52WorkbookEvaluation:
    def month(net_worth: Decimal, ltv: Decimal) -> formula.Part52WorkbookMonth:
        return formula.Part52WorkbookMonth(
            row=40,
            t=0,
            date=date(2000, 1, 1),
            portfolio=net_worth,
            debt=Decimal("0"),
            net_worth=net_worth,
            consumption=Decimal("0"),
            withdraw=Decimal("0"),
            loan_draw=Decimal("0"),
            debt_after_draw=Decimal("0"),
            portfolio_after_withdrawal=net_worth,
            net_worth_after=net_worth,
            ltv=ltv,
            real_drawdown=Decimal("0"),
            draw_threshold_hit=0,
            draw_flag=0,
            repay_signal=0,
            repay_flag=0,
            portfolio_real_return=None,
            debt_real_rate=None,
        )

    return formula.Part52WorkbookEvaluation(
        withdrawal_rate=Decimal("0"),
        borrow_pct=Decimal("1"),
        monthly_consumption=Decimal("0"),
        months=(
            month(Decimal("1000"), Decimal("0.5")),
            month(Decimal("250000"), Decimal("0.5")),
        ),
        min_net_worth_target=Decimal("1000"),
        terminal_net_worth_target=Decimal("250000"),
        max_ltv_limit=Decimal("0.5"),
        borrow_pct_limit=Decimal("1"),
    )


def test_optimizer_reproduces_active_and_secondary_points_separately() -> None:
    result = _result()
    spec = formula.load_spec()
    active = spec["recorded_active"]
    secondary = spec["recorded_secondary_summary"]

    active_wr = Decimal(active["B11"])
    active_borrow = Decimal(active["B21"])
    secondary_wr = Decimal(secondary["BH11"])
    secondary_borrow = Decimal(secondary["BH21"])

    assert active_wr != secondary_wr
    assert active_borrow != secondary_borrow

    _assert_decimal_close(
        result.withdrawal_rate,
        active_wr,
        _ACTIVE_WR_TOLERANCE,
        "active withdrawal rate",
    )
    _assert_decimal_close(
        result.borrow_pct,
        active_borrow,
        _ACTIVE_BORROW_TOLERANCE,
        "active Borrow%",
    )
    _assert_decimal_close(
        result.monthly_consumption,
        Decimal(active["B12"]),
        _MONTHLY_CONSUMPTION_TOLERANCE,
        "active monthly consumption",
    )

    _assert_decimal_close(
        result.withdrawal_rate,
        secondary_wr,
        _ACTIVE_WR_TOLERANCE,
        "secondary withdrawal rate",
    )
    _assert_decimal_close(
        result.borrow_pct,
        secondary_borrow,
        _ACTIVE_BORROW_TOLERANCE,
        "secondary Borrow%",
    )
    _assert_decimal_close(
        result.monthly_consumption,
        Decimal(secondary["BH12"]),
        _MONTHLY_CONSUMPTION_TOLERANCE,
        "secondary monthly consumption",
    )


def test_optimizer_returns_strictly_feasible_point() -> None:
    result = _result()
    evaluation = result.evaluation
    reevaluated = _optimizer().evaluate(result.withdrawal_rate, result.borrow_pct)

    assert reevaluated == evaluation
    assert evaluation.strictly_feasible is True
    assert evaluation.min_net_worth_ok is True
    assert evaluation.terminal_net_worth_ok is True
    assert evaluation.max_ltv_ok is True
    assert evaluation.borrow_pct_ok is True
    assert evaluation.min_net_worth >= evaluation.min_net_worth_target
    assert evaluation.final_net_worth >= evaluation.terminal_net_worth_target
    assert evaluation.max_ltv <= evaluation.max_ltv_limit
    assert evaluation.borrow_pct <= evaluation.borrow_pct_limit
    assert evaluation.draw_months == 125
    assert evaluation.repayment_months == 47

    _assert_decimal_close(
        evaluation.final_net_worth,
        evaluation.terminal_net_worth_target,
        _FEASIBILITY_TOLERANCE,
        "final net worth at terminal target",
    )
    _assert_decimal_close(
        evaluation.max_ltv,
        evaluation.max_ltv_limit,
        _LTV_TOLERANCE,
        "maximum LTV at limit",
    )

    assert result.withdrawal_rate_interval[1] - result.withdrawal_rate_interval[0] <= (
        result.tolerance
    )
    assert result.borrow_pct_interval[1] - result.borrow_pct_interval[0] <= result.tolerance

    active = formula.load_spec()["recorded_active"]
    active_evaluation = _optimizer().evaluate(
        Decimal(active["B11"]),
        Decimal(active["B21"]),
    )
    assert active_evaluation.strictly_feasible is False


def test_optimizer_is_deterministic() -> None:
    config = optimizer.Part52WorkbookOptimizerConfig(
        withdrawal_rate_scan_steps=12,
        tolerance=Decimal("1e-6"),
    )
    first_optimizer = optimizer.Part52WorkbookOptimizer(
        formula.load_spec(),
        formula.load_input_rows(),
        config,
    )
    second_optimizer = optimizer.Part52WorkbookOptimizer(
        formula.load_spec(),
        formula.load_input_rows(),
        config,
    )

    assert first_optimizer.optimize() == second_optimizer.optimize()


def test_observed_nonmonotonicity_near_high_borrow() -> None:
    borrow_0975 = Decimal("0.975")
    borrow_098 = Decimal("0.98")
    borrow_100 = Decimal("1")

    wr_0975 = _max_growth_wr(borrow_0975)
    wr_098 = _max_growth_wr(borrow_098)
    wr_100 = _max_growth_wr(borrow_100)

    ltv_0975 = _optimizer().evaluate(wr_0975, borrow_0975).max_ltv
    ltv_098 = _optimizer().evaluate(wr_098, borrow_098).max_ltv
    ltv_100 = _optimizer().evaluate(wr_100, borrow_100).max_ltv

    assert wr_0975 > wr_098 > wr_100
    assert ltv_0975 > ltv_098 > ltv_100


def test_fixed_wr_high_borrow_growth_regression() -> None:
    withdrawal_rate = Decimal("0.0463")
    expected = (
        (
            Decimal("0.975"),
            True,
            Decimal("2339.8636497391262212426332"),
            Decimal("256784.8006908620562360968553"),
            Decimal("1.003171292765619302113394729"),
        ),
        (
            Decimal("0.98"),
            True,
            Decimal("1788.0791373216886966495434"),
            Decimal("262374.3832580251625118978171"),
            Decimal("1.004306085740647298724742526"),
        ),
        (
            Decimal("0.99"),
            False,
            Decimal("684.5101124868136474633934"),
            Decimal("273553.5483923513750634998621"),
            Decimal("1.006548183392296709125072783"),
        ),
        (
            Decimal("1.0"),
            False,
            Decimal("-419.0589123480614017227658"),
            Decimal("284732.7135266775876151018553"),
            Decimal("1.008754363891392325873366265"),
        ),
    )

    for borrow_pct, growth_expected, min_expected, final_expected, ltv_expected in expected:
        evaluation = _optimizer().evaluate(withdrawal_rate, borrow_pct)
        assert (evaluation.min_net_worth_ok and evaluation.terminal_net_worth_ok) is growth_expected
        _assert_decimal_close(
            evaluation.min_net_worth,
            min_expected,
            Decimal("1e-9"),
            f"WR {withdrawal_rate} Borrow% {borrow_pct} minimum net worth",
        )
        _assert_decimal_close(
            evaluation.final_net_worth,
            final_expected,
            Decimal("1e-9"),
            f"WR {withdrawal_rate} Borrow% {borrow_pct} final net worth",
        )
        _assert_decimal_close(
            evaluation.max_ltv,
            ltv_expected,
            Decimal("1e-9"),
            f"WR {withdrawal_rate} Borrow% {borrow_pct} maximum LTV",
        )

    search = _optimizer()._search_borrow_pct(withdrawal_rate)
    assert search.found is False
    assert len(search.growth_regions) == 1
    region_start, region_end = search.growth_regions[0]
    assert region_start <= Decimal("0.975") <= region_end
    assert region_start <= Decimal("0.98") <= region_end
    assert not region_start <= Decimal("0.99") <= region_end
    assert not region_start <= Decimal("1.0") <= region_end


def test_synthetic_disconnected_growth_regions_select_higher_region() -> None:
    def predicate(
        _withdrawal_rate: Decimal,
        borrow_pct: Decimal,
    ) -> tuple[bool, bool]:
        growth_ok = Decimal("0.2") <= borrow_pct <= Decimal("0.3") or Decimal(
            "0.7"
        ) <= borrow_pct <= Decimal("0.8")
        return growth_ok, True

    search = _SyntheticOptimizer(predicate)._search_borrow_pct(Decimal("0"))

    assert len(search.growth_regions) == 2
    assert search.borrow_pct is not None
    _assert_decimal_close(
        search.borrow_pct,
        Decimal("0.8"),
        Decimal("1e-6"),
        "higher disconnected growth region",
    )
    assert search.evaluation is not None
    assert search.evaluation.strictly_feasible is True


def test_synthetic_multiple_ltv_subregions_select_highest() -> None:
    def predicate(
        _withdrawal_rate: Decimal,
        borrow_pct: Decimal,
    ) -> tuple[bool, bool]:
        ltv_ok = Decimal("0.2") <= borrow_pct <= Decimal("0.3") or Decimal(
            "0.6"
        ) <= borrow_pct <= Decimal("0.7")
        return True, ltv_ok

    search = _SyntheticOptimizer(predicate)._search_borrow_pct(Decimal("0"))

    assert search.borrow_pct is not None
    assert search.borrow_pct > Decimal("0.6")
    _assert_decimal_close(
        search.borrow_pct,
        Decimal("0.7"),
        Decimal("1e-6"),
        "highest LTV-feasible subregion",
    )
    assert search.evaluation is not None
    assert search.evaluation.strictly_feasible is True


def test_synthetic_growth_regions_touch_borrow_endpoints() -> None:
    lower = _SyntheticOptimizer(
        lambda _withdrawal_rate, borrow_pct: (
            borrow_pct <= Decimal("0.1"),
            True,
        )
    )._search_borrow_pct(Decimal("0"))
    upper = _SyntheticOptimizer(
        lambda _withdrawal_rate, borrow_pct: (
            borrow_pct >= Decimal("0.9"),
            True,
        )
    )._search_borrow_pct(Decimal("0"))

    assert lower.growth_regions[0][0] == Decimal("0")
    assert lower.borrow_pct is not None
    _assert_decimal_close(
        lower.borrow_pct,
        Decimal("0.1"),
        Decimal("1e-6"),
        "lower-endpoint growth region",
    )
    assert upper.growth_regions[-1][1] == Decimal("1")
    assert upper.borrow_pct == Decimal("1")
    assert lower.evaluation is not None
    assert upper.evaluation is not None
    assert lower.evaluation.strictly_feasible is True
    assert upper.evaluation.strictly_feasible is True


def test_synthetic_single_sampled_growth_point_is_found() -> None:
    search = _SyntheticOptimizer(
        lambda _withdrawal_rate, borrow_pct: (
            borrow_pct == Decimal("0.5"),
            True,
        )
    )._search_borrow_pct(Decimal("0"))

    assert search.growth_regions == ((Decimal("0.5"), Decimal("0.5")),)
    assert search.borrow_pct == Decimal("0.5")
    assert search.evaluation is not None
    assert search.evaluation.strictly_feasible is True


def test_synthetic_narrow_growth_region_can_be_missed() -> None:
    search = _SyntheticOptimizer(
        lambda _withdrawal_rate, borrow_pct: (
            Decimal("0.51") <= borrow_pct <= Decimal("0.52"),
            True,
        )
    )._search_borrow_pct(Decimal("0"))

    assert search.found is False
    assert search.growth_regions == ()


def test_synthetic_transition_adjacent_to_scan_sample_is_refined() -> None:
    search = _SyntheticOptimizer(
        lambda _withdrawal_rate, borrow_pct: (
            borrow_pct >= Decimal("0.5001"),
            True,
        )
    )._search_borrow_pct(Decimal("0"))

    assert len(search.growth_regions) == 1
    region_start, region_end = search.growth_regions[0]
    assert Decimal("0.5") < region_start <= Decimal("0.5002")
    assert region_end == Decimal("1")
    assert search.borrow_pct == Decimal("1")
    assert search.evaluation is not None
    assert search.evaluation.strictly_feasible is True


def test_lower_wr_remains_feasible_when_growth_max_is_ltv_infeasible() -> None:
    high_borrow = Decimal("1")
    max_growth_wr = _max_growth_wr(high_borrow)
    max_growth_evaluation = _optimizer().evaluate(max_growth_wr, high_borrow)

    assert max_growth_evaluation.max_ltv_ok is False

    lower_wr = Decimal("0.02")
    lower_evaluation = _optimizer().evaluate(lower_wr, high_borrow)
    assert lower_evaluation.strictly_feasible is True

    borrow_pct = _optimizer().max_feasible_borrow_pct(lower_wr)
    assert borrow_pct == high_borrow
    assert _optimizer().evaluate(lower_wr, borrow_pct).strictly_feasible is True


def test_fixed_wr_feasible_region_can_start_above_zero_borrow() -> None:
    withdrawal_rate = Decimal("0.0362")

    assert _optimizer().evaluate(withdrawal_rate, Decimal("0")).strictly_feasible is False
    assert _optimizer().evaluate(withdrawal_rate, Decimal("0.4")).strictly_feasible is True

    borrow_pct = _optimizer().max_feasible_borrow_pct(withdrawal_rate)
    assert borrow_pct > 0
    assert _optimizer().evaluate(withdrawal_rate, borrow_pct).strictly_feasible is True


def test_growth_feasibility_is_not_monotonic_at_known_counterexample() -> None:
    withdrawal_rate = Decimal("0.0463")
    borrow_pcts = (
        Decimal("0.975"),
        Decimal("0.98"),
        Decimal("0.99"),
        Decimal("1"),
    )
    flags = tuple(
        _growth_feasible(_optimizer().evaluate(withdrawal_rate, borrow_pct))
        for borrow_pct in borrow_pcts
    )

    assert flags == (True, True, False, False)


def test_ltv_feasibility_is_non_increasing_on_growth_feasible_interval() -> None:
    borrow_pcts = tuple(Decimal(index) / Decimal("20") for index in range(21))
    for withdrawal_rate in (
        Decimal("0"),
        Decimal("0.01"),
        Decimal("0.02"),
        Decimal("0.03"),
        Decimal("0.035"),
        Decimal("0.038"),
        Decimal("0.039"),
        Decimal("0.04"),
    ):
        seen_ltv_infeasible = False
        for borrow_pct in borrow_pcts:
            evaluation = _optimizer().evaluate(withdrawal_rate, borrow_pct)
            if not _growth_feasible(evaluation):
                continue
            if not evaluation.max_ltv_ok:
                seen_ltv_infeasible = True
            else:
                assert not seen_ltv_infeasible


def test_ltv_is_non_decreasing_across_growth_feasible_wr_interval() -> None:
    withdrawal_rates = tuple(Decimal(index) / Decimal("200") for index in range(10))
    for borrow_pct in (
        Decimal("0"),
        Decimal("0.25"),
        Decimal("0.5"),
        Decimal("0.75"),
        Decimal("1"),
    ):
        previous_ltv: Decimal | None = None
        for withdrawal_rate in withdrawal_rates:
            evaluation = _optimizer().evaluate(withdrawal_rate, borrow_pct)
            if not _growth_feasible(evaluation):
                break
            if previous_ltv is not None:
                assert evaluation.max_ltv >= previous_ltv
            previous_ltv = evaluation.max_ltv


def test_outer_feasibility_is_downward_closed_on_sample_grid() -> None:
    withdrawal_rates = tuple(Decimal(index) / Decimal("20") for index in range(13))
    borrow_pcts = tuple(Decimal(index) / Decimal("20") for index in range(21))
    flags = [
        any(
            _optimizer().evaluate(withdrawal_rate, borrow_pct).strictly_feasible
            for borrow_pct in borrow_pcts
        )
        for withdrawal_rate in withdrawal_rates
    ]

    first_infeasible = next((index for index, flag in enumerate(flags) if not flag), None)
    if first_infeasible is not None:
        assert not any(flags[first_infeasible + 1 :])


def test_boundary_transition_around_optimum_is_independently_checked() -> None:
    result = _result()
    step = Decimal("0.0001")

    assert _any_feasible_borrow_direct(result.withdrawal_rate - step) is True
    assert _any_feasible_borrow_direct(result.withdrawal_rate + step) is False


def test_solution_is_not_dominated_on_coarse_grid() -> None:
    result = _result()
    best_wr = result.withdrawal_rate

    for borrow_index in range(21):
        borrow_pct = Decimal(borrow_index) / Decimal("20")
        for wr_index in range(25):
            candidate_wr = Decimal("0.06") * Decimal(wr_index) / Decimal("24")
            evaluation = _optimizer().evaluate(candidate_wr, borrow_pct)
            if evaluation.strictly_feasible and candidate_wr > best_wr:
                best_wr = candidate_wr

    assert best_wr <= result.withdrawal_rate + _DOMINANCE_TOLERANCE


@pytest.mark.slow
def test_no_higher_wr_is_feasible_on_full_borrow_grid_above_optimum() -> None:
    """Check the complete documented Borrow% grid above the returned WR.

    This is a bounded grid regression, not a global-optimality proof. It
    evaluates every Borrow% sample for each WR sample above the returned
    optimum, which is materially slower than the coarse-grid dominance check.
    """
    result = _result()
    borrow_pcts = tuple(Decimal(index) / Decimal("40") for index in range(41))
    withdrawal_rates = tuple(
        Decimal("0.06") * Decimal(index) / Decimal("120") for index in range(121)
    )
    checked_pairs = 0

    for withdrawal_rate in withdrawal_rates:
        if withdrawal_rate <= result.withdrawal_rate + _DOMINANCE_TOLERANCE:
            continue
        for borrow_pct in borrow_pcts:
            evaluation = _optimizer().evaluate(withdrawal_rate, borrow_pct)
            assert evaluation.strictly_feasible is False
            checked_pairs += 1

    assert checked_pairs > 0


def test_evaluator_responds_to_multiple_wr_borrow_pairs() -> None:
    withdrawal_rates = (Decimal("0.02"), Decimal("0.03"), Decimal("0.039"))

    at_zero_borrow = [_optimizer().evaluate(rate, Decimal("0")) for rate in withdrawal_rates]
    for previous, current in zip(at_zero_borrow[:-1], at_zero_borrow[1:], strict=True):
        assert current.monthly_consumption > previous.monthly_consumption
        assert current.final_net_worth < previous.final_net_worth

    borrow_pcts = (Decimal("0"), Decimal("0.25"), Decimal("0.50"))
    at_fixed_wr = [_optimizer().evaluate(Decimal("0.03"), borrow_pct) for borrow_pct in borrow_pcts]
    for previous, current in zip(at_fixed_wr[:-1], at_fixed_wr[1:], strict=True):
        assert current.max_ltv > previous.max_ltv


@pytest.mark.parametrize(
    ("b25", "draw_field", "repay_field"),
    (
        ("1", "spx_draw_flag", "spx_repay_flag"),
        ("2", "spx_tr_draw_flag", "spx_tr_repay_flag"),
        ("3", "real_draw_flag", "real_repay_flag"),
        ("4", "portfolio_draw_flag", "portfolio_repay_flag"),
    ),
)
def test_optimizer_evaluator_supports_recovered_b25_branches(
    b25: str,
    draw_field: str,
    repay_field: str,
) -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B25"] = b25
    active = spec["recorded_active"]
    evaluation = optimizer.Part52WorkbookOptimizer(
        spec,
        formula.load_input_rows(),
    ).evaluate(
        Decimal(active["B11"]),
        Decimal(active["B21"]),
    )

    assert evaluation.withdrawal_months == 360
    _assert_decimal_close(
        evaluation.monthly_consumption,
        Decimal(active["B12"]),
        _MONTHLY_CONSUMPTION_TOLERANCE,
        "monthly consumption",
    )
    for month in evaluation.months[:-1]:
        assert month.draw_flag == getattr(month, draw_field)
        assert month.repay_flag == getattr(month, repay_field)


def test_optimizer_evaluator_supports_m36_one_branch() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["M36"] = "1"
    active = spec["recorded_active"]
    evaluation = optimizer.Part52WorkbookOptimizer(
        spec,
        formula.load_input_rows(),
    ).evaluate(
        Decimal(active["B11"]),
        Decimal(active["B21"]),
    )
    m35 = (
        Decimal("1") + Decimal(spec["workbook_inputs"]["M34"])
    ) ** (Decimal("1") / Decimal("12")) - Decimal("1")

    assert evaluation.withdrawal_months == 360
    for month in evaluation.months[1:]:
        assert month.debt_real_rate is not None
        _assert_decimal_close(
            month.debt_real_rate,
            m35,
            Decimal("1e-12"),
            f"row {month.row} M36=1 debt real rate",
        )


def test_search_domain_matches_documented_implementation_domain() -> None:
    config = optimizer.Part52WorkbookOptimizerConfig()
    domain = formula.load_spec()["implementation_domain"]

    assert config.withdrawal_rate_lower == Decimal(domain["withdrawal_rate_lower"])
    assert config.withdrawal_rate_upper == Decimal(domain["withdrawal_rate_upper"])
    assert config.borrow_pct_lower == Decimal(domain["borrow_pct_lower"])
    assert config.borrow_pct_upper == Decimal(domain["borrow_pct_upper"])
    assert config.withdrawal_rate_scan_steps > 0
    assert config.borrow_pct_scan_steps > 0


def test_exact_constraint_boundaries_are_feasible() -> None:
    evaluation = _boundary_evaluation()

    assert evaluation.strictly_feasible is True
    assert evaluation.min_net_worth == evaluation.min_net_worth_target
    assert evaluation.final_net_worth == evaluation.terminal_net_worth_target
    assert evaluation.max_ltv == evaluation.max_ltv_limit
    assert evaluation.borrow_pct == evaluation.borrow_pct_limit


def test_invalid_search_config_is_rejected() -> None:
    with pytest.raises(ValueError, match="withdrawal_rate_lower must be non-negative"):
        optimizer.Part52WorkbookOptimizerConfig(
            withdrawal_rate_lower=Decimal("-0.01"),
        )
    with pytest.raises(ValueError, match="withdrawal_rate_lower must be less than"):
        optimizer.Part52WorkbookOptimizerConfig(
            withdrawal_rate_lower=Decimal("0.06"),
            withdrawal_rate_upper=Decimal("0.05"),
        )
    with pytest.raises(ValueError, match="borrow_pct_upper must not exceed"):
        optimizer.Part52WorkbookOptimizerConfig(
            borrow_pct_upper=Decimal("1.01"),
        )
    with pytest.raises(ValueError, match="borrow_pct_lower must be less than"):
        optimizer.Part52WorkbookOptimizerConfig(
            borrow_pct_lower=Decimal("1"),
            borrow_pct_upper=Decimal("1"),
        )
    with pytest.raises(ValueError, match="tolerance must be positive"):
        optimizer.Part52WorkbookOptimizerConfig(
            tolerance=Decimal("0"),
        )
    with pytest.raises(ValueError, match="max_iterations must be positive"):
        optimizer.Part52WorkbookOptimizerConfig(
            max_iterations=0,
        )
    with pytest.raises(ValueError, match="withdrawal_rate_scan_steps must be positive"):
        optimizer.Part52WorkbookOptimizerConfig(
            withdrawal_rate_scan_steps=0,
        )
    with pytest.raises(ValueError, match="borrow_pct_scan_steps must be positive"):
        optimizer.Part52WorkbookOptimizerConfig(
            borrow_pct_scan_steps=0,
        )


def test_infeasible_or_unbracketed_search_is_rejected() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()

    with pytest.raises(ValueError, match="No feasible withdrawal rate"):
        optimizer.Part52WorkbookOptimizer(
            spec,
            rows,
            optimizer.Part52WorkbookOptimizerConfig(
                withdrawal_rate_lower=Decimal("0.045"),
                withdrawal_rate_upper=Decimal("0.06"),
                withdrawal_rate_scan_steps=4,
            ),
        ).optimize()

    with pytest.raises(ValueError, match="upper bound is feasible"):
        optimizer.Part52WorkbookOptimizer(
            spec,
            rows,
            optimizer.Part52WorkbookOptimizerConfig(
                withdrawal_rate_lower=Decimal("0"),
                withdrawal_rate_upper=Decimal("0.02"),
                withdrawal_rate_scan_steps=4,
            ),
        ).optimize()

    with pytest.raises(ValueError, match="No feasible Borrow%"):
        optimizer.Part52WorkbookOptimizer(
            spec,
            rows,
        ).max_feasible_borrow_pct(Decimal("0.045"))


def test_max_iteration_exhaustion_is_reported() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    config = optimizer.Part52WorkbookOptimizerConfig(
        withdrawal_rate_scan_steps=2,
        max_iterations=1,
    )

    with pytest.raises(RuntimeError, match="failed to converge"):
        optimizer.Part52WorkbookOptimizer(spec, rows, config).optimize()


def test_tolerance_sensitivity() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    coarse_config = optimizer.Part52WorkbookOptimizerConfig(
        withdrawal_rate_scan_steps=12,
        tolerance=Decimal("1e-6"),
    )
    fine_config = optimizer.Part52WorkbookOptimizerConfig(
        withdrawal_rate_scan_steps=12,
        tolerance=Decimal("1e-9"),
    )

    coarse = optimizer.Part52WorkbookOptimizer(spec, rows, coarse_config).optimize()
    fine = optimizer.Part52WorkbookOptimizer(spec, rows, fine_config).optimize()

    assert abs(coarse.withdrawal_rate - fine.withdrawal_rate) <= Decimal("1e-5")
    assert abs(coarse.borrow_pct - fine.borrow_pct) <= Decimal("1e-4")
    assert coarse.withdrawal_rate_interval[1] - coarse.withdrawal_rate_interval[0] <= (
        coarse_config.tolerance
    )
    assert fine.withdrawal_rate_interval[1] - fine.withdrawal_rate_interval[0] <= (
        fine_config.tolerance
    )
    assert coarse.evaluation.strictly_feasible is True
    assert fine.evaluation.strictly_feasible is True


def test_borrow_pct_scan_resolution_sensitivity() -> None:
    """A 20-interval scan misses the known WR 0.0463 region; 40 detects it.

    This is evidence of resolution sensitivity, not a guarantee that 40
    intervals are adequate for every region.
    """
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    coarse_config = optimizer.Part52WorkbookOptimizerConfig(
        borrow_pct_scan_steps=20,
    )
    fine_config = optimizer.Part52WorkbookOptimizerConfig(
        borrow_pct_scan_steps=40,
    )
    withdrawal_rate = Decimal("0.0463")

    coarse = optimizer.Part52WorkbookOptimizer(
        spec,
        rows,
        coarse_config,
    )._search_borrow_pct(withdrawal_rate)
    fine = optimizer.Part52WorkbookOptimizer(
        spec,
        rows,
        fine_config,
    )._search_borrow_pct(withdrawal_rate)

    assert coarse.found is False
    assert coarse.growth_regions == ()
    assert fine.found is False
    assert len(fine.growth_regions) == 1
    region_start, region_end = fine.growth_regions[0]
    assert region_start <= Decimal("0.975") <= region_end
    assert region_start <= Decimal("0.98") <= region_end
    assert not region_start <= Decimal("0.99") <= region_end
    assert not region_start <= Decimal("1.0") <= region_end


def test_withdrawal_rate_scan_resolution_sensitivity() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    coarse_config = optimizer.Part52WorkbookOptimizerConfig(
        withdrawal_rate_scan_steps=30,
        borrow_pct_scan_steps=40,
    )
    fine_config = optimizer.Part52WorkbookOptimizerConfig(
        withdrawal_rate_scan_steps=120,
        borrow_pct_scan_steps=40,
    )

    coarse = optimizer.Part52WorkbookOptimizer(spec, rows, coarse_config).optimize()
    fine = optimizer.Part52WorkbookOptimizer(spec, rows, fine_config).optimize()
    default = _result()

    for result in (coarse, fine):
        assert abs(result.withdrawal_rate - default.withdrawal_rate) <= Decimal("1e-6")
        assert abs(result.borrow_pct - default.borrow_pct) <= Decimal("1e-6")
        assert result.evaluation.strictly_feasible is True
    assert abs(coarse.withdrawal_rate - fine.withdrawal_rate) <= Decimal("1e-6")


def test_synthetic_withdrawal_rate_scan_can_miss_narrow_higher_pocket() -> None:
    """A coarse WR scan can miss a narrow higher feasible pocket.

    This demonstrates the finite-scan limitation; it is not a claim that the
    optimizer searches or rules out every possible higher pocket.
    """

    def predicate(
        withdrawal_rate: Decimal,
        borrow_pct: Decimal,
    ) -> tuple[bool, bool]:
        in_borrow = Decimal("0.4") <= borrow_pct <= Decimal("0.6")
        in_withdrawal = withdrawal_rate <= Decimal("0.01") or (
            Decimal("0.0410") <= withdrawal_rate <= Decimal("0.0414")
        )
        feasible = in_borrow and in_withdrawal
        return feasible, feasible

    coarse = _SyntheticOptimizer(
        predicate,
        withdrawal_rate_scan_steps=10,
        borrow_pct_scan_steps=20,
    ).optimize()
    fine = _SyntheticOptimizer(
        predicate,
        withdrawal_rate_scan_steps=120,
        borrow_pct_scan_steps=20,
    ).optimize()

    assert coarse.withdrawal_rate < Decimal("0.01")
    assert fine.withdrawal_rate > Decimal("0.04")
    assert coarse.evaluation.strictly_feasible is True
    assert fine.evaluation.strictly_feasible is True


def test_narrow_withdrawal_rate_domain_is_refined() -> None:
    config = optimizer.Part52WorkbookOptimizerConfig(
        withdrawal_rate_lower=Decimal("0.03908"),
        withdrawal_rate_upper=Decimal("0.03909"),
        withdrawal_rate_scan_steps=4,
    )
    result = optimizer.Part52WorkbookOptimizer(
        formula.load_spec(),
        formula.load_input_rows(),
        config,
    ).optimize()

    assert config.withdrawal_rate_lower <= result.withdrawal_rate
    assert result.withdrawal_rate <= config.withdrawal_rate_upper
    assert result.evaluation.strictly_feasible is True


def test_optimizer_has_no_production_part52_imports() -> None:
    source = Path(optimizer.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported_modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported_modules.add(node.module)

    assert not any(name == "fbf" or name.startswith("fbf.") for name in imported_modules)
    assert "part52_numba_executor" not in source
    assert "evaluate_part52_feasibility" not in source
