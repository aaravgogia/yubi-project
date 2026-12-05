"""Cash-flow schedule generator with backward maturity stepping and stub support."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, localcontext

from bond_engine.conventions import DECIMAL_PRECISION, adjust_business_day, day_count_fraction
from bond_engine.models import BondSpec, CashFlow, CouponFrequency


def _subtract_months(anchor: date, months: int) -> date:
    """Subtract `months` calendar months from `anchor`, preserving end-of-month."""
    anchor_is_eom = anchor.day == calendar.monthrange(anchor.year, anchor.month)[1]
    total_months = anchor.year * 12 + (anchor.month - 1) - months
    target_year, target_month_zero = divmod(total_months, 12)
    target_month = target_month_zero + 1
    max_day = calendar.monthrange(target_year, target_month)[1]
    target_day = max_day if anchor_is_eom else min(anchor.day, max_day)
    return date(target_year, target_month, target_day)


def generate_schedule(
    bond: BondSpec,
    holidays: frozenset[date] | None = None,
    long_front_stub: bool = False,
) -> list[CashFlow]:
    """Generate the full chronological cash-flow schedule backward from maturity.

    Supports regular periods, short/long front stubs, zero-coupon bonds, and
    business-day roll adjustments on payment dates.
    """
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION

        if bond.frequency == CouponFrequency.ZERO_COUPON:
            pay_date = adjust_business_day(
                bond.maturity_date, bond.business_day_convention, holidays
            )
            frac = day_count_fraction(bond.issue_date, bond.maturity_date, bond.day_count)
            return [
                CashFlow(
                    payment_date=pay_date,
                    accrual_start=bond.issue_date,
                    accrual_end=bond.maturity_date,
                    coupon_amount=Decimal("0"),
                    principal_amount=bond.face_value,
                    total_amount=bond.face_value,
                    period_fraction=frac,
                    is_stub=False,
                )
            ]

        freq = bond.frequency.value
        step_months = 12 // freq

        # Step backward from maturity_date to preserve end-of-month alignment.
        unadjusted_dates: list[date] = [bond.maturity_date]
        k = 1
        has_front_stub = False
        while True:
            prev_date = _subtract_months(bond.maturity_date, k * step_months)
            if prev_date == bond.issue_date:
                has_front_stub = False
                break
            if prev_date < bond.issue_date:
                has_front_stub = True
                break
            unadjusted_dates.append(prev_date)
            k += 1

        if has_front_stub and long_front_stub and len(unadjusted_dates) > 1:
            # Merge the short front stub into the adjacent regular period.
            unadjusted_dates.pop()

        unadjusted_dates.append(bond.issue_date)
        unadjusted_dates.reverse()

        regular_coupon = (bond.face_value * bond.coupon_rate) / Decimal(freq)
        schedule: list[CashFlow] = []
        last_idx = len(unadjusted_dates) - 2

        for i in range(len(unadjusted_dates) - 1):
            accrual_start = unadjusted_dates[i]
            accrual_end = unadjusted_dates[i + 1]
            is_stub = (i == 0) and has_front_stub
            frac = day_count_fraction(accrual_start, accrual_end, bond.day_count)

            if is_stub:
                coupon = bond.face_value * bond.coupon_rate * frac
            else:
                coupon = regular_coupon

            principal = bond.face_value if i == last_idx else Decimal("0")
            pay_date = adjust_business_day(
                accrual_end, bond.business_day_convention, holidays
            )

            schedule.append(
                CashFlow(
                    payment_date=pay_date,
                    accrual_start=accrual_start,
                    accrual_end=accrual_end,
                    coupon_amount=coupon,
                    principal_amount=principal,
                    total_amount=coupon + principal,
                    period_fraction=frac,
                    is_stub=is_stub,
                )
            )

        return schedule
