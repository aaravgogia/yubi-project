"""Unit tests for ISDA/SIFMA day-count conventions, business-day rolls, and domain models."""

from datetime import date
from decimal import Decimal

import pytest

from bond_engine.conventions import (
    adjust_business_day,
    day_count_fraction,
    is_business_day,
    is_leap_year,
)
from bond_engine.models import (
    BondSpec,
    BusinessDayConvention,
    CouponFrequency,
    DayCountConvention,
)


def test_thirty_360_us_standard_periods() -> None:
    # Exact 6-month period: Jan 15 to Jul 15 = 180 / 360 = 0.5
    assert day_count_fraction(
        date(2025, 1, 15), date(2025, 7, 15), DayCountConvention.THIRTY_360_US
    ) == Decimal("0.5")

    # 31st day adjustment: Jan 31 to Mar 31 -> d1=30, d2=30 -> 60 / 360
    assert day_count_fraction(
        date(2025, 1, 31), date(2025, 3, 31), DayCountConvention.THIRTY_360_US
    ) == Decimal(60) / Decimal(360)

    # End-of-February rule (non-leap year): Feb 28 to Feb 28 next year = 1.0
    assert day_count_fraction(
        date(2025, 2, 28), date(2026, 2, 28), DayCountConvention.THIRTY_360_US
    ) == Decimal("1")

    # End-of-February rule (leap year): Feb 29, 2024 to Mar 31, 2024 -> d1=30, d2=30 -> 30 / 360
    assert day_count_fraction(
        date(2024, 2, 29), date(2024, 3, 31), DayCountConvention.THIRTY_360_US
    ) == Decimal(30) / Decimal(360)


def test_act_360_and_act_365f() -> None:
    start = date(2024, 1, 1)
    end = date(2024, 7, 1)  # 182 days in 2024 (leap year)
    assert (end - start).days == 182

    assert day_count_fraction(start, end, DayCountConvention.ACT_360) == Decimal(182) / Decimal(360)
    assert day_count_fraction(start, end, DayCountConvention.ACT_365F) == Decimal(182) / Decimal(365)


def test_act_act_isda_cross_leap_boundary() -> None:
    # 2023-12-30 to 2024-01-03:
    # 2 days in 2023 (non-leap, /365) + 2 days in 2024 (leap, /366)
    expected = Decimal(2) / Decimal(365) + Decimal(2) / Decimal(366)
    actual = day_count_fraction(
        date(2023, 12, 30), date(2024, 1, 3), DayCountConvention.ACT_ACT_ISDA
    )
    assert actual == expected

    # Full leap year = exactly 1
    assert day_count_fraction(
        date(2024, 1, 1), date(2025, 1, 1), DayCountConvention.ACT_ACT_ISDA
    ) == Decimal("1")


def test_day_count_zero_and_invalid_dates() -> None:
    d = date(2025, 6, 15)
    for conv in DayCountConvention:
        assert day_count_fraction(d, d, conv) == Decimal("0")
        with pytest.raises(ValueError, match="cannot precede"):
            day_count_fraction(date(2025, 6, 16), d, conv)


def test_business_day_adjustments() -> None:
    # 2025-05-31 is Saturday; FOLLOWING -> Mon Jun 2; MODIFIED_FOLLOWING -> Fri May 30
    sat_end_of_month = date(2025, 5, 31)
    assert not is_business_day(sat_end_of_month)
    assert adjust_business_day(sat_end_of_month, BusinessDayConvention.UNADJUSTED) == sat_end_of_month
    assert adjust_business_day(sat_end_of_month, BusinessDayConvention.FOLLOWING) == date(2025, 6, 2)
    assert adjust_business_day(sat_end_of_month, BusinessDayConvention.MODIFIED_FOLLOWING) == date(2025, 5, 30)

    # Holiday handling
    holidays = frozenset({date(2025, 1, 1)})  # Wednesday
    assert adjust_business_day(date(2025, 1, 1), BusinessDayConvention.FOLLOWING, holidays) == date(2025, 1, 2)


def test_leap_year_and_bond_spec_validation() -> None:
    assert is_leap_year(2024)
    assert not is_leap_year(2100)
    assert is_leap_year(2000)

    with pytest.raises(ValueError, match="face_value"):
        BondSpec(
            face_value=Decimal("-100"),
            coupon_rate=Decimal("0.05"),
            issue_date=date(2024, 1, 1),
            maturity_date=date(2029, 1, 1),
            frequency=CouponFrequency.SEMI_ANNUAL,
            day_count=DayCountConvention.THIRTY_360_US,
        )

    with pytest.raises(ValueError, match="maturity_date"):
        BondSpec(
            face_value=Decimal("1000"),
            coupon_rate=Decimal("0.05"),
            issue_date=date(2025, 1, 1),
            maturity_date=date(2025, 1, 1),
            frequency=CouponFrequency.ANNUAL,
            day_count=DayCountConvention.ACT_365F,
        )


def test_thirty_e_360_eurobond_convention() -> None:
    """30E/360 clamps both 31st-day endpoints independently to 30."""
    frac = day_count_fraction(date(2025, 1, 31), date(2025, 3, 31), DayCountConvention.THIRTY_E_360)
    assert frac == Decimal("60") / Decimal("360")


def test_preceding_and_modified_preceding_rolls() -> None:
    """PRECEDING steps backward; MODIFIED_PRECEDING rolls forward if crossing month."""
    # 2025-02-01 is Saturday -> PRECEDING steps into Jan 31, MODIFIED_PRECEDING rolls to Feb 3
    sat_feb_1 = date(2025, 2, 1)
    assert adjust_business_day(sat_feb_1, BusinessDayConvention.PRECEDING) == date(2025, 1, 31)
    assert adjust_business_day(sat_feb_1, BusinessDayConvention.MODIFIED_PRECEDING) == date(2025, 2, 3)
