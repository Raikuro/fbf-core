from decimal import Context, Decimal, Overflow, getcontext, localcontext

import pytest

from fbf.core.optimization.swr_optimizer import EvaluationOutcome, SWROptimizer


class MockEvaluator:
    def __init__(self, threshold: Decimal):
        self.threshold = threshold

    def evaluate(self, candidate: Decimal) -> EvaluationOutcome:
        # Success if candidate <= threshold
        return EvaluationOutcome(success=candidate <= self.threshold, provenance={"id": "mock"})


class BoundedEvaluator(MockEvaluator):
    def __init__(self, threshold: Decimal, max_calls: int):
        super().__init__(threshold)
        self.max_calls = max_calls
        self.calls = 0

    def evaluate(self, candidate: Decimal) -> EvaluationOutcome:
        self.calls += 1
        if self.calls > self.max_calls:
            raise AssertionError("SWR optimizer did not terminate")
        return super().evaluate(candidate)


def _snapshot_context(context: Context) -> tuple[object, ...]:
    return (
        context.prec,
        context.rounding,
        context.Emin,
        context.Emax,
        context.capitals,
        context.clamp,
        dict(context.traps),
        dict(context.flags),
    )


def test_swr_optimizer_finds_correct_rate() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("0.04")
    evaluator = MockEvaluator(threshold)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("0.0"),
        domain_max=Decimal("0.1")
    )

    assert result.candidate_value is not None
    assert abs(result.candidate_value - threshold) < Decimal("0.0002")
    assert result.provenance == {"id": "mock"}

def test_swr_optimizer_uses_bounded_calls_for_ordinary_interval() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("0.04")
    precision = Decimal("0.0001")
    evaluator = BoundedEvaluator(threshold, max_calls=12)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("0.03"),
        domain_max=Decimal("0.055"),
        precision=precision,
    )

    assert evaluator.calls <= 12
    assert result.candidate_value is not None
    assert result.candidate_value <= threshold
    assert threshold - result.candidate_value <= precision
    assert result.provenance == {"id": "mock"}


def test_swr_optimizer_returns_none_if_no_success() -> None:
    optimizer = SWROptimizer()
    # threshold is 0.0, everything above 0.0 fails
    evaluator = MockEvaluator(Decimal("-0.01"))

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("0.0"),
        domain_max=Decimal("0.1")
    )

    assert result.candidate_value is None
    assert "No candidate" in result.diagnostic

def test_swr_optimizer_validation_error() -> None:
    optimizer = SWROptimizer()
    evaluator = MockEvaluator(Decimal("0.0"))

    with pytest.raises(ValueError, match="Invalid domain"):
        optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("0.1"),
            domain_max=Decimal("0.0")
        )


def test_swr_optimizer_returns_domain_min_when_only_lower_bound_succeeds() -> None:
    optimizer = SWROptimizer()
    evaluator = MockEvaluator(Decimal("0.03"))

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("0.03"),
        domain_max=Decimal("0.04"),
    )

    assert result.candidate_value == Decimal("0.03")
    assert result.provenance == {"id": "mock"}
    assert "Successfully found SWR" in result.diagnostic


def test_swr_optimizer_returns_domain_min_for_degenerate_domain() -> None:
    optimizer = SWROptimizer()
    evaluator = MockEvaluator(Decimal("0.03"))

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("0.03"),
        domain_max=Decimal("0.03"),
    )

    assert result.candidate_value == Decimal("0.03")


def test_swr_optimizer_returns_none_when_lower_bound_fails() -> None:
    optimizer = SWROptimizer()
    evaluator = MockEvaluator(Decimal("0.029"))

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("0.03"),
        domain_max=Decimal("0.04"),
    )

    assert result.candidate_value is None
    assert "No candidate" in result.diagnostic


def test_swr_optimizer_keeps_best_value_when_lower_bound_also_succeeds() -> None:
    optimizer = SWROptimizer()
    evaluator = MockEvaluator(Decimal("0.04"))

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("0.01"),
        domain_max=Decimal("0.08"),
    )

    assert result.candidate_value is not None
    assert result.candidate_value > Decimal("0.01")
    assert abs(result.candidate_value - Decimal("0.04")) < Decimal("0.0002")


@pytest.mark.parametrize("precision", [Decimal("0"), Decimal("-0.0001")])
def test_swr_optimizer_rejects_non_positive_precision(precision: Decimal) -> None:
    optimizer = SWROptimizer()
    evaluator = MockEvaluator(Decimal("0.04"))

    with pytest.raises(ValueError, match="Invalid precision"):
        optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("0.01"),
            domain_max=Decimal("0.08"),
            precision=precision,
        )


def test_swr_optimizer_terminates_when_midpoint_rounds_to_lower_bound() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("1.000000000000000000000000000E-100")
    domain_max = Decimal("1.000000000000000000000000001E-100")
    evaluator = BoundedEvaluator(domain_min, max_calls=1000)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=domain_min,
        domain_max=domain_max,
        precision=Decimal("1e-200"),
    )

    assert evaluator.calls <= 1000
    assert result.candidate_value == domain_min
    assert result.provenance == {"id": "mock"}


def test_swr_optimizer_checks_upper_bound_when_midpoint_rounds_to_lower_bound() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("1.000000000000000000000000000E-100")
    domain_max = Decimal("1.000000000000000000000000001E-100")
    evaluator = BoundedEvaluator(domain_max, max_calls=1000)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=domain_min,
        domain_max=domain_max,
        precision=Decimal("1e-200"),
    )

    assert evaluator.calls <= 1000
    assert result.candidate_value == domain_max
    assert result.provenance == {"id": "mock"}


def test_swr_optimizer_terminates_when_midpoint_rounds_to_upper_bound() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("9.999999999999999999999999999E99")
    domain_max = Decimal("1E100")
    evaluator = BoundedEvaluator(domain_min, max_calls=2000)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=domain_min,
        domain_max=domain_max,
        precision=Decimal("1e-200"),
    )

    assert evaluator.calls <= 2000
    assert result.candidate_value == domain_min
    assert result.provenance == {"id": "mock"}


def test_swr_optimizer_finds_interior_candidate_when_midpoint_collapses() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("1.000000000000000000000000000E-100")
    domain_max = Decimal("1.000000000000000000000000001E-100")
    threshold = Decimal("1.0000000000000000000000000005E-100")
    precision = Decimal("1e-200")
    evaluator = BoundedEvaluator(threshold, max_calls=1000)

    context = getcontext()
    original_precision = context.prec
    original_rounding = context.rounding
    original_emin = context.Emin
    original_emax = context.Emax
    original_capitals = context.capitals
    original_clamp = context.clamp
    original_traps = dict(context.traps)
    original_flags = dict(context.flags)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=domain_min,
        domain_max=domain_max,
        precision=precision,
    )

    assert evaluator.calls <= 1000
    assert result.candidate_value is not None
    assert result.candidate_value <= threshold
    assert threshold - result.candidate_value <= precision
    assert result.provenance == {"id": "mock"}

    assert context.prec == original_precision
    assert context.rounding == original_rounding
    assert context.Emin == original_emin
    assert context.Emax == original_emax
    assert context.capitals == original_capitals
    assert context.clamp == original_clamp
    assert dict(context.traps) == original_traps
    assert dict(context.flags) == original_flags


def test_swr_optimizer_handles_opposite_sign_bounds_near_emax() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("-9.9E2")
    domain_max = Decimal("9.9E2")
    threshold = Decimal("0")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 2
        context.Emin = -2
        context.traps[Overflow] = True

        assert Decimal("1980").is_finite()
        with pytest.raises(Overflow):
            _ = domain_max - domain_min

        original_precision = context.prec
        original_rounding = context.rounding
        original_emin = context.Emin
        original_emax = context.Emax
        original_capitals = context.capitals
        original_clamp = context.clamp
        original_traps = dict(context.traps)
        original_flags = dict(context.flags)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=domain_min,
            domain_max=domain_max,
            precision=precision,
        )

        assert evaluator.calls <= 100
        assert result.candidate_value is not None
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}

        assert context.prec == original_precision
        assert context.rounding == original_rounding
        assert context.Emin == original_emin
        assert context.Emax == original_emax
        assert context.capitals == original_capitals
        assert context.clamp == original_clamp
        assert dict(context.traps) == original_traps
        assert dict(context.flags) == original_flags


def test_swr_optimizer_handles_non_representable_opposite_sign_bounds() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("0")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("-99"),
            domain_max=Decimal("1"),
            precision=precision,
        )

        assert evaluator.calls <= 100
        assert result.candidate_value is not None
        assert result.candidate_value == threshold
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_narrows_same_sign_interval_after_opposite_sign_midpoint() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("-9.9")
    precision = Decimal("0.1")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("-99"),
            domain_max=Decimal("1"),
            precision=precision,
        )

        assert evaluator.calls <= 100
        assert result.candidate_value is not None
        assert result.candidate_value == threshold
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


@pytest.mark.parametrize(
    "precision",
    [Decimal("Infinity"), Decimal("-Infinity"), Decimal("NaN")],
)
def test_swr_optimizer_rejects_non_finite_precision(precision: Decimal) -> None:
    optimizer = SWROptimizer()
    evaluator = MockEvaluator(Decimal("0.05"))

    with pytest.raises(ValueError, match="Invalid precision"):
        optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("0.01"),
            domain_max=Decimal("0.10"),
            precision=precision,
        )


def test_swr_optimizer_handles_opposite_sign_interval_with_nonzero_midpoint() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("2")
    precision = Decimal("0.1")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=Decimal("-1"),
        domain_max=Decimal("3"),
        precision=precision,
    )

    assert evaluator.calls <= 100
    assert result.candidate_value is not None
    assert result.candidate_value <= threshold
    assert threshold - result.candidate_value <= precision
    assert result.provenance == {"id": "mock"}


def test_swr_optimizer_handles_non_representable_bounds_with_overflow_trap_disabled() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("0")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        context.traps[Overflow] = False
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("-99"),
            domain_max=Decimal("1"),
            precision=precision,
        )

        assert evaluator.calls <= 100
        assert result.candidate_value is not None
        assert result.candidate_value == threshold
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_handles_same_sign_subnormal_bounds_near_emin() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("1E-11")
    domain_max = Decimal("2E-11")
    threshold = Decimal("2E-11")
    precision = Decimal("1E-12")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=domain_min,
            domain_max=domain_max,
            precision=precision,
        )

        assert evaluator.calls <= 100
        assert result.candidate_value is not None
        assert result.candidate_value == domain_max
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_avoids_one_ulp_stepping_for_positive_bounds_beyond_emax() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("1E100")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(threshold, max_calls=10)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("1"),
            domain_max=threshold,
            precision=precision,
        )

        assert evaluator.calls <= 10
        assert result.candidate_value is not None
        assert result.candidate_value == threshold
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_returns_lower_bound_for_positive_bounds_beyond_emax() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("1")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(domain_min, max_calls=20)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=domain_min,
            domain_max=Decimal("1E100"),
            precision=precision,
        )

        assert evaluator.calls <= 20
        assert result.candidate_value is not None
        assert result.candidate_value == domain_min
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_returns_no_success_for_domain_outside_context() -> None:
    optimizer = SWROptimizer()
    evaluator = BoundedEvaluator(Decimal("98"), max_calls=5)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("99"),
            domain_max=Decimal("100"),
            precision=Decimal("0.1"),
        )

        assert evaluator.calls <= 5
        assert result.candidate_value is None
        assert "No candidate" in result.diagnostic
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_resolves_bounds_when_no_strict_midpoint_is_representable() -> None:
    optimizer = SWROptimizer()
    evaluator = BoundedEvaluator(Decimal("99"), max_calls=5)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("99"),
            domain_max=Decimal("100"),
            precision=Decimal("0.1"),
        )

        assert evaluator.calls <= 5
        assert result.candidate_value is not None
        assert result.candidate_value == Decimal("99")
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_handles_negative_bounds_outside_emin() -> None:
    optimizer = SWROptimizer()
    threshold = Decimal("-1.5E-11")
    precision = Decimal("1E-12")
    evaluator = BoundedEvaluator(threshold, max_calls=20)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=Decimal("-2E-11"),
            domain_max=Decimal("-1E-11"),
            precision=precision,
        )

        assert evaluator.calls <= 20
        assert result.candidate_value is not None
        assert result.candidate_value == threshold
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_meets_precision_for_maximum_outside_emax() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("-100")
    domain_max = Decimal("0.001")
    threshold = Decimal("-99")
    precision = Decimal("0.1")
    evaluator = BoundedEvaluator(threshold, max_calls=20)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 0
        context.Emin = -10
        snapshot = _snapshot_context(context)

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=domain_min,
            domain_max=domain_max,
            precision=precision,
        )

        assert evaluator.calls <= 20
        assert result.candidate_value is not None
        assert result.candidate_value > domain_min
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}
        assert _snapshot_context(context) == snapshot


def test_swr_optimizer_handles_negative_only_extreme_bounds() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("-9.9E2")
    domain_max = Decimal("-1E2")
    threshold = Decimal("-5E2")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 2
        context.Emin = -2

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=domain_min,
            domain_max=domain_max,
            precision=precision,
        )

        assert evaluator.calls <= 100
        assert result.candidate_value is not None
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}


def test_swr_optimizer_handles_zero_crossing_interval_with_interior_threshold() -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("-9.9E2")
    domain_max = Decimal("9.9E2")
    threshold = Decimal("1E1")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(threshold, max_calls=100)

    with localcontext() as context:
        context.prec = 2
        context.Emax = 2
        context.Emin = -2

        result = optimizer.optimize(
            evaluator=evaluator,
            domain_min=domain_min,
            domain_max=domain_max,
            precision=precision,
        )

        assert evaluator.calls <= 100
        assert result.candidate_value is not None
        assert result.candidate_value <= threshold
        assert threshold - result.candidate_value <= precision
        assert result.provenance == {"id": "mock"}


@pytest.mark.parametrize("threshold", [Decimal("-1E5000"), Decimal("0")])
def test_swr_optimizer_handles_large_finite_bounds(threshold: Decimal) -> None:
    optimizer = SWROptimizer()
    domain_min = Decimal("-1E5000")
    domain_max = Decimal("1E5000")
    precision = Decimal("1")
    evaluator = BoundedEvaluator(threshold, max_calls=10)

    result = optimizer.optimize(
        evaluator=evaluator,
        domain_min=domain_min,
        domain_max=domain_max,
        precision=precision,
    )

    assert evaluator.calls <= 10
    assert result.candidate_value is not None
    assert result.candidate_value <= threshold
    assert threshold - result.candidate_value <= precision
    assert result.provenance == {"id": "mock"}
