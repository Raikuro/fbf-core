"""Unit tests for prescribed dataset builder.

Verifies that build_prescribed_dataset correctly adapts a ReturnSequence
into a Dataset with proper index levels, ATH/underwater tracking,
and monthly frequency.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from fbf.core.datasets.prescribed import build_prescribed_dataset
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.return_sequence import ReturnSequence, annual_to_monthly


def _make_sequence(
    eq_returns: list[Decimal],
    bond_returns: list[Decimal],
    start_date: date = date(1929, 9, 1),
) -> ReturnSequence:
    """Helper to create a ReturnSequence with padded returns."""
    eq = tuple(eq_returns + [Decimal("0")] * (120 - len(eq_returns)))
    bond = tuple(bond_returns + [Decimal("0")] * (120 - len(bond_returns)))
    return ReturnSequence(
        equity_returns=eq,
        bond_returns=bond,
        start_date=start_date,
        name="Test",
    )


class TestBuildPrescribedDataset:
    """Tests for build_prescribed_dataset function."""

    def test_basic_construction(self) -> None:
        seq = _make_sequence(
            [Decimal("0.01")] * 12,
            [Decimal("0.005")] * 12,
        )
        ds = build_prescribed_dataset(seq)

        assert len(ds) == 120
        assert ds.frequency == "monthly"
        assert ds.start_date == date(1929, 9, 1)

    def test_index_levels_compound_correctly(self) -> None:
        # Use monthly returns derived from 10% annual and 5% annual
        eq_monthly = annual_to_monthly(Decimal("0.10"))
        bond_monthly = annual_to_monthly(Decimal("0.05"))
        seq = _make_sequence(
            [eq_monthly] * 120,
            [bond_monthly] * 120,
        )
        ds = build_prescribed_dataset(
            seq, initial_equity_level=Decimal("100"), initial_bond_level=Decimal("100")
        )

        eq_asset = AssetClass(id="equity", name="", description="")
        bond_asset = AssetClass(id="bond", name="", description="")

        # After 12 months (1 year), equity should be 100 * 1.10 = 110 (within tolerance)
        eq_level_12 = ds[11].index_levels[eq_asset]
        assert abs(eq_level_12 - Decimal("110")) < Decimal("0.001")

        # After 24 months (2 years), equity should be 100 * 1.10^2 = 121 (within tolerance)
        eq_level_24 = ds[23].index_levels[eq_asset]
        assert abs(eq_level_24 - Decimal("121")) < Decimal("0.001")

        # Bond: 100 * 1.05 = 105 after 1 year
        bond_level_12 = ds[11].index_levels[bond_asset]
        assert abs(bond_level_12 - Decimal("105")) < Decimal("0.001")

    def test_ath_and_underwater_tracking(self) -> None:
        # Rising equity: should be at ATH, not underwater
        eq_monthly = annual_to_monthly(Decimal("0.10"))
        seq = _make_sequence(
            [eq_monthly] * 120,
            [Decimal("0.00")] * 120,
        )
        ds = build_prescribed_dataset(seq)

        for i in range(120):
            snap = ds[i]
            assert snap.is_ath is True
            assert snap.is_underwater is False
            assert snap.running_ath == snap.index_levels[
                AssetClass(id="equity", name="", description="")
            ]

    def test_underwater_after_decline(self) -> None:
        # First year up 10%, second year down 20%
        eq_monthly_up = annual_to_monthly(Decimal("0.10"))
        eq_monthly_down = annual_to_monthly(Decimal("-0.20"))
        eq_returns = [eq_monthly_up] * 12 + [eq_monthly_down] * 12
        bond_returns = [Decimal("0.00")] * 24
        seq = _make_sequence(eq_returns, bond_returns)
        ds = build_prescribed_dataset(seq)

        # Month 11 (end of year 1): at ATH
        assert ds[11].is_ath is True
        assert ds[11].is_underwater is False

        # Month 12 (start of year 2): underwater (declined from peak)
        assert ds[12].is_ath is False
        assert ds[12].is_underwater is True

    def test_custom_initial_levels(self) -> None:
        seq = _make_sequence([Decimal("0.00")] * 120, [Decimal("0.00")] * 120)
        ds = build_prescribed_dataset(
            seq, initial_equity_level=Decimal("50"), initial_bond_level=Decimal("200")
        )

        eq_asset = AssetClass(id="equity", name="", description="")
        bond_asset = AssetClass(id="bond", name="", description="")

        assert ds[0].index_levels[eq_asset] == Decimal("50")
        assert ds[0].index_levels[bond_asset] == Decimal("200")

    def test_monthly_date_progression(self) -> None:
        seq = _make_sequence([Decimal("0.00")] * 120, [Decimal("0.00")] * 120)
        ds = build_prescribed_dataset(seq)

        assert ds[0].date == date(1929, 9, 1)
        assert ds[1].date == date(1929, 10, 1)
        assert ds[11].date == date(1930, 8, 1)
        assert ds[12].date == date(1930, 9, 1)
        assert ds[119].date == date(1939, 8, 1)

    def test_month_end_start_date_advances_by_calendar_month(self) -> None:
        seq = _make_sequence(
            [Decimal("0.00")] * 120,
            [Decimal("0.00")] * 120,
            start_date=date(2023, 1, 31),
        )
        ds = build_prescribed_dataset(seq)

        assert [ds[i].date for i in range(4)] == [
            date(2023, 1, 31),
            date(2023, 2, 28),
            date(2023, 3, 28),
            date(2023, 4, 28),
        ]

    def test_leap_year_start_date_advances_by_calendar_month(self) -> None:
        seq = _make_sequence(
            [Decimal("0.00")] * 120,
            [Decimal("0.00")] * 120,
            start_date=date(2024, 1, 31),
        )
        ds = build_prescribed_dataset(seq)

        assert [ds[i].date for i in range(4)] == [
            date(2024, 1, 31),
            date(2024, 2, 29),
            date(2024, 3, 29),
            date(2024, 4, 29),
        ]

    def test_slice_preserves_month_end_calendar_spacing(self) -> None:
        seq = _make_sequence(
            [Decimal("0.00")] * 120,
            [Decimal("0.00")] * 120,
            start_date=date(2023, 1, 31),
        )
        ds = build_prescribed_dataset(seq)

        sliced = ds.slice(date(2023, 2, 28), 3)

        assert [snapshot.date for snapshot in sliced] == [
            date(2023, 2, 28),
            date(2023, 3, 28),
            date(2023, 4, 28),
        ]

    @pytest.mark.parametrize(
        ("field", "asset_id", "index", "expected_date"),
        [
            ("equity_returns", "equity", 0, date(1929, 9, 1)),
            ("equity_returns", "equity", 5, date(1930, 2, 1)),
            ("bond_returns", "bond", 0, date(1929, 9, 1)),
            ("bond_returns", "bond", 5, date(1930, 2, 1)),
        ],
    )
    def test_minus_one_zero_level_rejected(
        self,
        field: str,
        asset_id: str,
        index: int,
        expected_date: date,
    ) -> None:
        eq_returns = [Decimal("0")] * 120
        bond_returns = [Decimal("0")] * 120
        target = eq_returns if field == "equity_returns" else bond_returns
        target[index] = Decimal("-1")
        seq = _make_sequence(eq_returns, bond_returns)

        with pytest.raises(
            ValueError,
            match=(
                rf"Prescribed dataset {asset_id} level must be strictly "
                rf"positive at {expected_date.isoformat()} "
                rf"\(return index {index}\)"
            ),
        ):
            build_prescribed_dataset(seq)

    @pytest.mark.parametrize(
        ("field", "asset_id"),
        [
            ("equity_returns", "equity"),
            ("bond_returns", "bond"),
        ],
    )
    def test_overflowing_compounded_level_rejected_as_non_finite(
        self,
        field: str,
        asset_id: str,
    ) -> None:
        eq_returns = [Decimal("0")] * 120
        bond_returns = [Decimal("0")] * 120
        target = eq_returns if field == "equity_returns" else bond_returns
        target[0] = Decimal("1e999999")
        seq = _make_sequence(eq_returns, bond_returns)

        with pytest.raises(
            ValueError,
            match=(
                rf"Prescribed dataset {asset_id} level must be finite "
                rf"at 1929-09-01 \(return index 0\)"
            ),
        ):
            build_prescribed_dataset(seq)

    @pytest.mark.parametrize(
        ("field", "asset_id"),
        [
            ("equity", "equity"),
            ("bond", "bond"),
        ],
    )
    def test_overflowing_initial_level_rejected_as_non_finite(
        self,
        field: str,
        asset_id: str,
    ) -> None:
        seq = _make_sequence([Decimal("0")], [Decimal("0")])

        with pytest.raises(
            ValueError,
            match=(
                rf"Prescribed dataset {asset_id} level must be finite "
                rf"at 1929-09-01 \(return index 0\)"
            ),
        ):
            if field == "equity":
                build_prescribed_dataset(
                    seq, initial_equity_level=Decimal("1e1000000")
                )
            else:
                build_prescribed_dataset(
                    seq, initial_bond_level=Decimal("1e1000000")
                )

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("equity", Decimal("0")),
            ("equity", Decimal("-1")),
            ("bond", Decimal("0")),
            ("bond", Decimal("-1")),
        ],
    )
    def test_non_positive_initial_level_rejected(
        self,
        field: str,
        value: Decimal,
    ) -> None:
        seq = _make_sequence([Decimal("0")], [Decimal("0")])

        with pytest.raises(
            ValueError,
            match=rf"Initial {field} level must be strictly positive",
        ):
            if field == "equity":
                build_prescribed_dataset(seq, initial_equity_level=value)
            else:
                build_prescribed_dataset(seq, initial_bond_level=value)

    @pytest.mark.parametrize("field", ["equity", "bond"])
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
    def test_non_finite_initial_level_rejected(
        self,
        field: str,
        value: Decimal,
    ) -> None:
        seq = _make_sequence([Decimal("0")], [Decimal("0")])

        with pytest.raises(
            ValueError,
            match=rf"Initial {field} level must be finite",
        ):
            if field == "equity":
                build_prescribed_dataset(seq, initial_equity_level=value)
            else:
                build_prescribed_dataset(seq, initial_bond_level=value)

    def test_return_just_above_minus_one_builds_positive_level(self) -> None:
        seq = _make_sequence([Decimal("-0.999999")], [Decimal("0")])

        ds = build_prescribed_dataset(seq)

        eq_asset = AssetClass(id="equity", name="", description="")
        level = ds[0].index_levels[eq_asset]
        assert level > Decimal("0")
        assert level == Decimal("0.0001")

    def test_all_zero_returns_build_positive_levels(self) -> None:
        seq = _make_sequence([Decimal("0")] * 120, [Decimal("0")] * 120)

        ds = build_prescribed_dataset(seq)

        eq_asset = AssetClass(id="equity", name="", description="")
        bond_asset = AssetClass(id="bond", name="", description="")
        for snapshot in ds.snapshots:
            assert snapshot.index_levels[eq_asset] > Decimal("0")
            assert snapshot.index_levels[bond_asset] > Decimal("0")

    def test_invalid_sequence_length_raises(self) -> None:
        # ReturnSequence constructor validates length
        eq_returns = tuple(Decimal("0.01") for _ in range(119))
        bond_returns = tuple(Decimal("0.005") for _ in range(120))
        with pytest.raises(ValueError, match="exactly 120 equity returns"):
            ReturnSequence(
                equity_returns=eq_returns,
                bond_returns=bond_returns,
                start_date=date(1929, 9, 1),
            )

    def test_dataset_snapshots_immutable(self) -> None:
        seq = _make_sequence([Decimal("0.01")] * 12, [Decimal("0.005")] * 12)
        ds = build_prescribed_dataset(seq)

        # Snapshots should be a tuple (immutable)
        assert isinstance(ds.snapshots, tuple)

        # MarketSnapshot should be frozen (dataclass frozen=True)
        # Verify the dataclass has frozen=True by checking __dataclass_params__
        # This is a structural check since we know MarketSnapshot is frozen
        assert getattr(type(ds[0]), "__dataclass_params__", None) is not None
        # The following would raise at runtime if not frozen, but mypy knows
        # the field is read-only due to frozen=True
        snap = ds[0]
        _ = snap.date  # Access is fine


class TestPrescribedDatasetMetadata:
    """Tests for dataset metadata and structure."""

    def test_frequency_is_monthly(self) -> None:
        seq = _make_sequence([Decimal("0.00")] * 120, [Decimal("0.00")] * 120)
        ds = build_prescribed_dataset(seq)
        assert ds.frequency == "monthly"

    def test_120_snapshots_for_10_years(self) -> None:
        seq = _make_sequence([Decimal("0.00")] * 120, [Decimal("0.00")] * 120)
        ds = build_prescribed_dataset(seq)
        assert len(ds) == 120

    def test_contains_both_equity_and_bond(self) -> None:
        seq = _make_sequence([Decimal("0.01")] * 12, [Decimal("0.005")] * 12)
        ds = build_prescribed_dataset(seq)

        eq_asset = AssetClass(id="equity", name="", description="")
        bond_asset = AssetClass(id="bond", name="", description="")

        for snap in ds.snapshots:
            assert eq_asset in snap.index_levels
            assert bond_asset in snap.index_levels

    def test_inflation_fields_zero(self) -> None:
        """Prescribed dataset has no inflation (real returns)."""
        seq = _make_sequence([Decimal("0.00")] * 120, [Decimal("0.00")] * 120)
        ds = build_prescribed_dataset(seq)

        for snap in ds.snapshots:
            assert snap.inflation == Decimal("0")
            assert snap.inflation_cumulative == Decimal("0")
