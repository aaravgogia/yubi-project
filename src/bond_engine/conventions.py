"""ISDA/SIFMA day-count fraction algorithms and business-day roll adjustments."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, localcontext

from bond_engine.models import BusinessDayConvention, DayCountConvention

DECIMAL_PRECISION = 28


def is_leap_year(year: int) -> bool:
    """Return True if `year` is a Gregorian leap year."""
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _is_last_day_of_feb(d: date) -> bool:
    return d.month == 2 and d.day == (29 if is_leap_year(d.year) else 28)


def is_business_day(d: date, holidays: frozenset[date] | None = None) -> bool:
    """Return True if `d` is Monday-Friday and not in `holidays`."""
    if d.weekday() >= 5:
        return False
    return holidays is None or d not in holidays


def adjust_business_day(
    d: date,
    convention: BusinessDayConvention,
    holidays: frozenset[date] | None = None,
) -> date:
    """Adjust `d` according to the specified business-day roll convention."""
    if convention == BusinessDayConvention.UNADJUSTED:
        return d

    if convention == BusinessDayConvention.FOLLOWING:
        cur = d
        while not is_business_day(cur, holidays):
            cur += timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.MODIFIED_FOLLOWING:
        cur = d
        while not is_business_day(cur, holidays):
            cur += timedelta(days=1)
        if cur.month != d.month:
            cur = d
            while not is_business_day(cur, holidays):
                cur -= timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.PRECEDING:
        cur = d
        while not is_business_day(cur, holidays):
            cur -= timedelta(days=1)
        return cur

    if convention == BusinessDayConvention.MODIFIED_PRECEDING:
        cur = d
        while not is_business_day(cur, holidays):
            cur -= timedelta(days=1)
        if cur.month != d.month:
            cur = d
            while not is_business_day(cur, holidays):
                cur += timedelta(days=1)
        return cur

    raise ValueError(f"Unsupported BusinessDayConvention: {convention}")


def day_count_fraction(
    start: date,
    end: date,
    convention: DayCountConvention,
) -> Decimal:
    """Compute the exact year fraction between `start` and `end` as a 28-digit Decimal."""
    if end < start:
        raise ValueError(f"end date ({end}) cannot precede start date ({start})")
    if end == start:
        return Decimal("0")

    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION

        if convention == DayCountConvention.THIRTY_360_US:
            d1, m1, y1 = start.day, start.month, start.year
            d2, m2, y2 = end.day, end.month, end.year

            if _is_last_day_of_feb(start) and _is_last_day_of_feb(end):
                d2 = 30
            if _is_last_day_of_feb(start):
                d1 = 30
            if d2 == 31 and d1 >= 30:
                d2 = 30
            if d1 == 31:
                d1 = 30

            numerator = (y2 - y1) * 360 + (m2 - m1) * 30 + (d2 - d1)
            return Decimal(numerator) / Decimal(360)

        if convention == DayCountConvention.THIRTY_E_360:
            d1 = 30 if start.day == 31 else start.day
            d2 = 30 if end.day == 31 else end.day
            numerator = (end.year - start.year) * 360 + (end.month - start.month) * 30 + (d2 - d1)
            return Decimal(numerator) / Decimal(360)

        if convention == DayCountConvention.ACT_360:
            return Decimal((end - start).days) / Decimal(360)

        if convention == DayCountConvention.ACT_365F:
            return Decimal((end - start).days) / Decimal(365)

        if convention == DayCountConvention.ACT_ACT_ISDA:
            total = Decimal("0")
            for year in range(start.year, end.year + 1):
                seg_start = max(start, date(year, 1, 1))
                seg_end = min(end, date(year + 1, 1, 1))
                if seg_end > seg_start:
                    denom = 366 if is_leap_year(year) else 365
                    total += Decimal((seg_end - seg_start).days) / Decimal(denom)
            return total

    raise ValueError(f"Unsupported DayCountConvention: {convention}")
