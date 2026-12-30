"""Fixed investment loans held alongside a portfolio."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_unit_interval_decimal,
)

_ZERO = Decimal("0")
_MAX_TERM_YEARS = 100


class LoanRepayment(Enum):
    """How an investment loan is repaid."""

    AT_END = "at_end"
    INSTALMENTS = "instalments"


@dataclass(frozen=True)
class InvestmentLoan:
    """One fixed loan whose proceeds are invested with the portfolio.

    ``amount`` is a fraction of the study's own money. ``interest_rate`` is a
    nominal annual rate unless ``interest_rate_is_real`` is set. The two LTV
    settings are independent: ``ltv_enforcement`` forces a sale above
    ``ltv_limit`` and ``ltv_is_failure`` ends the path as a failure.
    """

    amount: Decimal
    interest_rate: Decimal
    repayment: LoanRepayment
    ltv_enforcement: bool
    ltv_is_failure: bool
    term_years: int | None = None
    ltv_limit: Decimal | None = None
    interest_rate_is_real: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal):
            raise TypeError(
                f"amount must be a Decimal, got {type(self.amount).__name__}"
            )
        if not self.amount.is_finite() or self.amount <= _ZERO:
            raise ValueError(f"amount must be positive and finite, got {self.amount}")
        if not isinstance(self.interest_rate, Decimal):
            raise TypeError(
                "interest_rate must be a Decimal, got "
                f"{type(self.interest_rate).__name__}"
            )
        validate_non_negative_decimal(
            self.interest_rate, field="interest_rate"
        )
        if not isinstance(self.repayment, LoanRepayment):
            raise TypeError(
                "repayment must be a LoanRepayment, got "
                f"{type(self.repayment).__name__}"
            )
        if type(self.ltv_enforcement) is not bool:
            raise TypeError("ltv_enforcement must be a bool")
        if type(self.ltv_is_failure) is not bool:
            raise TypeError("ltv_is_failure must be a bool")
        if type(self.interest_rate_is_real) is not bool:
            raise TypeError("interest_rate_is_real must be a bool")

        if self.repayment is LoanRepayment.AT_END:
            if self.term_years is not None:
                raise ValueError(
                    "term_years must be omitted when repayment is at_end"
                )
        else:
            if self.term_years is None:
                raise ValueError(
                    "term_years is required when repayment is instalments"
                )
            if (
                isinstance(self.term_years, bool)
                or not isinstance(self.term_years, int)
                or self.term_years < 1
            ):
                raise ValueError("term_years must be a positive integer")
            if self.term_years > _MAX_TERM_YEARS:
                raise ValueError(f"term_years must be at most {_MAX_TERM_YEARS}")

        if self.ltv_enforcement or self.ltv_is_failure:
            if self.ltv_limit is None:
                raise ValueError(
                    "ltv_limit is required when ltv_enforcement or "
                    "ltv_is_failure is true"
                )
            validate_unit_interval_decimal(self.ltv_limit, field="ltv_limit")
            if self.ltv_limit == _ZERO:
                raise ValueError("ltv_limit must be greater than 0")
        elif self.ltv_limit is not None:
            raise ValueError(
                "ltv_limit must be omitted when ltv_enforcement and "
                "ltv_is_failure are false"
            )
