"""Immutable domain models and market conventions for the bond pricing engine."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, IntEnum


class DayCountConvention(str, Enum):
    """Standard fixed-income day-count conventions."""

    THIRTY_360_US = "30/360 US"
    THIRTY_E_360 = "30E/360"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"


class CouponFrequency(IntEnum):
    """Coupon payments per year (0 denotes a zero-coupon instrument)."""

    ZERO_COUPON = 0
    ANNUAL = 1
    SEMI_ANNUAL = 2
    QUARTERLY = 4
    MONTHLY = 12


class BusinessDayConvention(str, Enum):
    """Business-day roll conventions for coupon and settlement dates."""

    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"
    MODIFIED_PRECEDING = "MODIFIED_PRECEDING"
    UNADJUSTED = "UNADJUSTED"


@dataclass(frozen=True, slots=True)
class BondSpec:
    """Immutable specification of a fixed-rate or zero-coupon bond."""

    face_value: Decimal
    coupon_rate: Decimal
    issue_date: date
    maturity_date: date
    frequency: CouponFrequency
    day_count: DayCountConvention
    business_day_convention: BusinessDayConvention = BusinessDayConvention.UNADJUSTED
    bond_id: str = "BOND"

    def __post_init__(self) -> None:
        if self.face_value <= Decimal("0"):
            raise ValueError(f"face_value must be positive, got {self.face_value}")
        if self.coupon_rate < Decimal("0"):
            raise ValueError(f"coupon_rate cannot be negative, got {self.coupon_rate}")
        if self.maturity_date <= self.issue_date:
            raise ValueError(
                f"maturity_date ({self.maturity_date}) must be after issue_date ({self.issue_date})"
            )


@dataclass(frozen=True, slots=True)
class CashFlow:
    """Single scheduled coupon and/or principal cash flow."""

    payment_date: date
    accrual_start: date
    accrual_end: date
    coupon_amount: Decimal
    principal_amount: Decimal
    total_amount: Decimal
    period_fraction: Decimal
    is_stub: bool = False


@dataclass(frozen=True, slots=True)
class PricingResult:
    """Deterministic valuation, risk sensitivities, and yield metrics."""

    bond_id: str
    settlement_date: date
    ytm: Decimal
    clean_price: Decimal
    accrued_interest: Decimal
    dirty_price: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    pv_per_100: Decimal


@dataclass(frozen=True, slots=True)
class ElasticityMetrics:
    """Institutional demand elasticity and market-clearing sensitivity metrics."""

    base_price: Decimal
    base_yield: Decimal
    base_demand: Decimal
    shocked_price: Decimal
    shocked_yield: Decimal
    shocked_demand: Decimal
    point_elasticity: Decimal
    arc_elasticity: Decimal
    yield_spread_sensitivity: Decimal
    clearing_price: Decimal
    clearing_yield: Decimal
