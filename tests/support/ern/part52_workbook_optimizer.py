"""Deterministic optimizer for the recovered Part 52 workbook problem.

This module is test-only research support. It searches the recovered workbook
objective with the independent formula evaluator in
:mod:`tests.support.ern.part52_workbook_formula` and does not import or call the
production Part 52 trajectory kernel.

The recovered workbook problem is:

* maximize monthly consumption ``B12 = B5 * B11 / 12``, equivalently WR;
* decision variables WR (``B11``) and Borrow% (``B21``);
* growth constraints ``S32 >= 1000`` and ``S33 >= 250000``;
* leverage constraints ``B29 <= 0.50`` and ``B21 <= 1``.

The fixed-input constraints ``B7 <= 1`` and ``B23 <= 0`` are not decision
variables for this search. The search domain ``WR in [0, 0.06]`` and
``Borrow% in [0, 1]`` is an implementation assumption, not a workbook
constraint.

Algorithm
---------
The optimizer scans both WR and Borrow%. It does not use a global fixed-WR
growth bisection. Growth feasibility is not monotone in Borrow%; at WR `0.0463`
it is feasible at Borrow% `0.975` and infeasible at Borrow% `1.0`.

For each sampled WR:

1. Evaluate growth feasibility on a fixed Borrow% grid, including both domain
   endpoints.
2. Group consecutive growth-feasible samples into regions. The first and last
   transition of each sampled region is refined with a local bisection only
   when the adjacent samples establish a single false-to-true or true-to-false
   bracket.
3. Within each growth region, evaluate LTV feasibility at the region endpoints
   and at all Borrow% samples inside it.
4. Group consecutive LTV-feasible points. Each upper LTV boundary is refined
   locally with a true-to-false bisection only when adjacent points establish
   that bracket.
5. Select the largest Borrow% that is feasible in any discovered growth/LTV
   intersection.

A sampled WR is feasible when at least one such Borrow% exists. The optimizer
records the highest feasible WR sample and refines the WR bracket above it with
bisection.

The Borrow% scan does not assume the growth-feasible set is contiguous, and it
preserves disconnected regions. It does assume that a transition observed
between adjacent Borrow% samples has no additional transition hidden inside
that single bracket. Growth regions or LTV regions narrower than the configured
Borrow% scan interval can be missed. The LTV upper-bound refinement assumes
LTV feasibility is locally true-to-false inside an observed true/false
bracket. The outer WR refinement assumes no isolated feasible WR pocket between
the highest feasible sample and the next higher sample. None of these local
properties is proved globally.

The returned point is feasible, but neither global optimality nor replay of
Excel Solver/GRG iterations is established. The active workbook point is
slightly outside the strict LTV and terminal constraints; the deterministic
optimizer returns a point just inside the boundary.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from tests.support.ern import part52_workbook_formula as formula

_TWO = Decimal("2")

DEFAULT_WITHDRAWAL_RATE_LOWER = Decimal("0")
DEFAULT_WITHDRAWAL_RATE_UPPER = Decimal("0.06")
DEFAULT_BORROW_PCT_LOWER = Decimal("0")
DEFAULT_BORROW_PCT_UPPER = Decimal("1")
DEFAULT_TOLERANCE = Decimal("1e-10")
DEFAULT_MAX_ITERATIONS = 100
DEFAULT_WITHDRAWAL_RATE_SCAN_STEPS = 120
DEFAULT_BORROW_PCT_SCAN_STEPS = 40


@dataclass(frozen=True)
class Part52WorkbookOptimizerConfig:
    """Search-domain, resolution, and convergence configuration."""

    withdrawal_rate_lower: Decimal = DEFAULT_WITHDRAWAL_RATE_LOWER
    withdrawal_rate_upper: Decimal = DEFAULT_WITHDRAWAL_RATE_UPPER
    borrow_pct_lower: Decimal = DEFAULT_BORROW_PCT_LOWER
    borrow_pct_upper: Decimal = DEFAULT_BORROW_PCT_UPPER
    tolerance: Decimal = DEFAULT_TOLERANCE
    max_iterations: int = DEFAULT_MAX_ITERATIONS
    withdrawal_rate_scan_steps: int = DEFAULT_WITHDRAWAL_RATE_SCAN_STEPS
    borrow_pct_scan_steps: int = DEFAULT_BORROW_PCT_SCAN_STEPS

    def __post_init__(self) -> None:
        if self.withdrawal_rate_lower < 0:
            raise ValueError("withdrawal_rate_lower must be non-negative")
        if self.withdrawal_rate_lower >= self.withdrawal_rate_upper:
            raise ValueError("withdrawal_rate_lower must be less than withdrawal_rate_upper")
        if self.borrow_pct_lower < 0:
            raise ValueError("borrow_pct_lower must be non-negative")
        if self.borrow_pct_upper > 1:
            raise ValueError("borrow_pct_upper must not exceed the workbook constraint B21 <= 1")
        if self.borrow_pct_lower >= self.borrow_pct_upper:
            raise ValueError("borrow_pct_lower must be less than borrow_pct_upper")
        if self.tolerance <= 0:
            raise ValueError("tolerance must be positive")
        if self.max_iterations <= 0:
            raise ValueError("max_iterations must be positive")
        if self.withdrawal_rate_scan_steps <= 0:
            raise ValueError("withdrawal_rate_scan_steps must be positive")
        if self.borrow_pct_scan_steps <= 0:
            raise ValueError("borrow_pct_scan_steps must be positive")


DEFAULT_CONFIG = Part52WorkbookOptimizerConfig()


@dataclass(frozen=True)
class _BorrowSearch:
    borrow_pct: Decimal | None
    evaluation: formula.Part52WorkbookEvaluation | None
    interval: tuple[Decimal, Decimal]
    iterations: int
    growth_regions: tuple[tuple[Decimal, Decimal], ...] = ()

    @property
    def found(self) -> bool:
        return self.borrow_pct is not None


@dataclass(frozen=True)
class Part52WorkbookOptimization:
    """Result of a deterministic workbook optimization run."""

    withdrawal_rate: Decimal
    borrow_pct: Decimal
    evaluation: formula.Part52WorkbookEvaluation
    withdrawal_rate_interval: tuple[Decimal, Decimal]
    borrow_pct_interval: tuple[Decimal, Decimal]
    withdrawal_rate_iterations: int
    borrow_pct_iterations: int
    tolerance: Decimal

    @property
    def monthly_consumption(self) -> Decimal:
        """The workbook objective value at the returned point."""
        return self.evaluation.monthly_consumption


def _growth_feasible(evaluation: formula.Part52WorkbookEvaluation) -> bool:
    return evaluation.min_net_worth_ok and evaluation.terminal_net_worth_ok


def _grid_values(lower: Decimal, upper: Decimal, steps: int) -> tuple[Decimal, ...]:
    step = (upper - lower) / Decimal(steps)
    values: list[Decimal] = []
    for index in range(steps + 1):
        if index == 0:
            value = lower
        elif index == steps:
            value = upper
        else:
            value = lower + step * Decimal(index)
        values.append(value)
    return tuple(values)


class Part52WorkbookOptimizer:
    """Deterministic scan-and-refine optimizer over the workbook model."""

    def __init__(
        self,
        spec: dict[str, Any],
        rows: tuple[dict[str, str], ...],
        config: Part52WorkbookOptimizerConfig = DEFAULT_CONFIG,
    ) -> None:
        self._spec = spec
        self._rows = rows
        self._config = config

    def evaluate(
        self,
        withdrawal_rate: Decimal,
        borrow_pct: Decimal,
    ) -> formula.Part52WorkbookEvaluation:
        """Evaluate one WR/Borrow% pair with the independent formula evaluator."""
        return formula.evaluate_part52_workbook(
            self._spec,
            self._rows,
            withdrawal_rate=withdrawal_rate,
            borrow_pct=borrow_pct,
        )

    def max_feasible_borrow_pct(self, withdrawal_rate: Decimal) -> Decimal:
        """Return the largest feasible Borrow% at a fixed withdrawal rate."""
        search = self._search_borrow_pct(withdrawal_rate)
        if search.borrow_pct is None:
            raise ValueError(f"No feasible Borrow% at withdrawal rate {withdrawal_rate}")
        return search.borrow_pct

    def _refine_boundary(
        self,
        withdrawal_rate: Decimal,
        low: Decimal,
        high: Decimal,
        predicate: Callable[[formula.Part52WorkbookEvaluation], bool],
        *,
        return_feasible_high: bool,
    ) -> tuple[
        Decimal,
        formula.Part52WorkbookEvaluation,
        tuple[Decimal, Decimal],
        int,
    ]:
        """Refine one locally observed feasible/infeasible transition."""
        config = self._config
        low_evaluation = self.evaluate(withdrawal_rate, low)
        high_evaluation = self.evaluate(withdrawal_rate, high)
        low_feasible = predicate(low_evaluation)
        high_feasible = predicate(high_evaluation)
        if return_feasible_high:
            if low_feasible or not high_feasible:
                raise RuntimeError("Boundary transition bracket is not false-to-true")
        elif not low_feasible or high_feasible:
            raise RuntimeError("Boundary transition bracket is not true-to-false")

        iterations = 0
        while high - low > config.tolerance:
            if iterations >= config.max_iterations:
                raise RuntimeError(
                    "Borrow% boundary search failed to converge at "
                    f"withdrawal rate {withdrawal_rate} after {iterations} iterations"
                )
            midpoint = (low + high) / _TWO
            midpoint_evaluation = self.evaluate(withdrawal_rate, midpoint)
            if predicate(midpoint_evaluation):
                if return_feasible_high:
                    high = midpoint
                    high_evaluation = midpoint_evaluation
                else:
                    low = midpoint
                    low_evaluation = midpoint_evaluation
            elif return_feasible_high:
                low = midpoint
            else:
                high = midpoint
            iterations += 1

        if return_feasible_high:
            return high, high_evaluation, (low, high), iterations
        return low, low_evaluation, (low, high), iterations

    def _growth_regions(
        self,
        withdrawal_rate: Decimal,
        borrow_values: tuple[Decimal, ...],
        growth_flags: tuple[bool, ...],
    ) -> tuple[tuple[tuple[Decimal, Decimal], ...], int]:
        regions: list[tuple[Decimal, Decimal]] = []
        iterations = 0
        index = 0
        count = len(borrow_values)
        while index < count:
            if not growth_flags[index]:
                index += 1
                continue
            start_index = index
            while index + 1 < count and growth_flags[index + 1]:
                index += 1
            end_index = index

            if start_index == 0:
                region_start = borrow_values[0]
            else:
                region_start, _, _, search_iterations = self._refine_boundary(
                    withdrawal_rate,
                    borrow_values[start_index - 1],
                    borrow_values[start_index],
                    _growth_feasible,
                    return_feasible_high=True,
                )
                iterations += search_iterations

            if end_index == count - 1:
                region_end = borrow_values[-1]
            else:
                region_end, _, _, search_iterations = self._refine_boundary(
                    withdrawal_rate,
                    borrow_values[end_index],
                    borrow_values[end_index + 1],
                    _growth_feasible,
                    return_feasible_high=False,
                )
                iterations += search_iterations

            regions.append((region_start, region_end))
            index += 1
        return tuple(regions), iterations

    def _ltv_candidates(
        self,
        withdrawal_rate: Decimal,
        region: tuple[Decimal, Decimal],
        borrow_values: tuple[Decimal, ...],
        evaluations: tuple[formula.Part52WorkbookEvaluation, ...],
    ) -> tuple[
        tuple[tuple[Decimal, formula.Part52WorkbookEvaluation, tuple[Decimal, Decimal]], ...],
        int,
    ]:
        region_start, region_end = region
        points: list[tuple[Decimal, formula.Part52WorkbookEvaluation]] = [
            (region_start, self.evaluate(withdrawal_rate, region_start))
        ]
        for borrow_pct, evaluation in zip(borrow_values, evaluations, strict=True):
            if region_start < borrow_pct < region_end:
                points.append((borrow_pct, evaluation))
        if region_end != region_start:
            points.append((region_end, self.evaluate(withdrawal_rate, region_end)))

        candidates: list[
            tuple[Decimal, formula.Part52WorkbookEvaluation, tuple[Decimal, Decimal]]
        ] = []
        iterations = 0
        index = 0
        while index < len(points):
            if not points[index][1].max_ltv_ok:
                index += 1
                continue
            run_end = index
            while run_end + 1 < len(points) and points[run_end + 1][1].max_ltv_ok:
                run_end += 1

            if run_end == len(points) - 1:
                candidate, candidate_evaluation = points[run_end]
                interval = (candidate, candidate)
            else:
                candidate, candidate_evaluation, interval, search_iterations = (
                    self._refine_boundary(
                        withdrawal_rate,
                        points[run_end][0],
                        points[run_end + 1][0],
                        lambda evaluation: evaluation.max_ltv_ok,
                        return_feasible_high=False,
                    )
                )
                iterations += search_iterations
            if not candidate_evaluation.strictly_feasible:
                raise RuntimeError(
                    "Borrow% candidate is not strictly feasible at "
                    f"withdrawal rate {withdrawal_rate}"
                )
            candidates.append((candidate, candidate_evaluation, interval))
            index = run_end + 1
        return tuple(candidates), iterations

    def _search_borrow_pct(self, withdrawal_rate: Decimal) -> _BorrowSearch:
        config = self._config
        borrow_values = _grid_values(
            config.borrow_pct_lower,
            config.borrow_pct_upper,
            config.borrow_pct_scan_steps,
        )
        evaluations = tuple(
            self.evaluate(withdrawal_rate, borrow_pct) for borrow_pct in borrow_values
        )
        growth_flags = tuple(_growth_feasible(evaluation) for evaluation in evaluations)
        growth_regions, iterations = self._growth_regions(
            withdrawal_rate,
            borrow_values,
            growth_flags,
        )

        candidates: list[
            tuple[Decimal, formula.Part52WorkbookEvaluation, tuple[Decimal, Decimal]]
        ] = []
        for region in growth_regions:
            region_candidates, search_iterations = self._ltv_candidates(
                withdrawal_rate,
                region,
                borrow_values,
                evaluations,
            )
            candidates.extend(region_candidates)
            iterations += search_iterations

        if not candidates:
            return _BorrowSearch(
                None,
                None,
                (config.borrow_pct_lower, config.borrow_pct_upper),
                iterations,
                growth_regions,
            )

        candidate, candidate_evaluation, interval = max(candidates, key=lambda item: item[0])
        return _BorrowSearch(
            candidate,
            candidate_evaluation,
            interval,
            iterations,
            growth_regions,
        )

    def optimize(self) -> Part52WorkbookOptimization:
        """Run the deterministic scan-and-refine search and return the optimum."""
        config = self._config
        withdrawal_rates = _grid_values(
            config.withdrawal_rate_lower,
            config.withdrawal_rate_upper,
            config.withdrawal_rate_scan_steps,
        )

        highest_feasible_index: int | None = None
        highest_feasible_search: _BorrowSearch | None = None
        for index, withdrawal_rate in enumerate(withdrawal_rates):
            search = self._search_borrow_pct(withdrawal_rate)
            if search.found:
                highest_feasible_index = index
                highest_feasible_search = search

        if highest_feasible_index is None:
            raise ValueError("No feasible withdrawal rate found within the search domain")
        if highest_feasible_index == len(withdrawal_rates) - 1:
            raise ValueError("Withdrawal-rate upper bound is feasible; expand the search domain")

        withdrawal_rate_lower = withdrawal_rates[highest_feasible_index]
        withdrawal_rate_upper = withdrawal_rates[highest_feasible_index + 1]
        if highest_feasible_search is None:
            raise RuntimeError("Highest feasible withdrawal-rate sample is inconsistent")
        search = highest_feasible_search

        iterations = 0
        while withdrawal_rate_upper - withdrawal_rate_lower > config.tolerance:
            if iterations >= config.max_iterations:
                raise RuntimeError(
                    f"Withdrawal-rate refinement failed to converge after {iterations} iterations"
                )
            midpoint = (withdrawal_rate_lower + withdrawal_rate_upper) / _TWO
            midpoint_search = self._search_borrow_pct(midpoint)
            if midpoint_search.found:
                withdrawal_rate_lower = midpoint
                search = midpoint_search
            else:
                withdrawal_rate_upper = midpoint
            iterations += 1

        if search.borrow_pct is None:
            raise RuntimeError("Final withdrawal-rate bracket has no feasible Borrow%")

        evaluation = self.evaluate(withdrawal_rate_lower, search.borrow_pct)
        if not evaluation.strictly_feasible:
            raise RuntimeError("Optimizer converged to a point that is not strictly feasible")

        return Part52WorkbookOptimization(
            withdrawal_rate=withdrawal_rate_lower,
            borrow_pct=search.borrow_pct,
            evaluation=evaluation,
            withdrawal_rate_interval=(withdrawal_rate_lower, withdrawal_rate_upper),
            borrow_pct_interval=search.interval,
            withdrawal_rate_iterations=iterations,
            borrow_pct_iterations=search.iterations,
            tolerance=config.tolerance,
        )


__all__ = [
    "DEFAULT_BORROW_PCT_LOWER",
    "DEFAULT_BORROW_PCT_SCAN_STEPS",
    "DEFAULT_BORROW_PCT_UPPER",
    "DEFAULT_CONFIG",
    "DEFAULT_MAX_ITERATIONS",
    "DEFAULT_TOLERANCE",
    "DEFAULT_WITHDRAWAL_RATE_LOWER",
    "DEFAULT_WITHDRAWAL_RATE_SCAN_STEPS",
    "DEFAULT_WITHDRAWAL_RATE_UPPER",
    "Part52WorkbookOptimization",
    "Part52WorkbookOptimizer",
    "Part52WorkbookOptimizerConfig",
]
