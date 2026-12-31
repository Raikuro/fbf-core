"""Core exception hierarchy for the FIRE Backtesting Framework (FBF)."""

from __future__ import annotations


class CoreError(Exception):
    """Base exception for all Core errors."""


class ExecutionError(CoreError):
    """Raised when an unrecoverable error occurs during simulation execution."""
