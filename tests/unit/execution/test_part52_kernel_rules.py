"""Hand-calculated checks for the new Part 52 kernel rules."""

from __future__ import annotations

import numpy as np

from tests.support.spending_kernel import simulate_spending


def _run(*, threshold: float, repays: bool = True, on_track: bool = False) -> tuple[float, float]:
    loans = np.empty(4)
    result = simulate_spending(
        np.ones(4),
        4,
        initial_value=100.0,
        withdrawal=10.0,
        monthly_rates=np.zeros(4),
        loan_draw=10.0,
        equity_prices=np.array([100.0, 80.0, 100.0, 100.0, 100.0]),
        drawdown_threshold=threshold,
        repays=repays,
        on_track=(0.0, 0.0, 0.8) if on_track else None,
        out_loan=loans,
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
