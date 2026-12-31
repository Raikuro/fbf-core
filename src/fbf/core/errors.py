"""Core exception hierarchy for the FIRE Backtesting Framework (FBF)."""

from __future__ import annotations


class CoreError(Exception):
    """Base exception for all Core errors."""


class ExecutionError(CoreError):
    """Raised when an unrecoverable error occurs during simulation execution."""


class ResearchExecutionError(ExecutionError):
    """Base exception for errors during research plan execution."""


class InvalidResearchPlanError(ResearchExecutionError):
    """Raised when a ResearchPlan fails structural or translation validation before execution."""


class UnsupportedConfigurationError(ResearchExecutionError):
    """Raised when no Numba executor supports a workload.

    The Numba path fails loudly for a configuration it cannot execute rather
    than silently delegating to a different numerical engine with different
    conventions.
    """
