"""Hand-calculated checks for the new Part 52 kernel rules."""

from __future__ import annotations

import numpy as np

from fbf.core.execution.strategies.numba_kernel import _simulate_part52


def _run(*, threshold: float, repays: bool = True, on_track: bool = False) -> tuple[float, float]:
    values = np.empty(4)
    loans = np.empty(4)
    result = _simulate_part52(
        np.ones(4),
        np.zeros(4),
        np.array([100.0, 80.0, 100.0, 100.0, 100.0]),
        100.0,
        10.0,
        threshold,
        1.0,
        1.0,
        4,
        False,
        values,
        loans,
        None,
        None,
        None,
        repays,
        on_track,
        0.0,
        0.0,
        0.8,
    )
    return result[3], float(loans[-1])


def test_trigger_can_borrow_without_repayment() -> None:
    final_loan, timeline_loan = _run(threshold=0.1, repays=False)
    assert final_loan == 10.0
    assert timeline_loan == 10.0


def test_on_track_replaces_drawdown_trigger() -> None:
    final_loan, _ = _run(threshold=0.0, on_track=True)
    # The projected value remains below the 80 target during all three flow
    # months, so each month borrows the full budget.
    assert final_loan == 30.0


def test_repayment_still_occurs_when_enabled() -> None:
    final_loan, _ = _run(threshold=0.1, repays=True)
    assert final_loan == 0.0
