"""Deterministic Cartesian parameter-space generator."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import product

from fbf.core.study.internal.parameter.axis import ParameterAxis
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration


class ParameterSweepEngine:
    """Stateless utility for generating deterministic parameter grids."""

    @staticmethod
    def cartesian_product(
        axes: Sequence[ParameterAxis],
    ) -> tuple[ParameterConfiguration, ...]:
        """Return the complete product, with the rightmost axis varying fastest."""
        axis_tuple = tuple(axes)
        if not axis_tuple:
            raise ValueError("ParameterSweepEngine axes cannot be empty.")
        if any(not isinstance(axis, ParameterAxis) for axis in axis_tuple):
            raise ValueError("ParameterSweepEngine axes must contain only ParameterAxis instances.")

        names = tuple(axis.name for axis in axis_tuple)
        if len(set(names)) != len(names):
            raise ValueError("ParameterSweepEngine axis names must be unique.")

        return tuple(
            ParameterConfiguration(dict(zip(names, combination, strict=True)))
            for combination in product(*(axis.values for axis in axis_tuple))
        )

    @staticmethod
    def generate(axes: Sequence[ParameterAxis]) -> tuple[ParameterConfiguration, ...]:
        """Ergonomic alias for :meth:`cartesian_product`."""
        return ParameterSweepEngine.cartesian_product(axes)
