"""Unit tests for CAPE regime classification and aggregation."""

from __future__ import annotations

import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core.domain.policies.cape_regime import (
    CapeRegime,
    classify_cape_regime,
)


class TestCapeRegimeBoundary:
    """Test CAPE regime boundary cases as specified in requirement #13."""

    def test_14_99_below_15(self) -> None:
        """14.99 -> <15"""
        regime = classify_cape_regime(Decimal("14.99"))
        assert regime == CapeRegime.BELOW_15

    def test_15_00_moderate(self) -> None:
        """15.00 -> 15-20"""
        regime = classify_cape_regime(Decimal("15.00"))
        assert regime == CapeRegime.MODERATE

    def test_19_99_moderate(self) -> None:
        """19.99 -> 15-20"""
        regime = classify_cape_regime(Decimal("19.99"))
        assert regime == CapeRegime.MODERATE

    def test_20_00_high(self) -> None:
        """20.00 -> 20-30"""
        regime = classify_cape_regime(Decimal("20.00"))
        assert regime == CapeRegime.HIGH

    def test_29_99_high(self) -> None:
        """29.99 -> 20-30"""
        regime = classify_cape_regime(Decimal("29.99"))
        assert regime == CapeRegime.HIGH

    def test_30_00_extreme(self) -> None:
        """30.00 -> >30"""
        regime = classify_cape_regime(Decimal("30.00"))
        assert regime == CapeRegime.EXTREME


class TestCapeRegimeClassification:
    """Test general CAPE regime classification."""

    def test_10_below_15(self) -> None:
        """10.00 -> <15"""
        regime = classify_cape_regime(Decimal("10.00"))
        assert regime == CapeRegime.BELOW_15

    def test_17_modertate(self) -> None:
        """17.00 -> MODERATE"""
        regime = classify_cape_regime(Decimal("17.00"))
        assert regime == CapeRegime.MODERATE

    def test_25_high(self) -> None:
        """25.00 -> HIGH"""
        regime = classify_cape_regime(Decimal("25.00"))
        assert regime == CapeRegime.HIGH

    def test_35_extreme(self) -> None:
        """35.00 -> EXTREME"""
        regime = classify_cape_regime(Decimal("35.00"))
        assert regime == CapeRegime.EXTREME

    def test_negative_raises(self) -> None:
        """Negative CAPE should raise ValueError"""
        with pytest.raises(ValueError):
            classify_cape_regime(Decimal("-1.00"))

    def test_zero_is_below_15(self) -> None:
        """0.00 -> <15 (edge case)"""
        regime = classify_cape_regime(Decimal("0.00"))
        assert regime == CapeRegime.BELOW_15


class TestCapeRegimeClassificationImport:
    """Test that the module imports correctly."""

    def test_boundaries_under_optimized_python(self) -> None:
        """Import and classify boundaries with assertions disabled."""
        script = (
            "from decimal import Decimal\n"
            "from fbf.core.domain.policies.cape_regime import (\n"
            "    CapeBinary,\n"
            "    CapeRegime,\n"
            "    classify_cape_binary,\n"
            "    classify_cape_regime,\n"
            ")\n"
            "cases = (\n"
            "    ('14.99', CapeRegime.BELOW_15),\n"
            "    ('15.00', CapeRegime.MODERATE),\n"
            "    ('19.99', CapeRegime.MODERATE),\n"
            "    ('20.00', CapeRegime.HIGH),\n"
            "    ('29.99', CapeRegime.HIGH),\n"
            "    ('30.00', CapeRegime.EXTREME),\n"
            ")\n"
            "for value, expected in cases:\n"
            "    actual = classify_cape_regime(Decimal(value))\n"
            "    if actual is not expected:\n"
            "        raise SystemExit(f'{value} -> {actual}, expected {expected}')\n"
            "if classify_cape_binary(Decimal('20')) is not CapeBinary.LOW:\n"
            "    raise SystemExit('binary CAPE=20 must be LOW')\n"
            "if classify_cape_binary(Decimal('20.01')) is not CapeBinary.HIGH:\n"
            "    raise SystemExit('binary CAPE=20.01 must be HIGH')\n"
        )
        repo_root = Path(__file__).resolve().parents[3]
        env = os.environ.copy()
        python_path = os.pathsep.join(
            (str(repo_root / "src"), env.get("PYTHONPATH", ""))
        )
        env["PYTHONPATH"] = python_path.rstrip(os.pathsep)

        result = subprocess.run(
            [sys.executable, "-O", "-c", script],
            capture_output=True,
            text=True,
            cwd=repo_root,
            env=env,
            check=False,
        )

        assert result.returncode == 0, result.stderr
