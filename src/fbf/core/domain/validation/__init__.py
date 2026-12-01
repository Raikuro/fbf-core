"""Domain validation package.

Contains validation abstractions and result objects used across the Engine.
"""

from .parameters import (
    validate_non_negative_decimal,
    validate_non_negative_decimal_sequence,
    validate_unit_interval_decimal,
    validate_unit_interval_decimal_sequence,
)
from .validation import ValidationResult

__all__ = [
    "ValidationResult",
    "validate_non_negative_decimal",
    "validate_non_negative_decimal_sequence",
    "validate_unit_interval_decimal",
    "validate_unit_interval_decimal_sequence",
]
