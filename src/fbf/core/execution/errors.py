"""Research orchestration error hierarchy.

Defines the exception hierarchy for research plan execution failures.

Classes
-------
ResearchExecutionError:
    Base exception for all errors raised during research plan execution.
InvalidResearchPlanError:
    Raised when a ResearchPlan fails structural or translation validation
    before execution begins.
UnsupportedConfigurationError:
    Raised when a workload cannot be executed by a Numba executor because its
    configuration is not supported.
"""

from __future__ import annotations

from fbf.core.errors import ExecutionError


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
