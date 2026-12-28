"""Unit tests for ReturnSequence validation and reversal."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.domain.model.return_sequence import ReturnSequence


class TestReturnSequence:
    """Tests for ReturnSequence construction and validation."""

    def test_valid_construction(self) -> None:
        eq_returns = tuple(Decimal("0.01") for _ in range(120))
        bond_returns = tuple(Decimal("0.005") for _ in range(120))
        seq = ReturnSequence(
            equity_returns=eq_returns,
            bond_returns=bond_returns,
            start_date=date(1929, 9, 1),
            name="Test_Sequence",
        )
        assert len(seq.equity_returns) == 120
        assert len(seq.bond_returns) == 120
        assert seq.start_date == date(1929, 9, 1)
        assert seq.frequency == "monthly"
        assert seq.name == "Test_Sequence"

    def test_exactly_minus_one_returns_accepted(self) -> None:
        seq = ReturnSequence(
            equity_returns=tuple(Decimal("-1") for _ in range(120)),
            bond_returns=tuple(Decimal("-1") for _ in range(120)),
            start_date=date(1929, 9, 1),
        )

        assert seq.equity_returns == tuple(Decimal("-1") for _ in range(120))
        assert seq.bond_returns == tuple(Decimal("-1") for _ in range(120))

    def test_large_finite_positive_returns_accepted(self) -> None:
        eq_returns = [Decimal("0")] * 120
        bond_returns = [Decimal("0")] * 120
        eq_returns[17] = Decimal("1e100")
        bond_returns[42] = Decimal("1e100")

        seq = ReturnSequence(
            equity_returns=tuple(eq_returns),
            bond_returns=tuple(bond_returns),
            start_date=date(1929, 9, 1),
        )

        assert seq.equity_returns[17] == Decimal("1e100")
        assert seq.bond_returns[42] == Decimal("1e100")

    @pytest.mark.parametrize("field", ["equity_returns", "bond_returns"])
    @pytest.mark.parametrize("index", [0, 17, 119])
    def test_returns_below_minus_one_rejected(
        self,
        field: str,
        index: int,
    ) -> None:
        eq_returns = [Decimal("0")] * 120
        bond_returns = [Decimal("0")] * 120
        target = eq_returns if field == "equity_returns" else bond_returns
        target[index] = Decimal("-1.0001")

        with pytest.raises(
            ValueError,
            match=(
                rf"ReturnSequence {field}\[{index}\] must be greater than "
                "or equal to -1"
            ),
        ):
            ReturnSequence(
                equity_returns=tuple(eq_returns),
                bond_returns=tuple(bond_returns),
                start_date=date(1929, 9, 1),
            )

    @pytest.mark.parametrize("field", ["equity_returns", "bond_returns"])
    @pytest.mark.parametrize("index", [0, 42, 119])
    @pytest.mark.parametrize(
        "value",
        [
            Decimal("NaN"),
            Decimal("sNaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        ],
        ids=["nan", "snan", "infinity", "negative_infinity"],
    )
    def test_non_finite_returns_rejected(
        self,
        field: str,
        index: int,
        value: Decimal,
    ) -> None:
        eq_returns = [Decimal("0")] * 120
        bond_returns = [Decimal("0")] * 120
        target = eq_returns if field == "equity_returns" else bond_returns
        target[index] = value

        with pytest.raises(
            ValueError,
            match=rf"ReturnSequence {field}\[{index}\] must be finite",
        ):
            ReturnSequence(
                equity_returns=tuple(eq_returns),
                bond_returns=tuple(bond_returns),
                start_date=date(1929, 9, 1),
            )

    @pytest.mark.parametrize("field", ["equity_returns", "bond_returns"])
    @pytest.mark.parametrize("index", [0, 42, 119])
    @pytest.mark.parametrize(
        "value",
        [0.01, 1, "0.01", True],
        ids=["float", "int", "str", "bool"],
    )
    def test_non_decimal_returns_rejected(
        self,
        field: str,
        index: int,
        value: Any,
    ) -> None:
        eq_returns: list[Any] = [Decimal("0")] * 120
        bond_returns: list[Any] = [Decimal("0")] * 120
        target = eq_returns if field == "equity_returns" else bond_returns
        target[index] = value

        with pytest.raises(
            TypeError,
            match=rf"ReturnSequence {field}\[{index}\] must be a Decimal",
        ):
            ReturnSequence(
                equity_returns=tuple(eq_returns),
                bond_returns=tuple(bond_returns),
                start_date=date(1929, 9, 1),
            )

    def test_invalid_equity_returns_length(self) -> None:
        eq_returns = tuple(Decimal("0.01") for _ in range(119))
        bond_returns = tuple(Decimal("0.005") for _ in range(120))
        with pytest.raises(ValueError, match="exactly 120 equity returns"):
            ReturnSequence(
                equity_returns=eq_returns,
                bond_returns=bond_returns,
                start_date=date(1929, 9, 1),
            )

    def test_invalid_bond_returns_length(self) -> None:
        eq_returns = tuple(Decimal("0.01") for _ in range(120))
        bond_returns = tuple(Decimal("0.005") for _ in range(119))
        with pytest.raises(ValueError, match="exactly 120 bond returns"):
            ReturnSequence(
                equity_returns=eq_returns,
                bond_returns=bond_returns,
                start_date=date(1929, 9, 1),
            )

    def test_invalid_frequency(self) -> None:
        eq_returns = tuple(Decimal("0.01") for _ in range(120))
        bond_returns = tuple(Decimal("0.005") for _ in range(120))
        with pytest.raises(ValueError, match="frequency must be 'monthly'"):
            ReturnSequence(
                equity_returns=eq_returns,
                bond_returns=bond_returns,
                start_date=date(1929, 9, 1),
                frequency="annual",
            )


class TestReturnSequenceReverse:
    """Tests for ReturnSequence.reverse() semantics.

    The Bear→Bull and Bull→Bear sequences must be conceptually different
    annual sequences. Reverse operates at the annual source level
    conceptually (reverses the 120 monthly returns as a unit).
    """

    def test_reverse_returns_new_sequence(self) -> None:
        eq_returns = tuple(Decimal(str(i)) for i in range(120))
        bond_returns = tuple(Decimal(str(i * 2)) for i in range(120))
        seq = ReturnSequence(
            equity_returns=eq_returns,
            bond_returns=bond_returns,
            start_date=date(1929, 9, 1),
            name="BearBull",
        )
        reversed_seq = seq.reverse()

        assert reversed_seq.equity_returns == tuple(reversed(eq_returns))
        assert reversed_seq.bond_returns == tuple(reversed(bond_returns))
        assert reversed_seq.start_date == date(1929, 9, 1)
        assert reversed_seq.name == "BearBull_reversed"

    def test_reverse_preserves_lengths(self) -> None:
        eq_returns = tuple(Decimal("0.01") for _ in range(120))
        bond_returns = tuple(Decimal("0.005") for _ in range(120))
        seq = ReturnSequence(
            equity_returns=eq_returns,
            bond_returns=bond_returns,
            start_date=date(1929, 9, 1),
        )
        reversed_seq = seq.reverse()
        assert len(reversed_seq.equity_returns) == 120
        assert len(reversed_seq.bond_returns) == 120

    def test_reverse_name_empty(self) -> None:
        eq_returns = tuple(Decimal("0.01") for _ in range(120))
        bond_returns = tuple(Decimal("0.005") for _ in range(120))
        seq = ReturnSequence(
            equity_returns=eq_returns,
            bond_returns=bond_returns,
            start_date=date(1929, 9, 1),
            name="",
        )
        reversed_seq = seq.reverse()
        assert reversed_seq.name == "reversed"

    def test_reverse_preserves_valid_boundary_returns(self) -> None:
        eq_returns = [Decimal("0")] * 120
        bond_returns = [Decimal("0")] * 120
        eq_returns[0] = Decimal("-1")
        bond_returns[119] = Decimal("-1")
        seq = ReturnSequence(
            equity_returns=tuple(eq_returns),
            bond_returns=tuple(bond_returns),
            start_date=date(1929, 9, 1),
        )

        reversed_seq = seq.reverse()

        assert reversed_seq.equity_returns[119] == Decimal("-1")
        assert reversed_seq.bond_returns[0] == Decimal("-1")
